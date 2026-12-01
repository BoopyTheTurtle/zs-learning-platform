"""DOC-01, DOC-02, SEC-01: PowerPoint decks through the extractor, the pipeline, and the upload
route, on synthetic files (ADR-0008)."""

import unicodedata

import pytest
from fastapi.testclient import TestClient

from app.ingestion import zipguard
from app.ingestion.chunker import chunk
from app.ingestion.extractors import ExtractionError, PptxExtractor
from app.ingestion.filetype import Format, detect_format
from app.ingestion.pipeline import IngestConfig, IngestError, ingest
from app.ingestion.scanner import EicarStubScanner
from app.main import app
from tests import files, pptx_files
from tests.conftest import make_token
from tests.pptx_files import (
    REL_BASE,
    a_para,
    alternate,
    diagram_data,
    group,
    make_pptx,
    picture,
    shape,
    smartart,
    table,
    title,
)

SCANNER = EicarStubScanner()
PRESENTATION = (
    f'<p:presentation {pptx_files.P_NS}><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst>'
    "</p:presentation>"
).encode()
SLIDE_REL = f'<Relationship Id="rId1" Type="{REL_BASE}slide" Target="slides/slide1.xml"/>'
PPTX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def extract(data: bytes):
    return PptxExtractor().extract_with_report(data)


def run(data: bytes, name: str = "modulis.pptx", **config):
    return ingest(data, name, scanner=SCANNER, config=IngestConfig(**config))


def rejected(data: bytes, name: str = "modulis.pptx", **config) -> IngestError:
    with pytest.raises(IngestError) as caught:
        run(data, name, **config)
    return caught.value


def lv_deck():
    return make_pptx(
        [
            [title("Asiņošanas apturēšana"), shape("Spiediens uz brūci un pārsējs.", y=2000000)],
            [title("Žņaugs"), shape(files.LV_PARAGRAPH_3, y=2000000)],
        ]
    )


# --- slides become pages ---


def test_doc01_a_deck_is_detected_by_content_and_named_pptx():
    assert detect_format(lv_deck()) == Format.PPTX
    assert run(lv_deck()).format == Format.PPTX


def test_doc01_each_slide_is_one_page_and_its_own_chunk_with_the_title_as_heading():
    result = run(lv_deck())
    assert result.page_count == 2
    assert [(c.page_start, c.page_end) for c in result.chunks] == [(1, 1), (2, 2)]
    assert [c.heading_path for c in result.chunks] == [("Asiņošanas apturēšana",), ("Žņaugs",)]
    # The title opens the chunk text, so keyword and dense search see it.
    assert result.chunks[0].text.startswith("Asiņošanas apturēšana\n\nSpiediens uz brūci")


def test_doc01_slides_come_out_in_presentation_order_not_file_order():
    deck = make_pptx(
        [[title("Pirmā failā")], [title("Otrā failā")], [title("Trešā failā")]], order=[3, 1, 2]
    )
    doc, _ = extract(deck)
    headings = [u.text for u in doc.units if u.kind == "heading"]
    assert headings == ["Trešā failā", "Pirmā failā", "Otrā failā"]
    assert [u.page for u in doc.units if u.kind == "heading"] == [1, 2, 3]


def test_doc01_latvian_diacritics_survive_and_come_out_in_nfc():
    nfd = unicodedata.normalize("NFD", "āčēģīķļņšūž ĀČĒĢĪĶĻŅŠŪŽ")
    assert nfd != unicodedata.normalize("NFC", nfd)
    doc, _ = extract(make_pptx([[title("Burti"), shape(nfd)]]))
    text = doc.full_text()
    assert "āčēģīķļņšūž ĀČĒĢĪĶĻŅŠŪŽ" in text
    assert unicodedata.is_normalized("NFC", text)


