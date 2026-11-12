"""DOC-01, DOC-02, SEC-01: hostile and awkward files. Every case must end in a clean rejection or
a bounded result, never a 500, a hang, or a clean verdict it did not earn."""

import time
import zipfile

import docx
import pytest

from app.ingestion import classified
from app.ingestion.chunker import MAX_TOKENS, chunk
from app.ingestion.extractors import EXTRACTORS, ExtractLimits, Unit
from app.ingestion.filetype import Format
from app.ingestion.pipeline import IngestConfig, IngestError, ingest
from app.ingestion.scanner import EICAR, EicarStubScanner
from app.ingestion.zipguard import ZipBudget
from tests import files

SCANNER = EicarStubScanner()


def run(data: bytes, name: str, **config):
    return ingest(data, name, scanner=SCANNER, config=IngestConfig(**config))


def rejected(data: bytes, name: str, **config) -> IngestError:
    with pytest.raises(IngestError) as caught:
        run(data, name, **config)
    return caught.value


# --- 1. the scanner fails closed ---

BAD_MEMBERS = ["crc", "encrypted", "method"]


def container_with_bad_member(how: str, *, eicar_after: bool = True) -> bytes:
    """A DOCX-shaped archive: a damaged stored member first, then a deflated EICAR member."""
    plain = files.zip_bytes(
        [
            ("[Content_Types].xml", files.CONTENT_TYPES.encode()),
            ("word/document.xml", files.part(f"<w:body>{files.para('Teksts.')}</w:body>")),
            ("word/bad.bin", b"some stored bytes that will be damaged"),
        ],
        method=zipfile.ZIP_STORED,
    )
    broken = files.break_member(plain, "word/bad.bin", how)
    if not eicar_after:
        return broken
    # Append an EICAR member (deflated, so the raw bytes do not hold the string) after the
    # damaged one by rewriting the archive's tail through zipfile in append mode.
    import io

    buffer = io.BytesIO(broken)
    with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        name, data = files.eicar_member()
        archive.writestr(name, data)
    return buffer.getvalue()


@pytest.mark.parametrize("how", BAD_MEMBERS)
def test_doc02_a_damaged_member_before_an_eicar_member_is_not_clean(how):
    archive = container_with_bad_member(how)
    assert EICAR not in archive  # the string is only inside the deflated member
    result = SCANNER.scan(archive, "a.docx")
    assert not result.clean
    assert result.signature in {"Unreadable-Archive", "Eicar-Test-Signature"}


@pytest.mark.parametrize("how", BAD_MEMBERS)
def test_doc02_a_damaged_member_alone_is_not_clean_and_never_raises(how):
    result = SCANNER.scan(container_with_bad_member(how, eicar_after=False), "a.docx")
    assert not result.clean


@pytest.mark.parametrize("how", BAD_MEMBERS)
def test_doc02_the_pipeline_rejects_a_damaged_container_with_422(how):
    error = rejected(container_with_bad_member(how), "a.docx")
    assert (error.status, error.code) == (422, "malware_detected")


def test_doc02_a_container_whose_header_lies_about_its_size_is_not_clean():
    archive = bytearray(
        files.zip_bytes([("word/big.bin", b"\x00" * 100_000)], method=zipfile.ZIP_DEFLATED)
    )
    import struct

    for marker, offset in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):  # uncompressed-size fields
        at = archive.find(marker)
        struct.pack_into("<I", archive, at + offset, 10)  # claim 10 bytes
    assert not SCANNER.scan(bytes(archive), "a.docx").clean


def test_doc02_an_unreadable_zip_is_not_clean():
    assert not SCANNER.scan(b"PK\x03\x04" + b"not really a zip" * 10, "a.docx").clean


# --- 2. the zip budget ---


def bomb_docx(zeros: int = 5 * 1024 * 1024) -> bytes:
    return files.minimal_docx(extra=[("word/media/blob.bin", b"\x00" * zeros)])


