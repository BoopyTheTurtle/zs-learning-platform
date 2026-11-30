"""DOC-01, DOC-03, SEC-01: a scanned PDF is read by an OCR engine instead of refused, and the
version says so. A fake engine stands in for the real one: the pipeline, the limits, the mark,
and the state-secret check run everywhere. The adapter runs against a stand-in binary. Tests
that need the real engine and its Latvian data skip with a message when either is absent.
Synthetic files only (ADR-0008)."""

import shutil
import subprocess
import sys
import time

import pytest
from PIL import Image

from app.config import Settings
from app.ingestion.extractors import ExtractedDoc, Unit
from app.ingestion.ocr import OcrConfig, OcrError, needs_ocr
from app.ingestion.ocr.engines import build_ocr
from app.ingestion.ocr.engines.tesseract import TesseractEngine
from app.ingestion.pipeline import IngestConfig, IngestError, ingest
from app.ingestion.render import RenderConfig, rasterize
from app.ingestion.scanner import EicarStubScanner
from app.main import app
from app.routes_documents import get_ocr_engine
from tests import files
from tests.corpus import as_user, owner

PNG = b"\x89PNG\r\n\x1a\n"
SCANNER = EicarStubScanner()
# Small page images keep the tests quick; the fake engine never looks at the pixels.
CONFIG = IngestConfig(ocr=OcrConfig(image_width=400))

PAGE_1 = (
    "ZEMESSARDZES LIKUMS\n\n"
    "Zemessargs dod zvērestu un pilda dienesta pienākumus saskaņā ar šo likumu.\n"
    "Zemessardzes uzdevums ir aizsargāt valsts teritoriju un atbalstīt iedzīvotājus."
)
PAGE_3 = "Sardzes reglaments nosaka sarga pienākumus, tiesības un atbildību sardzes laikā."


class FakeEngine:
    """Reads back the text a test assigned to each page number; a page without text is blank."""

    name = "fake-ocr"

    def __init__(self, pages=None, fail_on=None, delay=0.0):
        self.pages = pages or {}
        self.fail_on = fail_on or {}
        self.delay = delay
        self.seen: list[int] = []

    def read_page(self, image, *, timeout_s):
        page = int(image.stem)
        self.seen.append(page)
        assert image.read_bytes().startswith(PNG)
        time.sleep(self.delay)
        if page in self.fail_on:
            raise self.fail_on[page]
        return self.pages.get(page, "")


class NeverCalled:
    name = "never-called"

    def read_page(self, image, *, timeout_s):
        raise AssertionError("a file with a usable text layer must not reach the OCR engine")


def run(data, name="skenets.pdf", engine=None, config=CONFIG):
    return ingest(data, name, scanner=SCANNER, config=config, ocr_engine=engine)


def rejected(data, name="skenets.pdf", engine=None, config=CONFIG) -> IngestError:
    with pytest.raises(IngestError) as caught:
        run(data, name, engine, config)
    return caught.value


def damaged_pdf(first_line="Milit\x01r\x01 dienesta iek\x01rtas reglaments") -> bytes:
    """A text layer the way a phone scanner wrote one: a control code where each Latvian
    letter stood."""
    return files.make_pdf(
        [[first_line, "Karav\x13ra un zemessarga pien\x01kumi, ties\x13bas un atbild\x13ba."]]
    )


# --- the pipeline step ---


def test_doc03_a_scanned_pdf_is_read_by_ocr_and_chunks_carry_their_pages():
    engine = FakeEngine({1: PAGE_1, 3: "SARDZES REGLAMENTS\n\n" + PAGE_3})
    result = run(files.make_scan_pdf(3), engine=engine)
    assert engine.seen == [1, 2, 3]
    assert (result.text_source, result.ocr_engine) == ("ocr", "fake-ocr")
    assert result.page_count == 3
    assert result.language == "lv"
    by_page = {chunk.page_start: chunk for chunk in result.chunks}
    assert set(by_page) == {1, 3}  # page 2 is blank: no chunk claims it
    assert "dod zvērestu" in by_page[1].text
    assert by_page[1].heading_path == ("ZEMESSARDZES LIKUMS",)
    assert "Sardzes reglaments nosaka" in by_page[3].text
    assert by_page[3].heading_path == ("SARDZES REGLAMENTS",)
    assert (by_page[3].page_start, by_page[3].page_end) == (3, 3)


