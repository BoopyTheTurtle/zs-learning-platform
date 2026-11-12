"""DOC-01, DOC-02, SEC-01: the ingestion pipeline on synthetic files, without a database."""

import hashlib
import unicodedata

import pytest

from app.ingestion import classified
from app.ingestion.blobstore import BlobError, LocalBlobStore
from app.ingestion.chunker import MAX_TOKENS, overlap_tail
from app.ingestion.chunker import chunk as make_chunks
from app.ingestion.extractors import EXTRACTORS, ExtractedDoc, Unit
from app.ingestion.filetype import Format, decode_text, detect_format
from app.ingestion.pipeline import IngestConfig, IngestError, ingest, safe_filename
from app.ingestion.scanner import EicarStubScanner, build_scanner
from app.ingestion.text import detect_language, estimate_tokens, heading_level, normalize
from tests import files

SCANNER = EicarStubScanner()
CONFIG = IngestConfig()


def run(data: bytes, name: str, **kwargs):
    return ingest(data, name, scanner=SCANNER, config=CONFIG, **kwargs)


def rejected(data: bytes, name: str, **kwargs) -> IngestError:
    with pytest.raises(IngestError) as caught:
        run(data, name, **kwargs)
    return caught.value


SAMPLES = {
    "pdf": (
        lambda: files.make_pdf(
            [
                [files.LV_TITLE, files.LV_PARAGRAPHS[0][:60], files.LV_PARAGRAPHS[0][60:]],
                [
                    "1.2 " + files.LV_HEADING_1,
                    files.LV_PARAGRAPHS[1][:70],
                    files.LV_PARAGRAPHS[1][70:],
                ],
            ]
        ),
        "kurss.pdf",
    ),
    "docx": (files.make_docx, "kurss.docx"),
    "html": (files.make_html, "kurss.html"),
    "txt": (files.make_txt, "kurss.txt"),
}


@pytest.mark.parametrize("fmt", SAMPLES)
def test_doc01_each_format_extracts_text_with_diacritics(fmt):
    make, name = SAMPLES[fmt]
    result = run(make(), name)
    text = "\n".join(c.text for c in result.chunks)
    assert result.format.value == fmt
    assert "asiņošanu" in text
    assert "ā, č, ē" in text or fmt == "pdf"
    assert result.language == "lv"
    assert result.chunks


@pytest.mark.parametrize("fmt", SAMPLES)
def test_doc01_chunks_carry_a_page_or_section(fmt):
    make, name = SAMPLES[fmt]
    for chunk in run(make(), name).chunks:
        assert chunk.section_index >= 1
        if fmt == "pdf":
            assert chunk.page_start is not None
            assert chunk.page_start <= chunk.page_end


def test_doc01_pdf_pages_are_numbered_and_counted():
    make, name = SAMPLES["pdf"]
    result = run(make(), name)
    assert result.page_count == 2
    assert {c.page_start for c in result.chunks} == {1, 2}


def test_doc01_docx_keeps_the_heading_path_and_table_rows():
    data = files.make_docx(table=[["Deva", "Laiks"], ["10 mg", "5 min"]])
    result = run(data, "tabula.docx")
    deepest = result.chunks[-1]
    assert deepest.heading_path == (files.LV_TITLE, files.LV_HEADING_1, files.LV_HEADING_2)
    assert "10 mg | 5 min" in deepest.text


def test_doc01_html_drops_scripts_and_styles():
    text = " ".join(c.text for c in run(files.make_html(), "a.html").chunks)
    assert "neredzams" not in text
    assert "color: red" not in text


def test_doc01_legacy_baltic_encoding_still_reads():
    data = files.make_txt(encoding="cp1257")
    assert "asiņošanu" in run(data, "vecs.txt").chunks[0].text
    html = files.make_html(charset="windows-1257")
    assert "žņaugu" in " ".join(c.text for c in run(html, "vecs.html").chunks).lower()


