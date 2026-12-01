"""DOC-03, DOC-10, RAG-01 (#268): chunks follow a document's numbered units, a long unit is
windowed with its head, and coverage is counted. Synthetic text only (ADR-0008)."""

import random

from sqlalchemy import text

from app.ingestion.chunker import chunk_units, non_space
from app.ingestion.extractors import PdfExtractor, TextExtractor
from tests import corpus
from tests.test_answer import PASSAGE, ask

LAW = """1. pants. Likuma mērķis

Šā likuma mērķis ir noteikt zemessargu apmācības kārtību.

2. pants. Apmācības kārtība

1. Zemessargs apmācībā piedalās pēc komandiera rīkojuma un saskaņā ar apmācības plānu.
2. Komandieris pirms apmācības pārbauda, vai katram zemessargam ir formas tērps un ekipējums.
3. Apmācības vadītājs katru apmācību beigās sastāda atskaiti par izpildītajiem uzdevumiem.

3. pants. Atbildība

1. Par apmācības drošību atbild apmācības vadītājs, un viņš apturēt apmācību var jebkurā brīdī.
2. Zemessargs nekavējoties ziņo komandierim par savainojumu, kas gūts apmācības laikā.

Pārejas noteikumi

1. Līdz jaunā plāna apstiprināšanai piemēro iepriekšējo apmācības plānu.

1. pielikums

Apmācības plāna paraugs: katrs mēnesis satur vismaz divas nodarbības laukā.
"""

STANDARD = """1 Scope

This standard defines the drill.

14 Evacuation

14.3 Casualty carry

The two-person carry is used when the casualty cannot walk and the route is short.

14.4 Litter carry

The litter carry is used for long routes.

ANNEX A Checklist

Check the radio, the litter, and the water before each drill.
"""


def units_of(raw: str):
    return TextExtractor().extract(raw.encode()).units


def nonspace_total(raw: str) -> int:
    return sum(1 for ch in raw if not ch.isspace())


def test_doc03_legal_units_are_recognised_with_stable_ids():
    result = chunk_units(units_of(LAW))
    ids = [c.unit_id for c in result.chunks]
    assert ids == [
        "pants-1",
        "pants-2",
        "pants-2/1",
        "pants-2/2",
        "pants-2/3",
        "pants-3",
        "pants-3/1",
        "pants-3/2",
        "transitional",
        "transitional/1",
        "annex-1",
    ]
    point = result.chunks[3]
    assert point.heading_path == ("2. pants. Apmācības kārtība", "2. punkts")
    assert point.text.startswith("2. Komandieris")
    annex = result.chunks[-1]
    assert annex.heading_path == ("1. pielikums",)


def test_doc03_decimal_sections_and_annex_headings_carry_number_and_title():
    result = chunk_units(units_of(STANDARD))
    by_id = {c.unit_id: c for c in result.chunks}
    assert "14/14.3" in by_id or any(i.endswith("14.3") for i in by_id)
    carry = next(c for c in result.chunks if "two-person" in c.text)
    assert carry.heading_path[-1] == "14.3 Casualty carry"
    assert carry.unit_id.endswith("14.3")
    annex = next(c for c in result.chunks if "radio" in c.text)
    assert annex.unit_id.endswith("annex-A")


def test_doc03_a_unit_that_fits_is_one_chunk():
    result = chunk_units(units_of(LAW))
    second = [c for c in result.chunks if c.unit_id == "pants-2/2"]
    assert len(second) == 1


def test_doc03_a_long_unit_becomes_windows_that_share_the_unit_id_and_head():
    rng = random.Random(7)
    words = ["zemessargs", "apmācība", "komandieris", "formas", "tērps", "uzdevums", "plāns"]
    body = " ".join(rng.choice(words) for _ in range(2500)) + "."
    raw = f"4. pants. Garais pants\n\n{body}\n"
    result = chunk_units(units_of(raw))
    assert len(result.chunks) > 1
    assert {c.unit_id for c in result.chunks} == {"pants-4"}
    assert {c.heading_path for c in result.chunks} == {("4. pants. Garais pants",)}


def test_doc10_characters_in_chunks_equal_characters_extracted():
    for raw in (LAW, STANDARD):
        units = units_of(raw)
        result = chunk_units(units)
        extracted = sum(non_space(u.text) for u in units)
        indexed = sum(c.core_chars for c in result.chunks) + result.heading_chars
        assert extracted == indexed == nonspace_total(raw)


def test_doc10_no_text_is_lost_in_a_long_unit_or_an_unbroken_word():
    rng = random.Random(3)
    body = " ".join(rng.choice(["alfa", "beta", "gamma", "delta"]) for _ in range(6000))
    raw = f"5. pants. Gara\n\n{body}\n\n{'x' * 9000}\n"
    units = units_of(raw)
    result = chunk_units(units)
    assert sum(c.core_chars for c in result.chunks) + result.heading_chars == nonspace_total(raw)