def test_doc03_a_pdf_with_a_real_text_layer_is_ingested_exactly_as_without_ocr():
    pdf = files.make_pdf([[files.LV_TITLE, *files.LV_PARAGRAPHS], [files.LV_PARAGRAPH_3]])
    plain = run(pdf, "kurss.pdf")
    with_engine = run(pdf, "kurss.pdf", engine=NeverCalled())
    assert with_engine.chunks == plain.chunks
    assert (with_engine.text_source, with_engine.ocr_engine) == ("file", None)
    assert (plain.text_source, plain.ocr_engine) == ("file", None)


@pytest.mark.parametrize(
    ("make", "name"),
    [(files.make_txt, "kurss.txt"), (files.make_html, "kurss.html"), (files.make_docx, "k.docx")],
)
def test_doc03_only_a_pdf_is_ever_sent_to_ocr(make, name):
    assert run(make(), name, engine=NeverCalled()).text_source == "file"
    assert rejected(b"  \n\n  ", "tukss.txt", engine=NeverCalled()).code == "no_text"


def test_doc03_a_damaged_text_layer_is_replaced_by_what_ocr_reads():
    pdf = damaged_pdf()
    assert "Militr dienesta iekrtas" in run(pdf).chunks[0].text  # as before OCR: letters lost
    result = run(pdf, engine=FakeEngine({1: "Militārā dienesta iekārtas reglaments. " + PAGE_3}))
    assert result.text_source == "ocr"
    assert "Militārā dienesta iekārtas reglaments" in result.chunks[0].text
    assert "Militr" not in result.chunks[0].text


def test_doc03_with_ocr_off_a_scan_is_refused_as_before():
    error = rejected(files.make_scan_pdf(2))
    assert (error.status, error.code) == (422, "no_text")
    assert "switched off" in error.message


def test_doc03_a_scan_ocr_reads_nothing_from_is_refused():
    error = rejected(files.make_scan_pdf(2), engine=FakeEngine())
    assert (error.status, error.code) == (422, "no_text")
    assert "OCR read none" in error.message


def test_doc03_a_thin_text_layer_survives_when_ocr_reads_nothing():
    pdf = files.make_pdf([["Attēls 1. Žņaugs."]])
    engine = FakeEngine()
    result = run(pdf, engine=engine)
    assert engine.seen == [1]  # too little text for a page, so the engine was asked
    assert (result.text_source, result.ocr_engine) == ("file", None)
    assert "Žņaugs" in result.chunks[0].text


def test_doc03_the_trigger_is_thin_or_damaged_text_judged_for_the_whole_document():
    config = OcrConfig(min_chars_per_page=50, max_control_share=0.01)

    def doc(chars, pages, controls=0):
        return ExtractedDoc([Unit("paragraph", "a" * chars)], pages, control_chars=controls)

    assert needs_ocr(ExtractedDoc([], page_count=3), config)
    assert needs_ocr(doc(149, 3), config)  # page numbers, a scanner's stamp
    assert not needs_ocr(doc(150, 3), config)  # one typed page among pictures keeps its text
    assert not needs_ocr(doc(10_000, 3, controls=100), config)  # 1%: stray codes
    assert needs_ocr(doc(10_000, 3, controls=101), config)


# --- SEC-01: the state-secret check reads OCR text too ---


@pytest.mark.parametrize("marking", ["SLEPENI", "NATO SECRET", "Valsts noslēpums"])
def test_sec01_a_marking_ocr_reads_on_a_scanned_page_rejects_the_document(marking):
    engine = FakeEngine({1: PAGE_1, 2: f"{marking}\n\n{PAGE_3}"})
    error = rejected(files.make_scan_pdf(2), engine=engine)
    assert error.code == "classified_material_rejected"