def test_doc01_text_comes_out_in_nfc():
    decomposed = unicodedata.normalize("NFD", files.LV_PARAGRAPHS[0]).encode()
    result = run(decomposed, "nfd.txt")
    text = result.chunks[0].text
    assert text == unicodedata.normalize("NFC", text)
    assert "asiņošanu" in text


def test_doc01_the_sha256_is_the_original_files():
    data = files.make_txt()
    assert run(data, "a.txt").sha256 == hashlib.sha256(data).hexdigest()


def test_doc01_the_type_comes_from_content_not_the_name():
    pdf = SAMPLES["pdf"][0]()
    assert detect_format(pdf) == Format.PDF
    assert detect_format(files.make_docx()) == Format.DOCX
    assert detect_format(files.make_html()) == Format.HTML
    assert detect_format(files.make_txt()) == Format.TXT
    assert rejected(pdf, "kurss.docx").code == "type_mismatch"
    assert rejected(files.make_txt(), "kurss.html").code == "type_mismatch"


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (b"MZ\x90\x00\x03\x00\x00\x00" + bytes(300), "tool.txt"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600), "old.doc"),
        (files.make_txt(), "kurss.exe"),
        (files.make_txt(), "kurss"),
    ],
)
def test_doc01_unsupported_types_are_rejected(data, name):
    assert rejected(data, name).code == "unsupported_type"


def test_doc01_a_zip_that_is_not_docx_is_rejected():
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", "<p/>")
    assert rejected(buffer.getvalue(), "slides.docx").code == "unsupported_type"


def test_doc01_damaged_files_fail_with_a_clear_error():
    assert rejected(b"%PDF-1.4\nnot really a pdf", "bojats.pdf").code == "extraction_failed"
    assert rejected(files.make_docx()[:200] + b"PK\x03\x04", "bojats.docx").status == 422


def test_doc01_empty_and_textless_files_are_rejected():
    assert rejected(b"", "tukss.txt").code == "file_required"
    assert rejected(b"  \n\n  ", "tukss.txt").code == "no_text"
    assert rejected(files.make_pdf([[]]), "tukss.pdf").code == "no_text"


def test_doc01_oversized_files_are_rejected():
    with pytest.raises(IngestError) as caught:
        ingest(b"x" * 11, "a.txt", scanner=SCANNER, config=IngestConfig(max_bytes=10))
    assert (caught.value.status, caught.value.code) == (413, "file_too_large")


def test_doc02_the_scanner_rejects_the_eicar_test_file():
    error = rejected(files.EICAR_TEXT.encode(), "tests.txt")
    assert (error.status, error.code) == (422, "malware_detected")
    assert "flagged" in error.message


def test_doc02_the_scanner_looks_inside_docx_containers():
    data = files.make_docx([("p", files.EICAR_TEXT)])
    assert rejected(data, "tests.docx").code == "malware_detected"


def test_doc02_a_clean_file_passes_and_names_the_scanner():
    assert run(files.make_txt(), "ok.txt").scan.scanner == "eicar-stub"


def test_doc02_scanner_is_chosen_by_name():
    from app.config import Settings

    assert build_scanner(Settings(scanner="eicar-stub")).name == "eicar-stub"
    with pytest.raises(RuntimeError, match="unknown"):
        build_scanner(Settings(scanner="nope"))


# --- SEC-01: state-secret material ---


@pytest.mark.parametrize(
    "value", ["secret", "SLEPENI", "Valsts noslēpums", "top-secret", "classified"]
)
def test_sec01_declared_state_secret_levels_are_recognised(value):
    assert classified.is_declared_classified(value)


@pytest.mark.parametrize("value", ["public", "internal", "restricted", "dienesta informācija"])
def test_sec01_platform_levels_are_not_state_secrets(value):
    assert not classified.is_declared_classified(value)


@pytest.mark.parametrize(
    "marking", ["SLEPENI", "Valsts noslēpums", "NATO SECRET", "- Top Secret -"]
)
def test_sec01_a_marking_line_rejects_the_document(marking):
    text = f"{marking}\n\nMācību materiāls."
    error = rejected(text.encode(), "dok.txt")
    assert error.code == "classified_material_rejected"