class ExplodingScanner:
    name = "must-not-run"

    def scan(self, data, filename):
        raise AssertionError("the scanner ran before the archive budget")


def test_doc01_a_small_high_ratio_docx_is_rejected_before_the_scanner_runs():
    archive = bomb_docx()
    assert len(archive) < 20_000  # a few kilobytes that inflate to 5 MB
    with pytest.raises(IngestError) as caught:
        ingest(archive, "bomb.docx", scanner=ExplodingScanner(), config=IngestConfig())
    assert (caught.value.status, caught.value.code) == (422, "archive_rejected")
    assert "compresses" in caught.value.message


def test_doc01_the_total_unpacked_size_is_budgeted():
    budget = ZipBudget(max_uncompressed_bytes=1000)
    error = rejected(bomb_docx(zeros=2000), "a.docx", zip_budget=budget)
    assert error.code == "archive_rejected" and "too large" in error.message


def test_doc01_the_member_count_is_budgeted():
    many = files.minimal_docx(extra=[(f"word/p{i}.xml", b"<a/>") for i in range(20)])
    error = rejected(many, "a.docx", zip_budget=ZipBudget(max_members=10))
    assert error.code == "archive_rejected" and "members" in error.message


def test_doc01_the_ratio_limit_is_configurable():
    ok = run(bomb_docx(zeros=400 * 1024), "a.docx", zip_budget=ZipBudget(max_ratio=100000))
    assert ok.chunks


def test_doc01_the_extractor_reads_members_through_the_same_budget():
    limits = ExtractLimits(zip_budget=ZipBudget(max_uncompressed_bytes=100))
    with pytest.raises(Exception, match="cannot be read|too large|inflates"):
        EXTRACTORS[Format.DOCX].extract(files.minimal_docx(), limits)


# --- 3. extraction speed and limits ---


def test_doc01_a_docx_with_20000_paragraphs_extracts_quickly():
    document = docx.Document()
    document.add_heading("Liela dokumenta virsraksts", level=1)
    for i in range(20000):
        document.add_paragraph(f"Rindkopa numur {i} ar latviešu burtiem ā č ē ģ ī ķ ļ ņ š ū ž.")
    import io

    buffer = io.BytesIO()
    document.save(buffer)
    data = buffer.getvalue()
    started = time.perf_counter()
    extracted = EXTRACTORS[Format.DOCX].extract(data)
    elapsed = time.perf_counter() - started
    assert len(extracted.units) == 20001
    assert extracted.units[0].kind == "heading"
    # python-docx style lookups took about 2 ms a paragraph (45 s here). The bound is
    # generous so a slow runner passes; only a per-paragraph regression can miss it.
    assert elapsed < 20.0, f"took {elapsed:.1f}s"
    assert run(data, "liels.docx").chunks  # the full pipeline, child process included


def test_doc01_the_unit_cap_rejects_a_huge_document_with_a_clear_message():
    many = files.minimal_docx(body="".join(files.para(f"P{i}") for i in range(300)))
    error = rejected(many, "a.docx", max_units=100)
    assert (error.status, error.code) == (422, "extraction_failed")
    assert "more than 100" in error.message
    assert rejected(b"\n\n".join(b"a%d" % i for i in range(300)), "a.txt", max_units=100).code == (
        "extraction_failed"
    )


def test_doc01_a_stuck_extraction_is_killed_and_rejected_cleanly(stuck_worker):
    """The worker sleeps for two minutes and the limit is half a second, so the kill path runs on
    every machine, however fast. Nothing here races a clock."""
    started = time.perf_counter()
    error = rejected(files.make_txt(), "a.txt", extract_timeout_s=0.5)
    assert (error.status, error.code) == (422, "extraction_timeout")
    assert "stopped" in error.message
    assert time.perf_counter() - started < 60, "the supervisor waited for the sleeping worker"