def test_doc01_bullets_keep_their_dash_and_a_slide_title_in_a_list_is_not_lost():
    body = shape(
        a_para("Pamata rīcības plāns:"),
        a_para("Novērtē situāciju", bullet=True),
        a_para("Šķiro ievainotos", level=1),
    )
    doc, _ = extract(make_pptx([[title("Plāns"), body]]))
    assert "Pamata rīcības plāns:\n- Novērtē situāciju\n- Šķiro ievainotos" in doc.full_text()


def test_doc01_tables_become_rows_of_cells():
    deck = make_pptx(
        [[title("Žņaugu veidi"), table([["Veids", "Lietojums"], ["CAT", "Roka un kāja"]])]]
    )
    doc, report = extract(deck)
    assert "Veids | Lietojums\nCAT | Roka un kāja" in doc.full_text()
    assert report.tables == 1


def test_doc01_grouped_shapes_are_read_and_a_fallback_copy_is_not_read_twice():
    deck = make_pptx(
        [
            [
                title("Grupas"),
                group(shape("Pirmais grupā"), group(shape("Otrais iekšā"))),
                alternate(shape("Izvēlētais teksts"), shape("Rezerves kopija")),
            ]
        ]
    )
    text = extract(deck)[0].full_text()
    assert "Pirmais grupā" in text and "Otrais iekšā" in text
    assert text.count("Izvēlētais teksts") == 1
    assert "Rezerves kopija" not in text


def test_doc01_smartart_text_is_read_from_the_diagram_data():
    deck = make_pptx(
        [[title("Shēma"), smartart()]], diagrams={1: diagram_data("Apstādini", "Pārsien")}
    )
    doc, report = extract(deck)
    assert "Apstādini\nPārsien" in doc.full_text()
    assert "layout" not in doc.full_text()  # the presentation point carries no content
    assert report.smartart == 1


def test_doc01_speaker_notes_are_labelled_and_the_page_number_in_them_is_not_text():
    deck = make_pptx(
        [[title("Žņaugs"), shape("Uzliek virs brūces.")], [title("Bez piezīmēm")]],
        notes={1: ["Uzsver: stundu neatlaid.", "Pieraksti laiku."]},
    )
    doc, report = extract(deck)
    assert "Notes: Uzsver: stundu neatlaid.\nPieraksti laiku." in doc.full_text()
    assert report.notes == [1]
    assert not any(u.text == "1" for u in doc.units)


def test_doc01_a_slide_without_a_title_placeholder_takes_the_largest_one_line_text():
    cover = make_pptx(
        [
            [
                shape("Mazs paraksts", y=500000),
                shape(a_para("6. MODULIS: ASIŅOŠANA", size=3600), y=4000000),
                shape("Apakšvirsraksts"),
            ],
            [shape("Divas", "rindas bez virsraksta")],
        ]
    )
    doc, _ = extract(cover)
    headings = [u.text for u in doc.units if u.kind == "heading"]
    assert headings == ["6. MODULIS: ASIŅOŠANA", "Slide 2"]
    # The promoted line leaves the body: it stays once as the heading and once as the title line.
    assert [u.text for u in doc.units].count("6. MODULIS: ASIŅOŠANA") == 2


# --- what is dropped, and what is reported ---


def test_doc01_footer_slide_number_and_date_placeholders_and_number_fields_are_dropped():
    numbered = '<a:p><a:r><a:t>Lapa </a:t></a:r><a:fld type="slidenum"><a:t>9</a:t></a:fld></a:p>'
    slide = [
        title("Hipotermija"),
        shape("Silti ietin cietušo.", y=2000000),
        shape("#TCCC-CLS-PPT-17 Apr 24", ph="ftr"),
        shape("17", ph="sldNum"),
        shape("2026-10-28", ph="dt"),
        shape(numbered, y=3000000),
    ]
    text = extract(make_pptx([slide]))[0].full_text()
    assert "Silti ietin cietušo." in text
    assert "Lapa" in text and "9" not in text
    for gone in ("TCCC-CLS-PPT", "2026-10-28", "17"):
        assert gone not in text