def test_sec01_a_marking_in_the_text_layer_ocr_replaced_still_rejects():
    pdf = damaged_pdf(first_line="SLEPENI")
    error = rejected(pdf, engine=FakeEngine({1: PAGE_1}))  # the engine missed the banner
    assert error.code == "classified_material_rejected"


# --- the limits ---


def test_doc03_a_scan_over_the_page_limit_is_refused_before_any_page_is_read():
    engine = FakeEngine({1: PAGE_1})
    config = IngestConfig(ocr=OcrConfig(max_pages=2, image_width=400))
    error = rejected(files.make_scan_pdf(3), engine=engine, config=config)
    assert (error.status, error.code) == (422, "ocr_page_limit")
    assert "3 pages" in error.message and "at most 2" in error.message
    assert engine.seen == []


def test_doc03_ocr_stops_at_its_time_budget_for_the_document():
    engine = FakeEngine({1: PAGE_1}, delay=0.3)
    config = IngestConfig(ocr=OcrConfig(timeout_s=0.2, image_width=400))
    error = rejected(files.make_scan_pdf(3), engine=engine, config=config)
    assert (error.status, error.code) == (422, "ocr_timeout")
    assert "page 2 of 3" in error.message
    assert engine.seen == [1]


def test_doc03_a_page_never_gets_more_time_than_the_document_has_left():
    seen = []

    class Watch(FakeEngine):
        def read_page(self, image, *, timeout_s):
            seen.append(timeout_s)
            return super().read_page(image, timeout_s=timeout_s)

    config = IngestConfig(ocr=OcrConfig(page_timeout_s=7.0, timeout_s=5.0, image_width=400))
    run(files.make_scan_pdf(2), engine=Watch({1: PAGE_1}), config=config)
    assert len(seen) == 2 and all(0 < value <= 5.0 for value in seen)


def test_doc03_a_page_the_engine_cannot_read_fails_the_upload_and_names_the_page():
    broken = OcrError("ocr_failed", "The OCR engine could not read the page image.")
    error = rejected(files.make_scan_pdf(3), engine=FakeEngine({1: PAGE_1}, fail_on={2: broken}))
    assert (error.status, error.code) == (422, "ocr_failed")
    assert error.message.startswith("Page 2: ")


def test_doc03_a_missing_engine_is_a_503_and_stores_nothing():
    gone = OcrError("ocr_unavailable", "The OCR engine is not installed. Try again later.", 503)
    error = rejected(files.make_scan_pdf(1), engine=FakeEngine(fail_on={1: gone}))
    assert (error.status, error.code) == (503, "ocr_unavailable")
    assert not error.message.startswith("Page")


def test_doc03_the_ocr_engine_never_sees_an_unscanned_file():
    engine = FakeEngine({1: PAGE_1})
    eicar = files.make_scan_pdf(1) + files.EICAR_TEXT.encode()
    assert rejected(eicar, engine=engine).code == "malware_detected"
    assert engine.seen == []


def test_doc03_ocr_page_images_are_wide_and_grey(tmp_path):
    texts = rasterize(
        files.make_scan_pdf(1), tmp_path, RenderConfig(image_width=1200), grayscale=True
    )
    assert texts == [""]
    with Image.open(tmp_path / "1.png") as image:
        assert (image.width, image.mode) == (1200, "L")


# --- the engine is chosen by configuration ---


def test_doc03_the_engine_is_chosen_by_name_and_off_means_none():
    assert Settings.model_fields["ocr_engine"].default == "off"  # unchanged until switched on
    assert build_ocr(Settings(ocr_engine="off")) is None
    engine = build_ocr(Settings(ocr_engine="tesseract", ocr_languages="lv, en"))
    assert (engine.name, engine.languages) == ("tesseract", ("lv", "en"))
    with pytest.raises(RuntimeError, match="unknown KNOWLEDGE_OCR_ENGINE"):
        build_ocr(Settings(ocr_engine="nope"))


# --- the adapter, against a stand-in binary ---


def stand_in(tmp_path, body: str) -> tuple[str, ...]:
    """A command that runs `body` in place of the engine's binary."""
    script = tmp_path / "engine.py"
    script.write_text(body, encoding="utf-8")
    return (sys.executable, str(script))