def test_doc01_the_supervisor_runs_the_command_it_is_given():
    from app.ingestion.isolated import ExtractionTimeout, extract_isolated

    seen = []

    def command(fmt, arguments):
        seen.append((fmt, arguments))
        return files.NEVER_FINISHES

    with pytest.raises(ExtractionTimeout):
        extract_isolated(Format.TXT, b"x", ExtractLimits(), timeout_s=0.5, command=command)
    assert seen and seen[0][0] == Format.TXT and '"max_units"' in seen[0][1]


def test_doc01_the_child_process_sees_no_secrets(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "must-not-reach-the-parser-process")
    from app.ingestion import isolated

    captured = {}
    real = isolated.subprocess.run

    def spy(*args, **kwargs):
        captured.update(kwargs["env"])
        return real(*args, **kwargs)

    monkeypatch.setattr(isolated.subprocess, "run", spy)
    assert run(files.make_txt(), "a.txt").chunks
    assert "JWT_SECRET" not in captured


def test_doc01_in_process_extraction_still_works_when_isolation_is_off():
    assert run(files.make_txt(), "a.txt", extract_timeout_s=0).chunks


# --- 5. SEC-01 markings in every place text hides ---


def docx_with(parts: list[tuple[str, bytes]] = (), body: str = "") -> bytes:
    return files.minimal_docx(body=body, extra=list(parts))


MARKED = {
    "header": ("word/header1.xml", files.part(files.para("SLEPENI"), "w:hdr")),
    "footer": ("word/footer2.xml", files.part(files.para("NATO SECRET"), "w:ftr")),
    "footnotes": (
        "word/footnotes.xml",
        files.part(f"<w:footnote>{files.para('Valsts noslēpums')}</w:footnote>", "w:footnotes"),
    ),
    "endnotes": (
        "word/endnotes.xml",
        files.part(f"<w:endnote>{files.para('TOP SECRET')}</w:endnote>", "w:endnotes"),
    ),
    "comments": ("word/comments.xml", files.part(files.para("SLEPENI"), "w:comments")),
}


@pytest.mark.parametrize("where", MARKED)
def test_sec01_a_marking_in_a_docx_part_other_than_the_body_is_found(where):
    error = rejected(docx_with([MARKED[where]]), "dok.docx")
    assert error.code == "classified_material_rejected"


def test_sec01_a_marking_in_a_docx_text_box_is_found():
    box = (
        "<w:p><w:r><w:pict><v:shape><v:textbox><w:txbxContent>"
        f"{files.para('SLEPENI')}"
        "</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>"
    )
    error = rejected(docx_with(body=box), "dok.docx")
    assert error.code == "classified_material_rejected"


def test_sec01_text_box_content_is_extracted_once_and_in_place():
    box = (
        "<w:p><w:r><w:t>Pirms</w:t></w:r><w:r><mc:AlternateContent><mc:Choice><w:drawing>"
        "<w:txbxContent>" + files.para("Iekšā kastē") + "</w:txbxContent></w:drawing></mc:Choice>"
        "<mc:Fallback><w:pict><w:txbxContent>" + files.para("Iekšā kastē") + "</w:txbxContent>"
        "</w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>"
    )
    units = EXTRACTORS[Format.DOCX].extract(docx_with(body=box)).units
    assert [u.text for u in units] == ["Teksts.", "Pirms", "Iekšā kastē"]


def test_sec01_a_clean_docx_with_header_and_footer_passes():
    parts = [
        ("word/header1.xml", files.part(files.para("Mācību materiāls"), "w:hdr")),
        ("word/footer1.xml", files.part(files.para("Lapa 1"), "w:ftr")),
    ]
    assert run(docx_with(parts), "dok.docx").chunks


def test_sec01_python_docx_headers_and_footers_are_found_too():
    document = docx.Document()
    document.add_paragraph(files.LV_PARAGRAPHS[0])
    document.sections[0].header.paragraphs[0].text = "SLEPENI"
    document.sections[0].footer.paragraphs[0].text = "Konfidenciāli"
    import io

    buffer = io.BytesIO()
    document.save(buffer)
    assert rejected(buffer.getvalue(), "dok.docx").code == "classified_material_rejected"