def test_doc01_a_footer_typed_into_a_text_box_on_most_slides_is_stripped_and_listed():
    slides = [
        [
            title(f"Slaids {n}"),
            shape(f"Saturs {n}", y=2000000),
            shape("#TCCC-CLS-PPT-17", y=6500000),
        ]
        for n in range(1, 7)
    ]
    slides[1].append(shape("Vienreizējs teikums", y=3000000))
    doc, report = extract(make_pptx(slides))
    assert "#TCCC-CLS-PPT-17" not in doc.full_text()
    assert report.stripped == {"#TCCC-CLS-PPT-17": 6}
    assert "Saturs 3" in doc.full_text() and "Vienreizējs teikums" in doc.full_text()
    # The state-secret check still reads the stripped line.
    assert "#TCCC-CLS-PPT-17" in doc.lines()


def test_doc01_a_running_header_at_the_top_is_kept_because_it_names_the_topic():
    slides = [
        [shape("HIPOTERMIJA", y=200000), title(f"Slaids {n}"), shape(f"Saturs {n}", y=2000000)]
        for n in range(1, 7)
    ]
    doc, report = extract(make_pptx(slides))
    assert report.stripped == {}
    assert doc.full_text().count("HIPOTERMIJA") == 6


def test_doc01_a_line_on_a_few_slides_is_content_not_boilerplate():
    slides = [[title(f"Slaids {n}"), shape(f"Saturs {n}")] for n in range(1, 9)]
    for n in (0, 1):
        slides[n].append(shape("TU ESI ŠEIT", y=3000000))
    assert extract(make_pptx(slides))[1].stripped == {}
    short = [[title(f"Slaids {n}"), shape("Atkārtojums", y=3000000)] for n in range(1, 4)]
    assert extract(make_pptx(short))[1].stripped == {}  # three slides are too few to judge


def test_doc01_picture_only_slides_are_reported_and_leave_a_gap_in_the_pages():
    deck = make_pptx(
        [
            [title("Žņaugs"), shape("Teksts ir.", y=2000000)],
            [picture()],
            [shape("Teksts"), picture(), title("Attēls")],
            [],
        ]
    )
    doc, report = extract(deck)
    assert report.slides == 4
    assert report.image_only == [2]
    assert report.empty == [4]
    assert report.thin == [3]  # a title, three words, and a picture: the picture carries the point
    assert doc.page_count == 4
    pages = {c.page_start for c in chunk(doc.units)}
    assert pages == {1, 3}


def test_doc01_hidden_slides_are_read_and_reported():
    doc, report = extract(make_pptx([[title("Redzams")], [title("Slēpts")]], hidden=(2,)))
    assert report.hidden == [2]
    assert "Slēpts" in doc.full_text()


def test_doc01_a_deck_of_pictures_alone_is_rejected_as_having_no_text():
    assert rejected(make_pptx([[picture()], [picture()]])).code == "no_text"


def test_doc01_extraction_never_inflates_the_media():
    deck = make_pptx(
        [[title("Attēls"), picture()]], extra=[("ppt/media/image1.png", b"\x89PNG" * 9)]
    )
    read = []
    original = zipguard.BudgetedReader.read

    def spy(self, info):
        read.append(info.filename)
        return original(self, info)

    zipguard.BudgetedReader.read = spy
    try:
        extract(deck)
    finally:
        zipguard.BudgetedReader.read = original
    assert "ppt/media/image1.png" not in read
    assert "ppt/slides/slide1.xml" in read


def test_doc01_a_damaged_slide_fails_with_a_clear_error():
    bad = files.zip_bytes(
        [
            ("[Content_Types].xml", b"<Types/>"),
            ("ppt/presentation.xml", PRESENTATION),
            ("ppt/_rels/presentation.xml.rels", pptx_files.relationships(SLIDE_REL)),
            ("ppt/slides/slide1.xml", b"<p:sld"),
        ]
    )
    with pytest.raises(ExtractionError, match="PPTX"):
        extract(bad)
    assert rejected(bad).code == "extraction_failed"


