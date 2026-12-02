"""AUT-02, SEC-25: drafting runs as a job with a status (#242)."""

import threading
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import drafting_jobs
from app.deck_client import Deck, DeckForbidden
from app.gateway_client import GatewayError, get_gateway
from tests import courses_helpers
from tests import test_question_drafting as base
from tests.courses_helpers import add_module, audit_entries

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
deck_source = base.deck_source
gateway = base.gateway
instructor = base.instructor
owner = base.owner
module = base.module

WAIT_S = 20


@pytest.fixture(autouse=True)
def ai_on(login_as, catalog):
    """Other test files leave the AI switch off in the shared database."""
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200


def post(client, module, **body):
    return client.post(f"/v1/modules/{module['id']}/question-drafts", json=body or None)


def test_aut02_asking_for_drafts_returns_a_job_and_the_result_arrives_on_the_status_route(
    instructor, module, deck_source, gateway
):
    response = post(instructor, module)
    assert response.status_code == 202, response.text
    job = response.json()
    assert (job["status"], job["kind"], job["module_id"]) == ("queued", "questions", module["id"])
    assert (job["result"], job["error"], job["progress"]) == (None, None, None)
    done = instructor.get(f"/v1/drafting-jobs/{job['id']}").json()
    assert done["status"] == "done"
    assert len(done["result"]["proposals"]) == 8
    assert done["progress"] == {"ranges_total": 1, "ranges_done": 1}
    assert done["started_at"] and done["finished_at"]
    assert done["error"] is None


def test_aut02_the_job_keeps_the_request_it_was_made_with(instructor, module, deck_source, gateway):
    job = post(instructor, module, count=2, free_text_count=1).json()
    assert job["request"]["count"] == 2
    assert post(instructor, module).json()["request"] is None


def test_aut02_a_page_finds_the_latest_job_of_the_module_again(
    instructor, module, deck_source, gateway
):
    assert instructor.get(f"/v1/modules/{module['id']}/drafting-job").status_code == 404
    first = post(instructor, module, count=1).json()
    second = post(instructor, module, count=2).json()
    latest = instructor.get(f"/v1/modules/{module['id']}/drafting-job")
    assert latest.status_code == 200
    assert latest.json()["id"] == second["id"] != first["id"]
    assert latest.json()["status"] == "done"


def test_aut02_a_failed_job_carries_an_error_code_and_stores_nothing(
    instructor, module, deck_source, gateway, core_engine
):
    gateway.error = GatewayError("down")
    job = instructor.get(f"/v1/drafting-jobs/{post(instructor, module).json()['id']}").json()
    assert job["status"] == "failed"
    assert job["error"] == {"code": "ai_unavailable"}
    assert job["result"] is None and job["finished_at"]
    assert base.questions_of(instructor, module) == []
    assert audit_entries(core_engine, "question.draft", f"module/{module['id']}") == []


@pytest.mark.parametrize(
    "deck, code",
    [
        (DeckForbidden(), "deck_not_readable"),
        (Deck("public", []), "deck_empty"),
    ],
)
def test_aut02_doc06_a_job_names_the_deck_as_the_cause_of_its_failure(
    instructor, module, deck_source, gateway, core_engine, deck, code
):
    """#341: a deck knowledge refuses, or one without text, is no `ai_unavailable`."""
    if isinstance(deck, Exception):
        deck_source.error = deck
    else:
        deck_source.deck = deck
    job = instructor.get(f"/v1/drafting-jobs/{post(instructor, module).json()['id']}").json()
    assert (job["status"], job["error"]) == ("failed", {"code": code})
    assert gateway.chats == []
    assert base.questions_of(instructor, module) == []
    assert audit_entries(core_engine, "question.draft", f"module/{module['id']}") == []


def test_aut02_a_job_writes_its_audit_event_when_it_ends(
    instructor, module, deck_source, gateway, core_engine
):
    post(instructor, module)
    assert len(audit_entries(core_engine, "question.draft", f"module/{module['id']}")) == 1


def test_aut02_checks_that_need_no_model_answer_at_once_and_file_no_job(
    login_as, instructor, module, deck_source, gateway
):
    admin = login_as("admin1")
    assert admin.put("/v1/admin/ai", json={"enabled": False}).status_code == 200
    try:
        response = post(instructor, module)
        assert (response.status_code, response.json()["code"]) == (503, "ai_disabled")
    finally:
        admin.put("/v1/admin/ai", json={"enabled": True})
    assert post(instructor, module, count=0).status_code == 422
    assert post(instructor, module, pages={"first": 1, "last": 9}).status_code == 422
    assert instructor.get(f"/v1/modules/{module['id']}/drafting-job").status_code == 404
    assert gateway.chats == []


