"""CNT-01, LRN-09, AUT-02, ADR-0015: a module covers a page range of its document (#241)."""

import pytest
from sqlalchemy import text

from app import course_progress
from app.deck_client import get_deck_source
from app.gateway_client import get_gateway
from tests import courses_helpers
from tests import test_question_drafting as base
from tests.courses_helpers import ID, PAGES, add_module, make_course, publish
from tests.drafting_helpers import settle
from tests.questions_helpers import question_body

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
instructor = base.instructor
owner = base.owner


@pytest.fixture(autouse=True)
def ai_on(login_as, catalog):
    """`test_question_stats_ai` leaves the AI switch off in the shared database."""
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200


@pytest.fixture
def course(instructor):
    return make_course(instructor)


def ranged(instructor, course, first=2, last=3):
    return add_module(instructor, course["id"], first_page=first, last_page=last)


def test_cnt01_a_module_without_a_range_covers_the_whole_document(instructor, course):
    module = add_module(instructor, course["id"])
    assert (module["first_page"], module["last_page"]) == (None, None)


def test_cnt01_a_module_stores_and_returns_its_range(instructor, course):
    module = ranged(instructor, course)
    assert (module["first_page"], module["last_page"], module["page_count"]) == (2, 3, PAGES)
    again = instructor.get(f"/v1/modules/{module['id']}").json()
    assert (again["first_page"], again["last_page"]) == (2, 3)


@pytest.mark.parametrize(
    "pages",
    [
        {"first_page": 2},
        {"last_page": 2},
        {"first_page": 3, "last_page": 2},
        {"first_page": 0, "last_page": 2},
        {"first_page": 1, "last_page": PAGES + 1},
    ],
)
def test_cnt01_a_bad_range_answers_422(instructor, course, pages):
    body = {"title": {"lv": "M", "en": "M"}, "document_id": str(courses_helpers.DOC), **pages}
    assert instructor.post(f"/v1/courses/{course['id']}/modules", json=body).status_code == 422


def test_cnt01_modules_may_overlap(instructor, course):
    first, second = ranged(instructor, course, 1, 2), ranged(instructor, course, 2, 3)
    assert (first["last_page"], second["first_page"]) == (2, 2)


def test_cnt01_a_patch_sets_and_clears_the_range(instructor, course):
    module = add_module(instructor, course["id"])
    url = f"/v1/modules/{module['id']}"
    set_ = instructor.patch(url, json={"first_page": 1, "last_page": 2})
    assert (set_.json()["first_page"], set_.json()["last_page"]) == (1, 2)
    renamed = instructor.patch(url, json={"title": {"lv": "Jauns", "en": "New"}}).json()
    assert (renamed["first_page"], renamed["last_page"]) == (1, 2)
    cleared = instructor.patch(url, json={"first_page": None, "last_page": None}).json()
    assert (cleared["first_page"], cleared["last_page"]) == (None, None)


@pytest.mark.parametrize(
    "pages", [{"first_page": 1}, {"first_page": 3, "last_page": 1}, {"last_page": 9}]
)
def test_cnt01_a_bad_patched_range_answers_422(instructor, course, pages):
    module = add_module(instructor, course["id"])
    assert instructor.patch(f"/v1/modules/{module['id']}", json=pages).status_code == 422


def test_cnt01_only_the_owner_changes_a_range(instructor, course, login_as):
    module = add_module(instructor, course["id"])
    other = login_as("instructor2")
    patched = other.patch(f"/v1/modules/{module['id']}", json={"first_page": 1, "last_page": 2})
    assert patched.status_code in (403, 404)


def test_lrn09_slides_count_only_the_modules_pages(instructor, course, login_as, owner):
    module = ranged(instructor, course)
    publish(instructor, owner, course["id"])
    learner = login_as("learner1")
    assert learner.put(f"/v1/modules/{module['id']}/viewed-slides/1").status_code == 422
    first = learner.put(f"/v1/modules/{module['id']}/viewed-slides/2").json()
    assert (first["slides_viewed"], first["slide_count"], first["slides_complete"]) == (1, 2, False)
    done = learner.put(f"/v1/modules/{module['id']}/viewed-slides/3").json()
    assert (done["slides_viewed"], done["slide_count"], done["slides_complete"]) == (2, 2, True)