# --- SEC-01: the state-secret check reads every line ---


def test_sec01_a_marking_in_the_footer_placeholder_rejects_the_deck():
    deck = make_pptx([[title("Saturs"), shape("SLEPENI", ph="ftr")]])
    assert rejected(deck).code == "classified_material_rejected"


def test_sec01_a_marking_in_a_slide_layout_rejects_the_deck():
    deck = make_pptx([[title("Saturs")]], layout_text="PILNĪGI SLEPENI")
    assert rejected(deck).code == "classified_material_rejected"


def test_sec01_a_marking_in_speaker_notes_rejects_the_deck():
    deck = make_pptx([[title("Saturs")]], notes={1: ["SEVIŠĶI SLEPENI"]})
    assert rejected(deck).code == "classified_material_rejected"


# --- DOC-02: scanner and security checks apply to a deck like any upload ---


def test_doc02_the_scanner_looks_inside_the_deck_including_its_media():
    deck = make_pptx(
        [[title("X")]], extra=[("ppt/media/image1.png", files.EICAR_TEXT.encode("ascii"))]
    )
    assert rejected(deck).code == "malware_detected"


@pytest.mark.parametrize(
    ("member", "fragment"),
    [
        ("ppt/vbaProject.bin", "macro"),
        ("ppt/embeddings/oleObject1.bin", "embedded"),
        ("ppt/activeX/activeX1.xml", "ActiveX"),
    ],
)
def test_doc02_macros_embedded_objects_and_activex_are_rejected(member, fragment):
    error = rejected(make_pptx([[title("X")]], extra=[(member, b"payload")]))
    assert (error.status, error.code) == (422, "active_content_rejected")
    assert fragment in error.message


def test_doc02_a_macro_enabled_content_type_is_rejected():
    types = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Override PartName="/ppt/presentation.xml" ContentType="application/'
        'vnd.ms-powerpoint.presentation.macroEnabled.main+xml"/></Types>'
    )
    assert (
        rejected(make_pptx([[title("X")]], content_types=types)).code == "active_content_rejected"
    )


@pytest.mark.parametrize(
    ("kind", "target"),
    [
        ("oleObject", "https://example.org/payload.bin"),
        ("attachedTemplate", "https://example.org/template.potx"),
        ("hyperlink", "file:///C:/Users/x/secret.docx"),
        ("hyperlink", "\\\\attacker\\share\\x"),
        ("image", "//attacker/share/x.png"),
    ],
)
def test_doc02_links_that_open_something_outside_the_file_are_rejected(kind, target):
    rel = (
        f'<Relationship Id="rIdX" Type="{REL_BASE}{kind}" Target="{target}" TargetMode="External"/>'
    )
    deck = make_pptx([[title("X")]], slide_rels={1: rel})
    assert rejected(deck).code == "active_content_rejected"


def test_doc02_an_ordinary_external_hyperlink_is_allowed():
    rel = (
        f'<Relationship Id="rIdX" Type="{REL_BASE}hyperlink" '
        'Target="https://www.sargs.lv/" TargetMode="External"/>'
    )
    assert run(make_pptx([[title("Saites"), shape("Teksts")]], slide_rels={1: rel})).chunks


def test_doc02_a_deck_that_inflates_past_the_budget_is_rejected_before_reading():
    deck = make_pptx([[title("X")]], extra=[("ppt/media/image1.png", b"\x00" * 3_000_000)])
    budget = zipguard.ZipBudget(max_uncompressed_bytes=1_000_000)
    assert rejected(deck, zip_budget=budget).code == "archive_rejected"
    ratio = zipguard.ZipBudget(max_ratio=50.0)
    assert rejected(deck, zip_budget=ratio).code == "archive_rejected"