def test_sec01_a_marking_in_a_pdf_page_header_is_found():
    pdf = files.make_pdf([["SLEPENI", "Pirmās palīdzības pamati ir šeit."]])
    assert rejected(pdf, "dok.pdf").code == "classified_material_rejected"


def test_sec01_the_word_inside_a_sentence_is_fine():
    text = "Tas nav slepeni, ka žņaugs glābj dzīvību. Secret sauce nav vajadzīga."
    assert run(text.encode(), "dok.txt").chunks


# --- text helpers ---


def test_normalize_cleans_controls_and_spaces():
    assert normalize("a\u00ada\u200b \u00a0 b\r\n\r\n\r\n\r\nc\x00") == "aa b\n\nc"


def test_language_detection_tells_latvian_from_english_and_gives_up_on_noise():
    assert detect_language(files.LV_PARAGRAPHS[0]) == "lv"
    assert detect_language("The tourniquet is applied above the wound and tightened.") == "en"
    assert detect_language("1234 5678") == "und"


def test_the_declared_language_wins():
    assert run(files.make_txt(), "a.txt", language="en").language == "en"


def test_heading_heuristic():
    assert heading_level("2.1 Žņaugs") == 2
    assert heading_level("MARCH") == 1
    assert heading_level("Šī ir teikuma beigas.") is None
    assert heading_level("2.1 žņaugs mazais burts") is None


def test_filenames_lose_their_path():
    assert safe_filename("C:\\dokumenti\\kurss.pdf") == "kurss.pdf"
    assert safe_filename("../../etc/passwd.txt") == "passwd.txt"


def test_decode_text_refuses_binary():
    assert decode_text(bytes(range(256)) * 40) is None


# --- chunking (spec 5.2) ---


def unit(kind: str, text: str, level: int = 0, page: int | None = None) -> Unit:
    return Unit(kind, text, level, page)


def sentences(n: int, prefix: str = "S") -> str:
    return " ".join(
        f"{prefix}{i} ir izdomāts teikums ar latviešu vārdiem un burtiem ā ē ž." for i in range(n)
    )


def test_chunks_never_cross_a_heading_and_keep_the_path():
    units = [
        unit("heading", "Pirmā daļa", 1),
        unit("paragraph", sentences(3, "A")),
        unit("heading", "Apakšdaļa", 2),
        unit("paragraph", sentences(3, "B")),
        unit("heading", "Otrā daļa", 1),
        unit("paragraph", sentences(3, "C")),
    ]
    chunks = make_chunks(units)
    assert [c.heading_path for c in chunks] == [
        ("Pirmā daļa",),
        ("Pirmā daļa", "Apakšdaļa"),
        ("Otrā daļa",),
    ]
    assert [c.section_index for c in chunks] == [1, 2, 3]
    assert [c.ordinal for c in chunks] == [0, 1, 2]


def test_text_before_the_first_heading_is_section_one():
    chunks = make_chunks(
        [unit("paragraph", "Ievads."), unit("heading", "Daļa", 1), unit("paragraph", "Teksts.")]
    )
    assert [c.section_index for c in chunks] == [1, 2]
    assert chunks[0].heading_path == ()


