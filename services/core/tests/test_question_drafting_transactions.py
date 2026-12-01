"""AUT-02, SEC-25: core holds no database transaction while the model drafts questions (#176)."""

import threading

import pytest

from app.gateway_client import get_gateway
from tests import courses_helpers
from tests import test_question_drafting as base
from tests.courses_helpers import audit_entries
from tests.questions_helpers import approve, question_body, write_question

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
deck_source = base.deck_source
instructor = base.instructor
owner = base.owner
module = base.module

WAIT_S = 20


class WatchedGateway(base.FakeGateway):
    """Notes how many database connections are out while the model is asked. `inside` runs in
    the middle of the model call; a blocking one lets a test act while the call is in flight."""

    def __init__(self, engine, inside=lambda: None):
        super().__init__(base.answer(base.eight()))
        self.engine = engine
        self.inside = inside
        self.connections_out = []

    def info(self):
        self.connections_out.append(self.engine.pool.checkedout())
        return super().info()

    def chat(self, messages, classification, **options):
        self.connections_out.append(self.engine.pool.checkedout())
        self.inside()
        return super().chat(messages, classification, **options)


@pytest.fixture
def watched(db_app, core_engine):
    fake = WatchedGateway(core_engine)
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


def test_aut02_drafting_holds_no_database_connection_while_the_model_works(
    instructor, module, deck_source, watched
):
    response = base.draft(instructor, module)
    assert response.status_code == 201, response.text
    assert len(response.json()["proposals"]) == 8
    assert watched.connections_out == [0, 0]


def test_sec25_an_approval_goes_through_while_the_model_drafts(
    instructor, owner, module, deck_source, watched, core_engine
):
    written = write_question(instructor, module, question_body(module))
    entered, release = threading.Event(), threading.Event()

    def block():
        entered.set()
        assert release.wait(WAIT_S)

    watched.inside = block
    result = {}
    worker = threading.Thread(target=lambda: result.update(r=base.draft(instructor, module)))
    worker.start()
    try:
        assert entered.wait(WAIT_S)
        assert approve(owner, written)["status"] == "approved"
        # Nothing of the draft call is stored or audited before the model answers.
        assert [q["id"] for q in base.questions_of(instructor, module)] == [written["id"]]
        assert audit_entries(core_engine, "question.draft", f"module/{module['id']}") == []
    finally:
        release.set()
        worker.join(WAIT_S)
    response = result["r"]
    assert response.status_code == 201, response.text
    assert len(response.json()["proposals"]) == 8
    assert len(audit_entries(core_engine, "question.draft", f"module/{module['id']}")) == 1


def test_aut02_the_ai_switch_turned_off_while_the_model_works_stores_nothing(
    login_as, instructor, module, deck_source, watched, core_engine
):
    admin = login_as("admin1")
    watched.inside = lambda: admin.put("/v1/admin/ai", json={"enabled": False})
    try:
        response = base.draft(instructor, module)
        assert (response.status_code, response.json()["code"]) == (503, "ai_disabled")
        assert base.questions_of(instructor, module) == []
        assert audit_entries(core_engine, "question.draft", f"module/{module['id']}") == []
    finally:
        admin.put("/v1/admin/ai", json={"enabled": True})


def test_aut02_a_module_deleted_while_the_model_works_leaves_no_job_and_no_drafts(
    instructor, module, deck_source, watched, core_engine
):
    watched.inside = lambda: instructor.delete(f"/v1/modules/{module['id']}")
    response = instructor.post(f"/v1/modules/{module['id']}/question-drafts")
    assert response.status_code == 202, response.text
    # The job went with its module (cascade); nothing was filed or audited.
    assert instructor.get(f"/v1/drafting-jobs/{response.json()['id']}").status_code == 404
    assert audit_entries(core_engine, "question.draft", f"module/{module['id']}") == []