def test_doc03_a_numbered_points_first_line_is_not_cut_off_as_a_heading():
    # A PDF puts the first line of a point on a line of its own. The line looks like a heading,
    # and its sentence continues in lower case on the next line.
    raw = (
        "14. Soļa apmācība notiek šādi\n"
        "ar komandu «Soļo!» zemessargi sāk soļot, un komandieris novērtē soļa garumu.\n\n"
        "15. Apstāšanās notiek šādi\n"
        "ar komandu «Stāt!» zemessargi apstājas un savieno papēžus."
    )
    units = [u for u in units_of(raw)]
    result = chunk_units(units)
    texts = [c.text for c in result.chunks]
    assert any(t.startswith("14. Soļa apmācība notiek šādi ar komandu") for t in texts)
    assert all(t[:1].isdigit() for t in texts)
    assert all(
        not c.heading_path or c.heading_path[0][:2] not in ("14", "15") for c in result.chunks
    )


def test_doc03_a_list_of_short_steps_stays_one_chunk():
    raw = "Pirmā palīdzība\n\n1. Pārbaudi pulsu\n2. Zvani 112\n3. Uzliec žņaugu\n"
    result = chunk_units(units_of(raw))
    assert len(result.chunks) == 1


def test_doc03_a_pdf_keeps_its_points_whole():
    from tests import files

    pdf = files.make_pdf(
        [
            [
                "14. Soļa apmācība notiek šādi",
                "ar komandu Solo zemessargi sak solot, un komandieris novertē sola garumu.",
            ]
        ]
    )
    units = PdfExtractor().extract(pdf).units
    result = chunk_units(units)
    assert result.chunks[0].text.startswith("14. Soļa apmācība notiek šādi ar komandu")


# The upload route, search, and answer on a long synthetic document.


def long_document() -> tuple[str, str, str]:
    """About 200 pages of invented text (480 sections of 2,500 characters) with a marker word
    deep in section 14.3 and another deep in an annex of 60,000 characters."""
    rng = random.Random(11)
    vocabulary = [f"vārds{n}" for n in range(400)]

    def filler(characters: int) -> str:
        out, size = [], 0
        while size < characters:
            word = rng.choice(vocabulary)
            out.append(word)
            size += len(word) + 1
        return " ".join(out) + "."

    parts = []
    for chapter in range(1, 21):
        parts.append(f"{chapter} Nodaļa {chapter}")
        for section in range(1, 25):
            number = f"{chapter}.{section}"
            body = filler(2500)
            if number == "14.3":
                body = filler(1800) + " Evakuācijas signāls ir dzeltens karogs. " + filler(600)
            parts += [f"{number} Sadaļa {number}", body]
    annex = filler(30000) + " Rezerves frekvence ir septiņsimt kiloherci. " + filler(30000)
    parts += ["ANNEX B Radio plāns", annex]
    return "\n\n".join(parts), "dzeltens karogs", "septiņsimt kiloherci"


def test_rag01_doc03_an_answer_in_section_14_3_and_in_an_annex_is_found(index_env):
    raw, deep_section, deep_annex = long_document()
    result = corpus.as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"classification": "public", "title": "Garais standarts"},
        files={"file": ("long.txt", raw.encode())},
    )
    assert result.status_code == 202, result.text
    version_id = result.json()["version"]["id"]

    with index_env.engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT chars_extracted, chars_indexed, sections, chunk_count"
                " FROM document_versions WHERE id = :v"
            ),
            {"v": version_id},
        ).one()
        windows = conn.execute(
            text("SELECT count(*) FROM chunks WHERE unit_id LIKE '%annex-B'")
        ).scalar_one()
    assert row.chars_extracted == row.chars_indexed == nonspace_total(raw)
    assert row.chunk_count > 480
    assert windows > 20  # the annex is windowed, not cut

    for phrase in ("evakuācijas signāls dzeltens karogs", "rezerves frekvence septiņsimt"):
        found = corpus.search(phrase, top_k=5).json()["results"]
        assert found, phrase
        assert any(deep_section in r["text"] or deep_annex in r["text"] for r in found), phrase
    # One result per unit: the annex has many windows and returns once.
    annex_hits = [
        r
        for r in corpus.search("Radio plāns frekvence", top_k=10).json()["results"]
        if r["heading_path"] and r["heading_path"][-1].startswith("ANNEX B")
    ]
    assert len(annex_hits) <= 1

    sentence = "Evakuācijas signāls ir dzeltens karogs."

    def quote_the_sentence(messages):
        for number, passage in PASSAGE.findall(messages[-1]["content"]):
            if sentence in passage:
                return f"[{number}] «{sentence}»"
        return "NO_ANSWER"

    index_env.gateway.replies = [quote_the_sentence]
    answer = ask("Kāds ir evakuācijas signāls?")
    assert answer.status_code == 200, answer.text
    assert "dzeltens karogs" in answer.text


def test_doc10_a_pdf_page_with_no_text_is_counted_and_the_version_still_publishes(index_env):
    from tests import files

    pdf = files.make_pdf([["Pirmā lapa ar tekstu."], [], ["Trešā lapa ar tekstu."]])
    result = corpus.as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"classification": "public", "title": "Ar tukšu lapu"},
        files={"file": ("a.pdf", pdf)},
    )
    assert result.status_code == 202, result.text
    with index_env.engine.connect() as conn:
        row = conn.execute(text("SELECT empty_pages, status FROM document_versions")).one()
    assert row.status == "published"
    assert row.empty_pages == [2]