@pytest.fixture
def page_image(tmp_path):
    path = tmp_path / "1.png"
    Image.new("L", (200, 100), 255).save(path)
    return path


ECHO = (
    "import sys\n"
    "text = 'Žņaugu uzliek virs brūces.\\n' + '|'.join(sys.argv[1:])\n"
    "sys.stdout.buffer.write(text.encode('utf-8'))\n"
)


def test_doc03_the_adapter_hands_over_the_image_and_languages_and_returns_utf8(
    tmp_path, page_image
):
    engine = TesseractEngine(command=stand_in(tmp_path, ECHO), data_dir="/srv/ocr-data")
    text = engine.read_page(page_image, timeout_s=30)
    first, arguments = text.split("\n")
    assert first == "Žņaugu uzliek virs brūces."
    assert arguments.split("|") == [
        str(page_image), "stdout", "-l", "lav+eng", "--psm", "3", "--tessdata-dir", "/srv/ocr-data"
    ]  # fmt: skip
    assert "://" not in arguments  # a local file, never an address the engine could fetch


def test_doc03_the_adapter_gives_the_engine_a_bare_environment(tmp_path, page_image, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "must-not-leak")
    monkeypatch.setenv("KNOWLEDGE_DATABASE_URL_RW", "postgresql://must-not-leak")
    body = "import os, sys\nsys.stdout.write(' '.join(sorted(os.environ)))\n"
    names = TesseractEngine(command=stand_in(tmp_path, body)).read_page(page_image, timeout_s=30)
    assert "JWT_SECRET" not in names and "KNOWLEDGE_DATABASE_URL_RW" not in names


def test_doc03_the_adapter_stops_a_page_over_its_time_cap(tmp_path, page_image):
    engine = TesseractEngine(command=stand_in(tmp_path, "import time\ntime.sleep(120)\n"))
    started = time.monotonic()
    with pytest.raises(OcrError) as caught:
        engine.read_page(page_image, timeout_s=1.0)
    assert (caught.value.status, caught.value.code) == (422, "ocr_timeout")
    assert time.monotonic() - started < 30


def test_doc03_a_missing_binary_is_a_503_not_a_crash(page_image):
    with pytest.raises(OcrError) as caught:
        TesseractEngine(command=("no-such-ocr-binary",)).read_page(page_image, timeout_s=5)
    assert (caught.value.status, caught.value.code) == (503, "ocr_unavailable")


def test_doc03_missing_language_data_is_a_503_even_when_the_engine_exits_cleanly(
    tmp_path, page_image
):
    # The engine prints the failure and reads on with the languages it has: Latvian read as
    # English would pass for a result.
    body = (
        "import sys\n"
        "sys.stderr.write(\"Failed loading language 'lav'\\n\")\n"
        "sys.stdout.write('Zemessardzes likums read without its letters')\n"
    )
    with pytest.raises(OcrError) as caught:
        TesseractEngine(command=stand_in(tmp_path, body)).read_page(page_image, timeout_s=30)
    assert (caught.value.status, caught.value.code) == (503, "ocr_unavailable")


def test_doc03_an_engine_that_dies_on_a_page_is_a_422(tmp_path, page_image):
    body = "import sys\nsys.stderr.write('Error in pixRead')\nsys.exit(1)\n"
    with pytest.raises(OcrError) as caught:
        TesseractEngine(command=stand_in(tmp_path, body)).read_page(page_image, timeout_s=30)
    assert (caught.value.status, caught.value.code) == (422, "ocr_failed")


# --- the real engine: runs where the binary and its Latvian data are installed ---


