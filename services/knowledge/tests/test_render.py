"""DOC-11, DOC-01: every document renders to a PDF and page images, and every chunk carries the
page it came from. A PDF upload skips conversion. Conversion tests need LibreOffice and skip with
a message when it is absent; the rasterizer, the paging, the limits, and the access rules run
everywhere. Synthetic files only (ADR-0008)."""

import io
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.config import Settings
from app.ingestion import render
from app.ingestion.extractors import Unit
from app.ingestion.filetype import Format
from app.ingestion.paging import assign_pages
from app.ingestion.pipeline import IngestConfig, IngestError, ingest
from app.ingestion.render import RenderConfig, RenderError
from app.ingestion.scanner import build_scanner
from app.main import app
from tests import corpus, files
from tests.conftest import SECRET
from tests.corpus import as_user, new_id, owner

PNG = b"\x89PNG\r\n\x1a\n"
LATVIAN = "āčēģīķļņšūž"


def find_soffice() -> str | None:
    found = os.environ.get("KNOWLEDGE_RENDER_SOFFICE") or shutil.which("soffice")
    if found:
        return found
    windows = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
    return str(windows) if windows.is_file() else None


SOFFICE = find_soffice()
needs_soffice = pytest.mark.skipif(
    SOFFICE is None,
    reason="LibreOffice (soffice) is not installed here; run these in the knowledge container",
)
CONFIG = RenderConfig(soffice=SOFFICE or "soffice", convert_timeout_s=180.0)
SCANNER = build_scanner(Settings(jwt_secret=SECRET))


def render_config(**limits) -> IngestConfig:
    return IngestConfig(render=RenderConfig(soffice=SOFFICE or "soffice", **limits))


def make_deck(slides, notes=None, hidden=()):
    """A valid PPTX with a title and a body line per slide. `notes` maps slide number to text."""
    from pptx import Presentation
    from pptx.util import Inches

    deck = Presentation()
    for number, (heading, body) in enumerate(slides, start=1):
        slide = deck.slides.add_slide(deck.slide_layouts[5])  # title only
        slide.shapes.title.text = heading
        box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(2))
        box.text_frame.text = body
        if notes and number in notes:
            slide.notes_slide.notes_text_frame.text = notes[number]
        if number in hidden:
            slide._element.set("show", "0")
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


DECK = [
    ("Pirmā palīdzība", "Žņaugu uzliek virs brūces un pievelk, līdz asiņošana apstājas."),
    ("Šoka pazīmes", "Bāla āda, ātrs pulss, aukstas ekstremitātes un apjukums."),
    ("Evakuācija", "Cietušo pārvieto uz drošu vietu un nodod ārstiem."),
]


def pdf_text(pdf: bytes) -> list[str]:
    """Page texts as pdfium reads them. pypdf garbles the Latvian letters in a LibreOffice PDF."""
    import pypdfium2

    document = pypdfium2.PdfDocument(pdf)
    return [page.get_textpage().get_text_range() for page in document]


# --- the rasterizer: no LibreOffice needed ---


def test_doc11_a_pdf_upload_skips_conversion_and_draws_every_page(monkeypatch):
    def never(*args, **kwargs):
        raise AssertionError("a PDF must not go through LibreOffice")

    monkeypatch.setattr(render, "convert_to_pdf", never)
    pdf = files.make_pdf([["Pirmā lapa"], ["Otrā lapa"], ["Trešā lapa"]])
    rendered = render.render(Format.PDF, pdf, RenderConfig())
    try:
        assert rendered.page_count == 3
        assert rendered.pdf is None  # the original bytes are the PDF
        for page in (1, 2, 3):
            assert rendered.image_path(page).read_bytes().startswith(PNG)
    finally:
        rendered.close()


def test_doc11_the_rasterizer_scales_a_page_to_the_configured_width():
    from PIL import Image

    rendered = render.render(Format.PDF, files.make_pdf([["x"]]), RenderConfig(image_width=800))
    try:
        with Image.open(rendered.image_path(1)) as image:
            assert image.width == 800
    finally:
        rendered.close()


def test_doc11_a_damaged_pdf_fails_with_a_readable_error():
    with pytest.raises(RenderError) as caught:
        render.render(Format.PDF, b"%PDF-1.4 not really", RenderConfig())
    assert caught.value.code == "render_failed"
    assert "drawn" in caught.value.message


