"""LRN-15, SEC-19, PRN-07, PRN-09: problem reports on a question or slide; the owner's queue."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.routes_reports import get_question_locator
from tests import courses_helpers
from tests.conftest import make_token
from tests.courses_helpers import ID, PAGES, add_module, audit_entries, make_course, publish

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

NOTE = "Slide text and the picture disagree."
UNKNOWN = "11111111-1111-4111-8111-111111111111"


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def ai(db_app):
    token = make_token("service:ai", "ai_service")
    return TestClient(db_app, headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def module(instructor, owner):
    course = make_course(instructor)
    mod = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    return mod


def slide(module_id, page=1, note=NOTE):
    return {"target": {"type": "module_page", "module_id": module_id, "page": page}, "note": note}


# --- filing (LRN-15) -------------------------------------------------------------------------


def test_lrn15_a_learner_reports_a_slide_and_the_report_names_the_role_only(
    login_as, module, core_engine
):
    response = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"], 2))
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "open" and report["reporter_role"] == "learner"
    assert report["target"] == {"type": "module_page", "module_id": module["id"], "page": 2}
    assert report["module_id"] == module["id"] and report["course_id"] == module["course_id"]
    assert report["note"] == NOTE and report["closed_at"] is None
    assert ID["learner1"] not in response.text  # SEC-19: no reporter in the report


def test_lrn15_an_instructor_reports_a_slide(instructor, module):
    response = instructor.post("/v1/problem-reports", json=slide(module["id"]))
    assert response.status_code == 201 and response.json()["reporter_role"] == "instructor"


def test_lrn15_filing_writes_an_audit_event_without_the_note(login_as, module, core_engine):
    report = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"], 3)).json()
    [entry] = audit_entries(core_engine, "report.file", f"problem_report/{report['id']}")
    assert entry["actor"] == ID["learner1"]
    assert entry["detail"] == {
        "course": module["course_id"],
        "module": module["id"],
        "role": "learner",
        "target_type": "module_page",
        "page": 3,
    }
    assert NOTE not in str(entry)


def test_lrn15_the_reported_item_stays_live(login_as, module):
    learner = login_as("learner1")
    learner.post("/v1/problem-reports", json=slide(module["id"]))
    assert learner.get(f"/v1/modules/{module['id']}").status_code == 200
    assert learner.get(f"/v1/courses/{module['course_id']}").json()["status"] == "published"


def test_lrn15_a_question_report_keeps_the_version_the_reporter_saw(login_as, db_app, module):
    question_id = uuid4()
    db_app.dependency_overrides[get_question_locator] = lambda: (
        lambda conn, qid: (
            (
                UUID(module["id"]),
                4,
            )
            if qid == question_id
            else None
        )
    )
    try:
        body = {"target": {"type": "question", "question_id": str(question_id)}, "note": NOTE}
        response = login_as("learner1").post("/v1/problem-reports", json=body)
        assert response.status_code == 201, response.text
        report = response.json()
        assert report["target"] == {"type": "question", "question_id": str(question_id)}
        assert report["question_version"] == 4 and report["module_id"] == module["id"]
        unknown = {"target": {"type": "question", "question_id": UNKNOWN}, "note": NOTE}
        assert login_as("learner1").post("/v1/problem-reports", json=unknown).status_code == 404
    finally:
        db_app.dependency_overrides.pop(get_question_locator, None)


def test_lrn15_a_report_finds_a_real_approved_question(login_as, module, core_engine):
    question_id = uuid4()
    with core_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO core.learning_questions (id, module_id, version, status, type, text,"
                " explanation, source_document_id, source_version_id, source_page, created_by,"
                " approved_by, approved_at)"
                " VALUES (:id, :m, 2, 'approved', 'single', '{}', '{}', :d, :v, 1, :u, :u, now())"
            ),
            {
                "id": question_id,
                "m": module["id"],
                "d": uuid4(),
                "v": uuid4(),
                "u": ID["instructor1"],
            },
        )
    body = {"target": {"type": "question", "question_id": str(question_id)}, "note": NOTE}
    response = login_as("learner1").post("/v1/problem-reports", json=body)
    assert response.status_code == 201, response.text
    assert response.json()["question_version"] == 2 and response.json()["module_id"] == module["id"]


@pytest.mark.parametrize(
    "target",
    [
        {"type": "module_page", "module_id": "m", "page": 0},
        {"type": "module_page", "module_id": "m"},
        {"type": "module_page", "page": 1},
        {"type": "question"},
        {"type": "slide", "module_id": "m", "page": 1},
    ],
)
def test_lrn15_a_malformed_target_is_refused(login_as, module, target):
    target = {k: (module["id"] if v == "m" else v) for k, v in target.items()}
    response = login_as("learner1").post(
        "/v1/problem-reports", json={"target": target, "note": NOTE}
    )
    assert response.status_code == 422


@pytest.mark.parametrize("note", ["", "x" * 1001])
def test_lrn15_the_note_is_short_and_required(login_as, module, note):
    response = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"], note=note))
    assert response.status_code == 422


def test_lrn15_a_page_beyond_the_module_is_refused(login_as, module):
    assert PAGES == 3
    response = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"], PAGES + 1))
    assert response.status_code == 422


def test_sec19_a_learner_reports_only_what_they_can_see(login_as, instructor, owner, module):
    other = login_as("learner3")  # Bravo only
    assert other.post("/v1/problem-reports", json=slide(module["id"])).status_code == 404
    assert other.post("/v1/problem-reports", json=slide(UNKNOWN)).status_code == 404
    draft = add_module(instructor, make_course(instructor)["id"])
    assert (
        login_as("learner1").post("/v1/problem-reports", json=slide(draft["id"])).status_code == 404
    )


@pytest.mark.parametrize("who", ["owner1", "admin1"])
def test_prn09_owners_and_administrators_do_not_file_reports(login_as, module, who):
    assert login_as(who).post("/v1/problem-reports", json=slide(module["id"])).status_code == 403


def test_prn07_the_ai_service_cannot_file_read_or_close_reports(ai, module):
    assert ai.post("/v1/problem-reports", json=slide(module["id"])).status_code == 403
    assert ai.get("/v1/problem-reports").status_code == 403
    assert (
        ai.post(f"/v1/problem-reports/{UNKNOWN}/close", json={"owner_note": "x"}).status_code == 403
    )


# --- the owner's queue (LRN-15, SEC-19) ------------------------------------------------------


def test_lrn15_the_owner_reads_open_reports_oldest_first(login_as, owner, instructor, module):
    first = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"], 1)).json()
    second = instructor.post("/v1/problem-reports", json=slide(module["id"], 2)).json()
    queue = owner.get("/v1/problem-reports")
    assert queue.status_code == 200
    assert [r["id"] for r in queue.json()] == [first["id"], second["id"]]
    assert ID["learner1"] not in queue.text and ID["instructor1"] not in queue.text


def test_lrn15_the_queue_filters_by_module_and_course(login_as, owner, instructor, module):
    course = make_course(instructor)
    other = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    learner = login_as("learner1")
    mine = learner.post("/v1/problem-reports", json=slide(module["id"])).json()
    theirs = learner.post("/v1/problem-reports", json=slide(other["id"])).json()
    by_module = owner.get("/v1/problem-reports", params={"module_id": other["id"]}).json()
    assert [r["id"] for r in by_module] == [theirs["id"]]
    by_course = owner.get("/v1/problem-reports", params={"course_id": module["course_id"]}).json()
    assert [r["id"] for r in by_course] == [mine["id"]]
    assert owner.get("/v1/problem-reports", params={"status": "pending"}).status_code == 422


@pytest.mark.parametrize("who", ["learner1", "instructor1", "admin1"])
def test_sec19_only_the_content_owner_reads_the_queue(login_as, module, who):
    assert login_as(who).get("/v1/problem-reports").status_code == 403


# --- closing (LRN-15) ------------------------------------------------------------------------


def test_lrn15_the_owner_closes_a_report_with_a_note_and_it_is_audited(
    login_as, owner, module, core_engine
):
    report = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"])).json()
    url = f"/v1/problem-reports/{report['id']}/close"
    response = owner.post(url, json={"owner_note": "Fixed in the next version."})
    assert response.status_code == 200, response.text
    closed = response.json()
    assert closed["status"] == "closed" and closed["owner_note"] == "Fixed in the next version."
    assert closed["closed_by"] == ID["owner1"] and closed["closed_at"] is not None
    [entry] = audit_entries(core_engine, "report.close", f"problem_report/{report['id']}")
    assert entry["actor"] == ID["owner1"]
    assert entry["detail"] == {"course": module["course_id"], "module": module["id"]}
    assert owner.get("/v1/problem-reports").json() == []
    assert [r["id"] for r in owner.get("/v1/problem-reports?status=closed").json()] == [
        report["id"]
    ]


def test_lrn15_closing_does_not_unpublish_and_a_closed_report_stays_closed(login_as, owner, module):
    report = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"])).json()
    url = f"/v1/problem-reports/{report['id']}/close"
    assert owner.post(url, json={"owner_note": "ok"}).status_code == 200
    again = owner.post(url, json={"owner_note": "ok"})
    assert again.status_code == 409 and again.json()["code"] == "already_closed"
    assert login_as("learner1").get(f"/v1/modules/{module['id']}").status_code == 200


def test_lrn15_closing_needs_a_note_and_a_real_report(owner):
    assert (
        owner.post(f"/v1/problem-reports/{UNKNOWN}/close", json={"owner_note": "x"}).status_code
        == 404
    )
    assert (
        owner.post(f"/v1/problem-reports/{UNKNOWN}/close", json={"owner_note": ""}).status_code
        == 422
    )
    assert (
        owner.post("/v1/problem-reports/nonsense/close", json={"owner_note": "x"}).status_code
        == 422
    )


@pytest.mark.parametrize("who", ["learner1", "instructor1", "admin1"])
def test_sec19_only_the_content_owner_closes_reports(login_as, module, who):
    report = login_as("learner1").post("/v1/problem-reports", json=slide(module["id"])).json()
    response = login_as(who).post(
        f"/v1/problem-reports/{report['id']}/close", json={"owner_note": "x"}
    )
    assert response.status_code == 403