class Blocking(base.FakeGateway):
    """Holds the model call until the test lets it go."""

    def __init__(self):
        super().__init__(base.answer(base.eight()))
        self.entered, self.release = threading.Event(), threading.Event()

    def chat(self, messages, classification, **options):
        self.entered.set()
        assert self.release.wait(WAIT_S)
        return super().chat(messages, classification, **options)


def test_aut02_a_second_request_while_a_job_runs_answers_409_then_succeeds_after(
    db_app, instructor, module, deck_source
):
    blocking = Blocking()
    db_app.dependency_overrides[get_gateway] = lambda: blocking
    first = {}
    worker = threading.Thread(target=lambda: first.update(r=post(instructor, module)))
    worker.start()
    try:
        assert blocking.entered.wait(WAIT_S)
        running = instructor.get(f"/v1/modules/{module['id']}/drafting-job").json()
        assert running["status"] == "running" and running["started_at"]
        assert running["progress"] == {"ranges_total": 1, "ranges_done": 0}
        again = post(instructor, module)
        assert (again.status_code, again.json()["code"]) == (409, "drafting_in_progress")
    finally:
        blocking.release.set()
        worker.join(WAIT_S)
    assert first["r"].status_code == 202
    done = instructor.get(f"/v1/drafting-jobs/{first['r'].json()['id']}").json()
    assert done["status"] == "done"
    assert post(instructor, module).status_code == 202


def test_aut02_a_job_of_another_module_does_not_block(db_app, instructor, module, deck_source):
    other = add_module(instructor, module["course_id"])
    blocking = Blocking()
    db_app.dependency_overrides[get_gateway] = lambda: blocking
    worker = threading.Thread(target=lambda: post(instructor, module))
    worker.start()
    try:
        assert blocking.entered.wait(WAIT_S)
        blocking.release.set()  # the second job must not wait on the first
        assert post(instructor, other).status_code == 202
    finally:
        blocking.release.set()
        worker.join(WAIT_S)


def file_job(engine, module, status):
    job_id = uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO core.drafting_jobs (id, module_id, status, requested_by)"
                " VALUES (:id, :module, :status, 'x')"
            ),
            {"id": job_id, "module": module["id"], "status": status},
        )
    return job_id


@pytest.mark.parametrize("status", ["queued", "running"])
def test_sec25_a_job_active_when_core_restarts_is_marked_failed_never_left_running(
    instructor, module, deck_source, gateway, core_engine, status
):
    job_id = file_job(core_engine, module, status)
    assert post(instructor, module).status_code == 409  # the stale job still blocks
    assert drafting_jobs.mark_interrupted(core_engine) >= 1
    job = instructor.get(f"/v1/drafting-jobs/{job_id}").json()
    assert (job["status"], job["error"]) == ("failed", {"code": "interrupted"})
    assert job["finished_at"]
    assert post(instructor, module).status_code == 202  # the module is free again


def test_sec25_a_restart_leaves_a_finished_job_alone(
    instructor, module, deck_source, gateway, core_engine
):
    done = post(instructor, module).json()
    drafting_jobs.mark_interrupted(core_engine)
    job = instructor.get(f"/v1/drafting-jobs/{done['id']}").json()
    assert (job["status"], job["error"]) == ("done", None)


@pytest.mark.parametrize("who", ["learner1", "admin1"])
def test_prn07_who_may_not_read_a_drafting_job(
    login_as, instructor, module, deck_source, gateway, who
):
    job = post(instructor, module).json()
    client = login_as(who)
    assert client.get(f"/v1/drafting-jobs/{job['id']}").status_code == 403
    assert client.get(f"/v1/modules/{module['id']}/drafting-job").status_code == 403


def test_prn07_the_ai_service_cannot_read_or_start_a_job(
    client_as, instructor, module, deck_source, gateway
):
    job = post(instructor, module).json()
    ai = client_as("service:drafter", "ai_service")
    assert ai.get(f"/v1/drafting-jobs/{job['id']}").status_code == 403
    assert post(ai, module).status_code == 403


def test_aut02_an_unknown_job_answers_404(instructor, deck_source, gateway):
    assert instructor.get(f"/v1/drafting-jobs/{uuid4()}").status_code == 404
    assert instructor.get("/v1/drafting-jobs/nope").status_code == 404