def test_long_sections_split_near_the_target_size_with_overlap():
    paragraphs = [unit("paragraph", sentences(12, f"P{i}"), page=1 + i // 5) for i in range(30)]
    chunks = make_chunks([unit("heading", "Garā daļa", 1), *paragraphs])
    assert len(chunks) > 3
    assert all(c.heading_path == ("Garā daļa",) for c in chunks)
    assert all(c.token_estimate <= MAX_TOKENS + 5 for c in chunks)
    assert all(c.token_estimate >= 300 for c in chunks[:-1])
    for before, after in zip(chunks, chunks[1:], strict=False):
        head = after.text.split("\n\n")[0]
        assert head in before.text, "the next chunk opens with the end of the previous one"
        assert 0.03 < estimate_tokens(head) / before.token_estimate < 0.2
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 6


def test_a_giant_paragraph_splits_on_sentences():
    chunks = make_chunks([unit("paragraph", sentences(300))])
    assert len(chunks) > 3
    assert all(c.token_estimate <= MAX_TOKENS for c in chunks)
    assert all(c.text.rstrip().endswith("ž.") for c in chunks)


def test_a_paragraph_without_punctuation_still_splits():
    chunks = make_chunks([unit("paragraph", "vārds " * 5000)])
    assert len(chunks) > 3
    assert all(c.token_estimate <= MAX_TOKENS for c in chunks)


def test_overlap_tail_starts_on_a_sentence_or_word():
    tail = overlap_tail(sentences(40), 60)
    assert tail and tail[0].isupper()
    assert overlap_tail("kratki", 60) == ""


def test_extracted_doc_fills_heading_paths():
    doc = ExtractedDoc(
        [
            unit("heading", "A", 1),
            unit("heading", "B", 2),
            unit("paragraph", "x"),
            unit("heading", "C", 1),
        ]
    )
    assert [u.heading_path for u in doc.units] == [("A",), ("A", "B"), ("A", "B"), ("C",)]


def test_every_format_has_an_extractor():
    assert set(EXTRACTORS) == set(Format)


# --- blob store ---


def test_local_blob_store_round_trips_and_deletes(tmp_path):
    store = LocalBlobStore(tmp_path / "blobs")
    store.put("doc/v1", b"bytes")
    assert store.get("doc/v1") == b"bytes"
    store.put("doc/v1", b"newer")
    assert store.get("doc/v1") == b"newer"
    store.delete("doc/v1")
    store.delete("doc/v1")  # deleting twice is fine
    with pytest.raises(BlobError):
        store.get("doc/v1")


@pytest.mark.parametrize("key", ["../outside", "a/../../outside", "/abs/path", ""])
def test_local_blob_store_stays_inside_its_directory(tmp_path, key):
    with pytest.raises(BlobError):
        LocalBlobStore(tmp_path / "blobs").put(key, b"x")


# --- hidden HTML elements (DOC-01) ---

HIDDEN_PAGE = (
    "<html><body>"
    "<p>Pirmais pants ir redzams.</p>"
    "<div class='panta-doc-npk' style='display:none;'>471</div>"
    "<p>Otrais pants<span hidden> slēpts vārds</span> turpinās.</p>"
    '<div style="color: red; DISPLAY : NONE"><div>iekšējais</div>ārējais</div>'
    '<p style="visibility:hidden">neredzama rindkopa</p>'
    "<p>Trešais pants ir redzams.</p>"
    "</body></html>"
).encode()


def test_doc01_html_drops_elements_hidden_by_their_own_attributes():
    text = "\n".join(c.text for c in run(HIDDEN_PAGE, "likums.html").chunks)
    for shown in ("Pirmais pants ir redzams.", "Otrais pants turpinās.", "Trešais pants"):
        assert shown in text
    for hidden in ("471", "slēpts", "iekšējais", "ārējais", "neredzama"):
        assert hidden not in text, hidden


def test_doc01_a_hidden_paragraph_without_an_end_tag_hides_only_itself():
    page = "<body><p hidden>slēpts<p>Redzams teksts pēc tā.<br hidden>Vēl viena rinda.</body>"
    text = "\n".join(c.text for c in run(page.encode(), "a.html").chunks)
    assert "slēpts" not in text
    assert "Redzams teksts pēc tā." in text and "Vēl viena rinda." in text


def test_doc01_html_without_hidden_elements_reaches_the_parser_unchanged():
    from app.ingestion.htmlvisible import split_hidden

    page = "<p>Teksts ar <b>treknrakstu</b>, kurā vārds hidden un display:none ir saturs.</p>"
    assert split_hidden(page) == (page, [])