def test_doc11_a_pdf_over_the_page_limit_is_refused():
    pdf = files.make_pdf([["a"], ["b"], ["c"]])
    with pytest.raises(RenderError) as caught:
        render.render(Format.PDF, pdf, RenderConfig(max_pages=2))
    assert "more than 2 pages" in caught.value.message


# --- paging: which page does each unit land on ---


def units(*texts):
    return [Unit("paragraph", text) for text in texts]


def test_doc01_paging_places_units_on_the_page_that_holds_their_text():
    pages = {1: "Pirmā lapa. Žņaugs uzliek virs brūces", 2: "Otrā lapa. Spiedošais pārsējs"}
    placed = assign_pages(units("Žņaugs uzliek virs brūces.", "Spiedošais pārsējs."), pages)
    assert [u.page for u in placed] == [1, 2]


def test_doc01_paging_matches_through_punctuation_case_and_accents():
    pages = {1: "intro", 2: "ZNAUGS: uzliek, virs bruces"}  # the PDF dropped the diacritics
    placed = assign_pages(units("Žņaugs uzliek virs brūces"), pages)
    assert placed[0].page == 2


def test_doc01_paging_never_moves_back_and_gives_a_lost_unit_the_page_before_it():
    pages = {1: "alfa beta", 2: "gamma delta", 3: "alfa beta"}
    placed = assign_pages(units("gamma delta", "alfa beta", "neatrodams teksts"), pages)
    assert [u.page for u in placed] == [2, 3, 3]


def test_doc01_paging_ignores_a_chance_match_far_ahead():
    pages = {1: "sākums", 2: "vidus", 3: "vidus", 4: "vidus", 5: "vidus", 6: "beigas"}
    placed = assign_pages(units("beigas"), pages)
    assert placed[0].page == 1  # more than the look-ahead away: kept on the current page


# --- the limits: a stand-in for LibreOffice that misbehaves ---


def fake_soffice(tmp_path, body_posix: str, body_windows: str) -> str:
    if sys.platform == "win32":
        path = tmp_path / "soffice.cmd"
        path.write_text(f"@echo off\r\n{body_windows}\r\n")
    else:
        path = tmp_path / "soffice"
        path.write_text(f"#!/bin/sh\n{body_posix}\n")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_doc11_a_conversion_over_the_time_cap_fails_with_a_readable_error(tmp_path):
    soffice = fake_soffice(tmp_path, "sleep 60", "ping -n 60 127.0.0.1 >nul")
    config = RenderConfig(soffice=soffice, convert_timeout_s=1.5)
    with pytest.raises(RenderError) as caught:
        render.convert_to_pdf(Format.DOCX, files.make_docx(), config)
    assert caught.value.code == "render_timeout"
    assert "longer than 1.5 seconds" in caught.value.message
    assert "PDF" in caught.value.message  # it says what to do next


def test_doc11_a_converter_that_dies_fails_the_upload_cleanly(tmp_path):
    soffice = fake_soffice(tmp_path, "exit 1", "exit /b 1")
    config = IngestConfig(render=RenderConfig(soffice=soffice, convert_timeout_s=20.0))
    with pytest.raises(IngestError) as caught:
        ingest(files.make_docx(), "a.docx", scanner=SCANNER, config=config)
    assert (caught.value.status, caught.value.code) == (422, "render_failed")
    assert "could not be converted" in caught.value.message


@pytest.mark.skipif(sys.platform == "win32", reason="address-space caps need a POSIX kernel")
def test_doc11_a_conversion_over_the_memory_cap_fails_with_a_readable_error(tmp_path):
    soffice = fake_soffice(tmp_path, f"exec {sys.executable} -c 'bytearray(2 * 1024**3)'", "")
    config = RenderConfig(soffice=soffice, convert_memory_mb=512, convert_timeout_s=30.0)
    with pytest.raises(RenderError) as caught:
        render.convert_to_pdf(Format.DOCX, files.make_docx(), config)
    assert caught.value.code == "render_failed"
    assert "memory" in caught.value.message


def test_doc11_a_missing_converter_is_a_503_not_a_crash():
    config = IngestConfig(render=RenderConfig(soffice="no-such-soffice-binary"))
    with pytest.raises(IngestError) as caught:
        ingest(files.make_docx(), "a.docx", scanner=SCANNER, config=config)
    assert (caught.value.status, caught.value.code) == (503, "renderer_unavailable")


