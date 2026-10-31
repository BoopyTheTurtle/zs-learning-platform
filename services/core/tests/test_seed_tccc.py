"""CNT-01, CNT-02, CNT-03: the TCCC seed creates one safety-critical draft course with a module per
deck, leaves module 5 out, and changes nothing when it runs again."""

import re
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import seed_tccc
from app.knowledge_client import UnknownDocument, get_knowledge_catalog, pick_version
from tests import courses_helpers
from tests.courses_helpers import version

empty_courses = courses_helpers.empty_courses

TOPICS = {
    1: "TCCC principi",
    2: "Medicīniskais ekipējums",
    3: "CUF",
    4: "TFC principi",
    6: "Dzīvībai bīstamas asiņošanas kontrole",
    7: "Elpceļu nodrošināšana",
    8: "Elpošanas novērtēšana un nodrošināšana",
    9: "Šoka atpazīšana",
    10: "Cirkulācija un asiņošanas kontrole",
    11: "Hipotermijas novēršana",
    12: "Galvas un acs ievainojumi",
    14: "Pretsāpju medikamenti un antibiotikas",
    15: "Brūču un apdegumu aprūpe",
    17: "Lūzumi",
    18: "Cietušā monitorēšana",
    19: "Pirmsevakuācijas un evakuācijas procedūras",
}


def deck_title(first: int, last: int) -> str:
    topic = TOPICS.get(first, "Papildu")
    return (
        f"TCCC modulis {first}: {topic}"
        if first == last
        else f"TCCC moduļi {first}–{last}: {topic}"
    )


def document(first: int, last: int, status: str = "published") -> dict:
    doc_id = uuid4()
    return {
        "id": str(doc_id),
        "title": deck_title(first, last),
        "latest_version": {"id": str(uuid4()), "document_id": str(doc_id), "status": status},
    }


@pytest.fixture
def documents() -> list[dict]:
    """What knowledge lists: the 16 decks in file-name order, which sorts 10 before 2."""
    docs = [document(first, last) for first, last in seed_tccc.EXPECTED_DECKS]
    return sorted(docs, key=lambda d: d["title"])


@pytest.fixture
def knowledge(db_app, documents):
    """Core resolves each deck's document through this stand-in for the knowledge service."""
    versions = {
        doc["id"]: [
            {**version(doc["id"], doc["latest_version"]["id"], "published", pages=12)},
        ]
        for doc in documents
    }

    class Catalog:
        def resolve(self, token, document_id, version_id):
            if str(document_id) not in versions:
                raise UnknownDocument
            return pick_version(versions[str(document_id)], str(document_id), version_id)

    db_app.dependency_overrides[get_knowledge_catalog] = Catalog
    return versions


@pytest.fixture
def instructor(login_as, knowledge):
    return login_as("instructor1")


def seed(instructor, documents):
    return seed_tccc.seed_course(instructor, seed_tccc.find_decks(documents))


def course_of(instructor) -> dict:
    (entry,) = instructor.get("/v1/catalog/courses").json()
    return instructor.get(f"/v1/courses/{entry['id']}").json()


def test_cnt01_seed_makes_one_safety_critical_draft_course(instructor, documents):
    outcome = seed(instructor, documents)
    course = course_of(instructor)
    assert outcome.course_created
    assert course["id"] == outcome.course_id
    assert course["safety_critical"] is True
    assert course["status"] == "draft"
    assert course["published_at"] is None


def test_cnt02_seed_makes_sixteen_modules_in_deck_order_without_module_5(instructor, documents):
    outcome = seed(instructor, documents)
    modules = course_of(instructor)["modules"]
    assert (outcome.modules_added, outcome.modules_kept) == (16, 0)
    assert [m["position"] for m in modules] == list(range(1, 17))
    numbers = [re.match(r"Modu\w+ (\d+)", m["title"]["lv"])[1] for m in modules]
    assert [int(n) for n in numbers] == [1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 14, 15, 17, 18, 19]
    assert modules[4]["title"]["lv"].startswith("Modulis 6")