def test_doc02_a_damaged_member_is_never_a_server_error():
    deck = files.break_member(
        files.zip_bytes(
            [("[Content_Types].xml", b"<Types/>"), ("ppt/presentation.xml", b"<p:presentation/>")],
            method=0,
        ),
        "ppt/presentation.xml",
        "crc",
    )
    assert rejected(deck).status == 422


def test_doc01_the_name_and_the_content_must_agree():
    assert rejected(lv_deck(), "modulis.docx").code == "type_mismatch"
    assert rejected(files.make_docx(), "modulis.pptx").code == "type_mismatch"
    assert rejected(files.make_txt(), "modulis.pptx").code == "type_mismatch"


# --- size limits: a higher one for Office packages ---


def test_doc01_decks_and_documents_get_the_office_limit_other_formats_the_default():
    deck = lv_deck()
    config = {"max_bytes": len(deck) - 1, "max_office_bytes": len(deck) + 1}
    assert run(deck, **config).chunks
    assert run(files.make_docx(), "kurss.docx", max_bytes=10, max_office_bytes=10**7).chunks
    plain = files.make_txt()
    assert (
        rejected(plain, "kurss.txt", max_bytes=len(plain) - 1, max_office_bytes=10**7).status == 413
    )
    over = rejected(deck, max_bytes=10, max_office_bytes=len(deck) - 1)
    assert (over.status, over.code) == (413, "file_too_large")


# --- the upload route and the original ---


@pytest.fixture
def curator(upload_env):
    token = make_token("owner1", "content_owner", clearance="restricted")
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def post(client, data, name="modulis.pptx"):
    return client.post(
        "/v1/documents",
        data={"classification": "public", "title": "TCCC modulis 1", "language": "lv"},
        files={"file": (name, data)},
    )


def test_doc01_the_upload_route_stores_a_deck_and_reports_its_slides(curator, upload_env):
    deck = make_pptx([[title("Žņaugs"), shape("Teksts")], [picture()], [title("Pārsējs")]])
    response = post(curator, deck)
    assert response.status_code == 202, response.text
    version = response.json()["version"]
    assert (version["format"], version["page_count"], version["status"]) == ("pptx", 3, "published")
    assert version["chunk_count"] == 2
    detail = curator.get(f"/v1/versions/{version['id']}")
    assert detail.status_code == 200
    assert detail.json()["extraction"]["pages_uncovered"] == [2]


def test_doc01_the_original_deck_downloads_as_an_attachment_with_its_media_type(curator):
    deck = lv_deck()
    version_id = post(curator, deck).json()["version"]["id"]
    original = curator.get(f"/v1/versions/{version_id}/original")
    assert original.status_code == 200
    assert original.content == deck
    assert original.headers["content-type"] == PPTX_MEDIA_TYPE
    assert original.headers["content-disposition"].startswith("attachment;")
    assert original.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in original.headers["content-security-policy"]


def test_doc01_the_route_accepts_a_deck_above_the_default_limit_but_not_above_the_office_limit(
    curator, upload_env
):
    deck = lv_deck()
    upload_env.settings.max_upload_bytes = 1000
    upload_env.settings.max_upload_bytes_office = len(deck) + 10
    assert post(curator, deck).status_code == 202
    upload_env.settings.max_upload_bytes_office = len(deck) - 10
    response = post(curator, deck, "citsmodulis.pptx")
    assert (response.status_code, response.json()["detail"]["code"]) == (413, "file_too_large")


def test_sec01_a_deck_with_a_macro_is_refused_by_the_route_and_nothing_is_stored(
    curator, upload_env
):
    response = post(curator, make_pptx([[title("X")]], extra=[("ppt/vbaProject.bin", b"x")]))
    assert response.status_code == 202
    ingestion = response.json()["version"]["ingestion"]
    failed = next(s for s in ingestion["stages"] if s["status"] == "failed")
    assert (failed["stage"], failed["error"]["code"]) == ("scan", "active_content_rejected")
    assert response.json()["version"]["chunk_count"] == 0