def test_sec01_an_html_title_is_checked():
    page = b"<html><head><title>SLEPENI</title></head><body><p>Teksts.</p></body></html>"
    assert rejected(page, "dok.html").code == "classified_material_rejected"


def test_sec01_an_html_comment_is_checked():
    page = b"<html><body><!-- Valsts noslepums --><p>Teksts.</p></body></html>"
    assert rejected(page, "dok.html").code == "classified_material_rejected"


def test_sec01_hidden_html_text_is_checked_though_it_is_not_content():
    page = (
        b"<html><body><div style='display:none'><p>SLEPENI</p><p>cits</p></div>"
        b"<p>Teksts.</p></body></html>"
    )
    assert rejected(page, "dok.html").code == "classified_material_rejected"


def test_sec01_the_html_title_is_not_content_but_is_kept_out_of_the_chunks():
    page = b"<html><head><title>Parasts nosaukums</title></head><body><p>Teksts.</p></body></html>"
    assert [c.text for c in run(page, "dok.html").chunks] == ["Teksts."]


@pytest.mark.parametrize(
    "line",
    [
        "SLEPENI",
        "SLEPENI — dienesta vajadzībām",
        "slepeni - dienesta vajadzibam",
        "Pielikums Nr. 3 SLEPENI",
        "Valsts noslēpums. Eksemplārs Nr. 2",
        "Dokuments NATO SECRET",
        "TOP-SECRET // NOFORN",
    ],
)
def test_sec01_a_marking_at_the_start_or_end_of_a_line_counts(line):
    assert classified.find_marking(["Parasts teksts.", line, "Vēl teksts."]) == line
    assert rejected(f"{line}\n\nTeksts.".encode(), "dok.txt").code == "classified_material_rejected"


@pytest.mark.parametrize(
    "line",
    [
        "Tas nav slepeni, ka žņaugs glābj dzīvību.",
        "Secret sauce nav vajadzīga.",
        "Konfidenciālitāte nav šī dokumenta temats.",
        "Slepenība nav vajadzīga.",
        "",
    ],
)
def test_sec01_prose_that_mentions_the_word_is_not_a_marking(line):
    assert classified.find_marking([line]) is None


def test_sec01_a_long_line_is_prose_even_when_it_ends_with_a_marking_word():
    assert classified.find_marking(["vārds " * 60 + "slepeni"]) is None


# --- 8. unbroken tokens ---


def unit(text: str) -> Unit:
    return Unit("paragraph", text)


def test_an_unbroken_100k_character_string_splits_into_bounded_chunks():
    chunks = chunk([unit("x" * 100_000)])
    assert len(chunks) > 30
    assert all(c.token_estimate <= MAX_TOKENS for c in chunks)
    assert sum(len(c.text) for c in chunks) >= 100_000


def test_a_base64_like_blob_with_prose_around_it_splits_into_bounded_chunks():
    import base64
    import os

    blob = base64.b64encode(os.urandom(60_000)).decode()
    text = f"Pirms bloba ir teksts. {blob} Pēc bloba ir vēl teksts."
    chunks = chunk([unit(text)])
    assert len(chunks) > 10
    assert all(c.token_estimate <= MAX_TOKENS for c in chunks)
    joined = "".join(c.text for c in chunks)
    assert "Pirms bloba ir teksts." in chunks[0].text
    assert "Pēc bloba ir vēl teksts." in chunks[-1].text
    assert blob[:100] in joined and blob[-100:] in joined


def test_the_pipeline_chunks_a_no_space_file_within_bounds():
    data = ("a" * 100_000).encode()
    result = run(data, "blobs.txt")
    assert len(result.chunks) > 30
    assert all(c.token_estimate <= MAX_TOKENS for c in result.chunks)


def test_control_characters_never_reach_a_stored_file_name():
    from app.ingestion.pipeline import safe_filename

    assert safe_filename("ku\x00rss\x1b.txt") == "kurss.txt"