def test_doc11_the_converter_never_sees_an_unscanned_file(monkeypatch):
    called = []
    monkeypatch.setattr(render, "convert_to_pdf", lambda *a, **k: called.append(a))
    from app.ingestion import pipeline

    monkeypatch.setattr(pipeline, "render", render.render)  # the real stage, with the spy inside
    eicar = files.make_docx([("p", files.EICAR_TEXT)])
    with pytest.raises(IngestError) as caught:
        ingest(eicar, "a.docx", scanner=SCANNER, config=render_config())
    assert caught.value.code == "malware_detected"
    assert called == []


def test_doc11_a_zip_bomb_is_refused_before_the_converter_runs(monkeypatch):
    called = []
    monkeypatch.setattr(render, "convert_to_pdf", lambda *a, **k: called.append(a))
    bomb = files.zip_bytes([("word/document.xml", b"A" * 5_000_000)])
    with pytest.raises(IngestError):
        ingest(bomb, "a.docx", scanner=SCANNER, config=render_config())
    assert called == []


# --- conversion with LibreOffice ---


@needs_soffice
def test_doc11_docx_converts_to_a_pdf_that_keeps_the_latvian_letters():
    docx_bytes = files.make_docx()
    pdf = render.convert_to_pdf(Format.DOCX, docx_bytes, CONFIG)
    text = " ".join(pdf_text(pdf))
    for letter in LATVIAN:
        assert letter in text, letter
    assert "Žņaugu uzliek virs brūces" in text


@needs_soffice
@pytest.mark.parametrize(
    "fmt, data",
    [(Format.TXT, files.make_txt()), (Format.HTML, files.make_html())],
    ids=["txt", "html"],
)
def test_doc11_text_and_html_convert_with_their_diacritics(fmt, data):
    text = " ".join(pdf_text(render.convert_to_pdf(fmt, data, CONFIG)))
    assert "Žņaugu" in text and all(letter in text for letter in LATVIAN)
    assert "neredzams skripts" not in text  # a script's source is not page text


HIDDEN_HTML = (
    "<html><body><p>331. pants. Redzams teksts.</p>"
    "<div class='panta-doc-npk' style='display:none;'>471</div>"
    "<p>Otrā rinda<span hidden>slēpts</span> ar asti.</p></body></html>"
).encode()


def test_doc11_the_renderer_never_receives_hidden_html_elements():
    prepared = render._prepare_input(Format.HTML, HIDDEN_HTML).decode("utf-8-sig")
    assert "471" not in prepared and "slēpts" not in prepared
    assert "331. pants. Redzams teksts." in prepared
    assert "Otrā rinda ar asti." in prepared  # the text after a hidden element stays


def test_doc11_html_with_nothing_hidden_is_prepared_as_before():
    page = "<html><body><p>Žņaugu uzliek virs brūces.</p></body></html>"
    assert render._prepare_input(Format.HTML, page.encode()).decode("utf-8-sig") == page


@needs_soffice
def test_doc11_a_hidden_html_element_is_not_on_the_page():
    text = " ".join(pdf_text(render.convert_to_pdf(Format.HTML, HIDDEN_HTML, CONFIG)))
    assert "Redzams teksts" in text and "471" not in text and "slēpts" not in text


@needs_soffice
def test_doc11_an_old_latvian_codepage_text_file_still_shows_its_letters():
    data = files.make_txt(encoding="cp1257")
    assert "Žņaugu" in " ".join(pdf_text(render.convert_to_pdf(Format.TXT, data, CONFIG)))


@needs_soffice
def test_doc11_a_deck_draws_one_page_per_slide_hidden_slides_included():
    deck = make_deck(DECK, hidden=(2,))
    rendered = render.render(Format.PPTX, deck, CONFIG)
    try:
        assert rendered.page_count == 3
        assert all(rendered.image_path(n).read_bytes().startswith(PNG) for n in (1, 2, 3))
    finally:
        rendered.close()


@needs_soffice
def test_doc11_every_chunk_of_a_deck_carries_its_slide_and_notes_stay_with_their_slide():
    deck = make_deck(DECK, notes={2: "Piezīme runātājam: pārbaudiet pulsu."})
    done = ingest(
        deck, "lekcija.pptx", scanner=SCANNER, config=render_config(convert_timeout_s=180)
    )
    try:
        assert done.page_count == 3
        assert all(c.page_start is not None for c in done.chunks)
        assert {p for c in done.chunks for p in (c.page_start, c.page_end)} == {1, 2, 3}
        noted = [c for c in done.chunks if "pārbaudiet pulsu" in c.text]
        assert [(c.page_start, c.page_end) for c in noted] == [(2, 2)]
        assert "rendered" in done.stage_times
    finally:
        done.close()