def find_engine() -> str | None:
    binary = shutil.which("tesseract")
    if binary is None:
        return None
    try:
        listed = subprocess.run(
            [binary, "--list-langs"], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return binary if {"lav", "eng"} <= set(listed.stdout.split()) else None


def find_font():
    from PIL import ImageFont

    for name in ("DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, 44)
        except OSError:
            continue
    return None


ENGINE = find_engine()
needs_ocr_engine = pytest.mark.skipif(
    ENGINE is None or find_font() is None,
    reason="the OCR engine, its Latvian data, or a font with Latvian letters is not installed "
    "here; run these in the knowledge container",
)
PRINTED = [
    "Zemessardzes likums",
    "Zemessargs dod zvērestu Latvijas Republikai.",
    "Sardzes reglaments nosaka sarga pienākumus.",
    "Karavīra un zemessarga atšķirības zīmes.",
]


def printed_page() -> Image.Image:
    from PIL import ImageDraw

    sheet = Image.new("L", (1240, 1754), 255)
    draw = ImageDraw.Draw(sheet)
    for row, line in enumerate(PRINTED):
        draw.text((90, 120 + 110 * row), line, fill=0, font=find_font())
    return sheet


@needs_ocr_engine
def test_doc03_the_real_engine_reads_printed_latvian_with_its_diacritics():
    pdf = files.make_scan_pdf(images=[printed_page()])
    result = run(pdf, engine=build_ocr(Settings(ocr_engine="tesseract")), config=IngestConfig())
    text = "\n".join(chunk.text for chunk in result.chunks)
    assert (result.text_source, result.ocr_engine) == ("ocr", "tesseract")
    for words in ("Zemessardzes likums", "zvērestu", "pienākumus", "atšķirības zīmes"):
        assert words in text, text


# --- the mark reaches the database, the API, and the audit log ---


def post_pdf(pdf: bytes, title="Skenēts dokuments"):
    return as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"title": title, "classification": "public"},
        files={"file": ("skenets.pdf", pdf, "application/pdf")},
    )


def test_doc03_a_version_read_by_ocr_says_so_in_the_api_and_the_audit_log(upload_env):
    upload_env.settings.ocr_image_width = 400
    app.dependency_overrides[get_ocr_engine] = lambda: FakeEngine({1: PAGE_1, 2: PAGE_3})
    response = post_pdf(files.make_scan_pdf(2))
    assert response.status_code == 201, response.text
    version = response.json()["version"]
    assert (version["text_source"], version["ocr_engine"]) == ("ocr", "fake-ocr")
    assert (version["page_count"], version["status"]) == (2, "published")
    assert response.json()["document"]["latest_version"]["text_source"] == "ocr"

    listed = owner().get(f"/v1/documents/{version['document_id']}/versions").json()
    assert [(v["text_source"], v["ocr_engine"]) for v in listed] == [("ocr", "fake-ocr")]
    detail = owner().get(f"/v1/versions/{version['id']}").json()
    assert (detail["text_source"], detail["ocr_engine"]) == ("ocr", "fake-ocr")
    assert detail["extraction"]["pages_uncovered"] == []

    uploaded = [e for e in upload_env.sink.events if e.action == "version.upload"]
    assert [e.detail.get("ocr_engine") for e in uploaded] == ["fake-ocr"]


def test_doc03_a_version_read_from_its_file_says_file_and_names_no_engine(upload_env):
    app.dependency_overrides[get_ocr_engine] = lambda: NeverCalled()
    pdf = files.make_pdf([[files.LV_TITLE, *files.LV_PARAGRAPHS]])
    version = post_pdf(pdf, "Rakstīts dokuments").json()["version"]
    assert (version["text_source"], version["ocr_engine"]) == ("file", None)
    uploaded = [e for e in upload_env.sink.events if e.action == "version.upload"]
    assert "ocr_engine" not in uploaded[0].detail


def test_doc03_with_ocr_off_the_api_refuses_a_scan_and_stores_nothing(upload_env):
    response = post_pdf(files.make_scan_pdf(1))  # the default configuration: no engine
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "no_text"
    assert owner().get("/v1/documents").json() == []


def test_doc03_a_failing_engine_fails_the_upload_and_stores_nothing(upload_env):
    upload_env.settings.ocr_image_width = 400
    gone = OcrError("ocr_unavailable", "The OCR engine is not installed. Try again later.", 503)
    app.dependency_overrides[get_ocr_engine] = lambda: FakeEngine(fail_on={1: gone})
    response = post_pdf(files.make_scan_pdf(1))
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ocr_unavailable"
    assert owner().get("/v1/documents").json() == []
    assert upload_env.sink.events == []