def test_lrn09_a_module_completes_on_its_pages(instructor, course, login_as, owner, core_engine):
    module = ranged(instructor, course)
    publish(instructor, owner, course["id"])
    learner = login_as("learner1")
    for page in (2, 3):
        learner.put(f"/v1/modules/{module['id']}/viewed-slides/{page}")
    with core_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO core.learning_module_progress"
                " (learner_id, module_id, attempts, best_score_percent, last_score_percent, passed)"
                " VALUES (:l, :m, 1, 100, 100, true)"
            ),
            {"l": ID["learner1"], "m": module["id"]},
        )
    learner.put(f"/v1/modules/{module['id']}/viewed-slides/2")  # triggers the completion check
    body = learner.get(f"/v1/courses/{course['id']}/progress").json()
    assert body["modules"][0]["status"] == "completed"


def test_lrn09_views_outside_a_changed_range_no_longer_count(instructor, course, core_engine):
    module = add_module(instructor, course["id"])
    with core_engine.begin() as conn:
        for page in (1, 2):
            conn.execute(
                text(
                    "INSERT INTO core.learning_slide_views (learner_id, module_id, page)"
                    " VALUES (:l, :m, :p)"
                ),
                {"l": ID["learner1"], "m": module["id"], "p": page},
            )
    patched = instructor.patch(
        f"/v1/modules/{module['id']}", json={"first_page": 2, "last_page": 3}
    )
    assert patched.status_code == 200
    with core_engine.begin() as conn:
        row = conn.execute(
            text("SELECT * FROM core.learning_modules WHERE id = :m"), {"m": module["id"]}
        ).one()
        viewed = course_progress._slides_viewed(conn, ID["learner1"], [row])
    assert viewed == {row.id: 1}


def test_cnt01_a_question_source_must_lie_in_the_range(instructor, course):
    module = ranged(instructor, course)
    url = f"/v1/modules/{module['id']}/questions"
    outside = question_body(module, source={**question_body(module)["source"], "page": 1})
    assert instructor.post(url, json=outside).status_code == 422
    inside = question_body(module, source={**question_body(module)["source"], "page": 3})
    assert instructor.post(url, json=inside).status_code == 201


def steered(n, page):
    """A draft in the shape of the newest prompt: with a level and topics."""
    return {**base.choice(n, page), "level": 1, "topics": ["pirmā palīdzība"]}


class Drafting:
    """The deck and the gateway of one drafting call."""

    def __init__(self, db_app, answers):
        self.deck = base.FakeDeckSource()
        self.gateway = base.FakeGateway(base.answer(answers))
        db_app.dependency_overrides[get_deck_source] = lambda: self.deck
        db_app.dependency_overrides[get_gateway] = lambda: self.gateway


def sent_text(drafting):
    return " ".join(m["content"] for m in drafting.gateway.chats[0][0])


def draft(client, module, **body):
    response = client.post(f"/v1/modules/{module['id']}/question-drafts", json=body or None)
    return settle(client, response)


def test_aut02_drafting_reads_only_the_modules_pages(db_app, instructor, course):
    module = ranged(instructor, course)
    drafting = Drafting(db_app, [steered(1, 2)])
    response = draft(instructor, module, count=1)
    assert response.status_code == 201, response.text
    assert response.json()["pages_sent"] == [{"first": 2, "last": 3}]
    sent = sent_text(drafting)
    assert base.SENTENCES[2][0] in sent and base.SENTENCES[3][0] in sent
    assert base.SENTENCES[1][0] not in sent


def test_aut02_a_draft_citing_a_page_outside_the_range_is_refused(db_app, instructor, course):
    module = ranged(instructor, course)
    Drafting(db_app, [steered(1, 1), steered(2, 2)])
    body = draft(instructor, module, count=2, free_text_count=0).json()
    assert len(body["proposals"]) == 1
    assert body["rejected"] == [{"code": "page_out_of_range", "count": 1}]
    assert body["rejected_drafts"][0]["page"] == 1


def test_aut02_a_requested_range_must_lie_in_the_modules_pages(db_app, instructor, course):
    module = ranged(instructor, course)
    drafting = Drafting(db_app, [steered(1, 2)])
    outside = draft(instructor, module, pages={"first": 1, "last": 3})
    assert outside.status_code == 422
    assert drafting.gateway.chats == []
    inside = draft(instructor, module, count=1, pages={"first": 3, "last": 3})
    assert inside.status_code == 201
    assert inside.json()["pages_sent"] == [{"first": 3, "last": 3}]


def test_adr0015_a_report_on_a_page_outside_the_range_is_refused(
    instructor, course, owner, login_as
):
    module = ranged(instructor, course)
    publish(instructor, owner, course["id"])
    learner = login_as("learner1")
    reported = learner.post(
        "/v1/problem-reports",
        json={
            "target": {"type": "module_page", "module_id": module["id"], "page": 1},
            "note": "x",
        },
    )
    assert reported.status_code == 422