@needs_soffice
def test_doc11_a_docx_chunk_carries_the_page_the_pdf_puts_it_on():
    items = [("h1", "Garš dokuments")]
    for n in range(1, 7):
        items += [("h2", f"Nodaļa {n}"), ("p", f"Nodaļas {n} teksts. " + "Vārds " * 400)]
    done = ingest(
        files.make_docx(items),
        "garš.docx",
        scanner=SCANNER,
        config=render_config(convert_timeout_s=180),
    )
    try:
        assert done.page_count > 2
        pages = [c.page_start for c in done.chunks]
        assert all(p is not None for p in pages)
        assert pages == sorted(pages)  # the pages never go backwards
        assert pages[0] == 1 and pages[-1] > 1
        assert max(c.page_end for c in done.chunks) <= done.page_count
    finally:
        done.close()


@needs_soffice
def test_doc11_a_pptx_whose_page_count_differs_from_its_slides_is_refused(monkeypatch):
    real = render.render

    def short(fmt, data, config):
        rendered = real(fmt, data, config)
        rendered.page_count -= 1
        return rendered

    from app.ingestion import pipeline

    monkeypatch.setattr(pipeline, "render", short)
    with pytest.raises(IngestError) as caught:
        ingest(make_deck(DECK), "a.pptx", scanner=SCANNER, config=render_config())
    assert caught.value.code == "render_page_mismatch"
    assert "3 slides" in caught.value.message


# --- the pages API: access on every request ---


@pytest.fixture
def pages_env(index_env):
    """The upload environment with rendering switched on."""
    index_env.settings.render_enabled = True
    index_env.settings.render_soffice = SOFFICE or "soffice"
    index_env.settings.render_convert_timeout_s = 180.0
    return index_env


PDF_PAGES = [["Pirmā lapa"], ["Otrā lapa"], ["Trešā lapa"]]


def upload_file(name, data, classification="public", title="Lapas", content_type="application/pdf"):
    response = as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"classification": classification, "title": title},
        files={"file": (name, data, content_type)},
    )
    assert response.status_code == 202, response.text
    return response.json()["version"]