def test_cnt02_combined_decks_are_one_module_each(instructor, documents):
    seed(instructor, documents)
    titles = [m["title"]["lv"] for m in course_of(instructor)["modules"]]
    assert [t for t in titles if "–" in t.split(":")[0]] == [
        "Moduļi 12–13: Galvas un acs ievainojumi",
        "Moduļi 15–16: Brūču un apdegumu aprūpe",
        "Moduļi 19–20: Pirmsevakuācijas un evakuācijas procedūras",
    ]


def test_cnt03_each_module_links_its_deck_document_by_id(instructor, documents):
    seed(instructor, documents)
    modules = course_of(instructor)["modules"]
    wanted = {d["id"]: d["latest_version"]["id"] for d in documents}
    assert {m["document_id"]: m["version_id"] for m in modules} == wanted
    assert {m["page_count"] for m in modules} == {12}


def test_cnt01_course_page_text_says_module_5_is_absent(instructor, documents):
    seed(instructor, documents)
    description = course_of(instructor)["description"]
    assert "5. moduļa" in description["lv"]
    assert "no module 5" in description["en"]


def snapshot(core_engine) -> list[tuple]:
    with core_engine.begin() as conn:
        courses = conn.execute(text("SELECT * FROM core.learning_courses ORDER BY id")).fetchall()
        modules = conn.execute(
            text("SELECT * FROM core.learning_modules ORDER BY course_id, position")
        ).fetchall()
    return [tuple(row) for row in courses + modules]


def test_cnt01_running_the_seed_twice_changes_nothing(instructor, documents, core_engine):
    seed(instructor, documents)
    before = snapshot(core_engine)
    second = seed(instructor, documents)
    assert snapshot(core_engine) == before
    assert (second.course_created, second.modules_added, second.modules_kept) == (False, 0, 16)
    assert len(before) == 1 + 16


def test_cnt02_a_second_run_completes_a_course_that_lost_a_module(instructor, documents):
    seed(instructor, documents)
    modules = course_of(instructor)["modules"]
    assert instructor.delete(f"/v1/modules/{modules[4]['id']}").status_code == 204
    again = seed(instructor, documents)
    rebuilt = course_of(instructor)["modules"]
    assert (again.modules_added, again.modules_kept) == (1, 15)
    assert [m["title"]["lv"] for m in rebuilt] == [m["title"]["lv"] for m in modules]
    assert [m["position"] for m in rebuilt] == list(range(1, 17))


def test_cnt02_an_instructors_title_edit_survives_a_second_run(instructor, documents):
    seed(instructor, documents)
    module = course_of(instructor)["modules"][0]
    renamed = {"lv": "Ievads", "en": "Introduction"}
    assert (
        instructor.patch(f"/v1/modules/{module['id']}", json={"title": renamed}).status_code == 200
    )
    seed(instructor, documents)
    assert course_of(instructor)["modules"][0]["title"] == renamed


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda docs: docs.pop(), "missing decks"),
        (lambda docs: docs.append(document(5, 5)), "unexpected decks: 5"),
        (lambda docs: docs.append(document(1, 1)), "duplicated decks: 1"),
    ],
)
def test_cnt02_decks_that_do_not_match_stop_the_seed_before_it_writes(
    instructor, documents, change, message
):
    change(documents)
    with pytest.raises(seed_tccc.SeedError, match=message):
        seed(instructor, documents)
    assert instructor.get("/v1/catalog/courses").json() == []


def test_cnt02_withdrawn_and_english_documents_are_not_decks(instructor, documents):
    documents.append({**document(1, 1, status="withdrawn")})
    documents.append(
        {"id": str(uuid4()), "title": "TCCC module 4: Principles and application of TFC"}
    )
    documents.append({"id": str(uuid4()), "title": "Lietošanas noteikumi"})
    assert len(seed_tccc.find_decks(documents)) == 16