def test_doc11_a_pdf_upload_lists_its_pages_and_serves_each_image_and_the_original(pages_env):
    version = upload_file("lapas.pdf", files.make_pdf(PDF_PAGES))
    assert version["page_count"] == 3
    reader = as_user("learner", clearance="public")

    listing = reader.get(f"/v1/versions/{version['id']}/pages")
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["page_count"] == 3 and body["document_title"] == "Lapas"
    assert body["pdf_url"] == f"/v1/versions/{version['id']}/pdf"
    assert [p["page"] for p in body["pages"]] == [1, 2, 3]
    assert body["pages"][1]["image_url"] == f"/v1/versions/{version['id']}/pages/2/image"

    image = reader.get(body["pages"][2]["image_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.headers["x-content-type-options"] == "nosniff"
    assert image.headers["cache-control"] == "private, no-store"
    assert image.content.startswith(PNG)

    pdf = reader.get(body["pdf_url"])
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("inline")
    assert pdf.headers["x-content-type-options"] == "nosniff"
    assert pdf.content == files.make_pdf(PDF_PAGES)  # the uploaded bytes, not a copy


def test_doc11_a_page_serves_its_own_text(pages_env):
    version = upload_file("lapas.pdf", files.make_pdf(PDF_PAGES))
    reader = as_user("learner", clearance="public")
    response = reader.get(f"/v1/versions/{version['id']}/pages/2/text")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["version_id"], body["page"]) == (version["id"], 2)
    # These pages are short, so one chunk covers all three and appears whole on each of them.
    assert "Otrā lapa" in body["text"]
    assert response.headers["cache-control"] == "private, no-store"


def test_doc11_page_text_has_the_access_rules_of_the_page_image(pages_env):
    version = upload_file("slepena.pdf", files.make_pdf(PDF_PAGES), classification="restricted")
    path = f"/v1/versions/{version['id']}/pages/1/text"
    assert as_user("learner", clearance="internal").get(path).status_code == 404
    assert as_user("learner", clearance="restricted").get(path).status_code == 200
    service = as_user("service", sub="service:ai", clearance="restricted")
    assert service.get(path).status_code == 403
    assert TestClient(app).get(path).status_code == 401
    for n in (0, 4):
        missing = as_user("learner", clearance="restricted")
        assert missing.get(f"/v1/versions/{version['id']}/pages/{n}/text").status_code == 404


def test_doc11_a_page_outside_the_document_is_a_404(pages_env):
    version = upload_file("lapas.pdf", files.make_pdf(PDF_PAGES))
    reader = as_user("learner", clearance="public")
    for n in (0, 4, -1):
        assert reader.get(f"/v1/versions/{version['id']}/pages/{n}/image").status_code == 404


def test_doc11_pages_check_clearance_on_every_request(pages_env):
    version = upload_file("slepena.pdf", files.make_pdf(PDF_PAGES), classification="restricted")
    base = f"/v1/versions/{version['id']}"
    low = as_user("learner", clearance="internal")
    for path in (f"{base}/pages", f"{base}/pages/1/image", f"{base}/pdf"):
        assert low.get(path).status_code == 404, path
        assert as_user("learner", clearance="restricted").get(path).status_code == 200, path


def test_doc11_a_withdrawn_version_is_hidden_from_readers_and_open_to_curators(pages_env):
    version = upload_file("lapas.pdf", files.make_pdf(PDF_PAGES))
    path = f"/v1/versions/{version['id']}/pages"
    assert as_user("learner").get(path).status_code == 200
    assert owner().post(f"/v1/versions/{version['id']}/withdraw").status_code == 200
    assert as_user("learner").get(path).status_code == 404
    assert as_user("instructor").get(path).status_code == 404
    assert owner().get(path).status_code == 200  # the record stays readable for a curator


def test_doc11_a_service_principal_may_not_read_pages(pages_env):
    version = upload_file("lapas.pdf", files.make_pdf(PDF_PAGES))
    service = as_user("service", sub="service:ai", clearance="restricted")
    for suffix in ("/pages", "/pages/1/image", "/pdf"):
        assert service.get(f"/v1/versions/{version['id']}{suffix}").status_code == 403


def test_doc11_pages_need_a_token_and_a_real_version_id(pages_env):
    anonymous = TestClient(app)
    assert anonymous.get(f"/v1/versions/{new_id()}/pages").status_code == 401
    assert as_user("learner").get(f"/v1/versions/{new_id()}/pages").status_code == 404
    assert as_user("learner").get("/v1/versions/not-a-uuid/pdf").status_code == 404


def test_doc11_a_version_stored_before_rendering_answers_404_not_500(index_env):
    """index_env renders nothing, like the versions uploaded before this stage existed."""
    version = corpus.upload(corpus.BLEEDING)["version"]
    pdf_version = upload_file("lapas.pdf", files.make_pdf(PDF_PAGES), title="Vecā")
    reader = as_user("learner")
    assert reader.get(f"/v1/versions/{version['id']}/pages").status_code == 404
    assert reader.get(f"/v1/versions/{version['id']}/pdf").status_code == 404
    assert reader.get(f"/v1/versions/{pdf_version['id']}/pages/1/image").status_code == 404


@needs_soffice
def test_doc11_a_deck_upload_stores_the_pdf_and_the_slide_images_beside_the_original(pages_env):
    deck = make_deck(DECK)
    version = upload_file(
        "lekcija.pptx",
        deck,
        content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert version["page_count"] == 3
    reader = as_user("learner")
    pdf = reader.get(f"/v1/versions/{version['id']}/pdf")
    assert pdf.status_code == 200 and len(PdfReader(io.BytesIO(pdf.content)).pages) == 3
    assert "Žņaugu" in pdf_text(pdf.content)[0]
    assert reader.get(f"/v1/versions/{version['id']}/pages/3/image").content.startswith(PNG)
    stored = sorted(p.name for p in (pages_env.blob_dir).rglob("*") if p.is_file())
    assert stored.count("document.pdf") == 1 and stored.count("3.png") == 1


def test_doc11_a_duplicate_version_leaves_no_rendered_files_behind(pages_env):
    data = files.make_pdf(PDF_PAGES)
    first = as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"classification": "public", "title": "Pirmā"},
        files={"file": ("lapas.pdf", data, "application/pdf")},
    )
    assert first.status_code == 202
    before = sorted(p for p in pages_env.blob_dir.rglob("*") if p.is_file())
    again = as_user("instructor", sub="instr1").post(
        f"/v1/documents/{first.json()['document']['id']}/versions",
        data={"classification": "public"},
        files={"file": ("lapas.pdf", data, "application/pdf")},
    )
    assert again.status_code == 409
    assert sorted(p for p in pages_env.blob_dir.rglob("*") if p.is_file()) == before
