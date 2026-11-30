"""PRN-08, LRN-14, SEC-25: submit stores the answers first and grades with no lock held (#178)."""

import threading

import pytest

from app.ai_grading import get_free_text_grader
from app.gateway_client import GatewayError, get_gateway
from tests.ai_grading_helpers import FakeGateway, case
from tests.courses_helpers import audit_entries
from tests.questions_helpers import approve, question_body, write_question

# The AI grading fixtures are test arguments here, which ruff reads as redefinitions.
# ruff: noqa: F811
from tests.test_ai_grading_api import (  # noqa: F401
    admin,
    ai_on,
    catalog,
    empty_courses,
    instructor,
    module,
    owner,
    pages,
    question,
    reply_on_page,
)
from tests.test_module_tests_api import start, submit

WAIT_S = 20
GOOD = case("correct")["answer"]


class WatchedGateway(FakeGateway):
    """Notes how many database connections are out while the model is asked. `inside` runs in
    the middle of the model call; a blocking one lets a test act while the call is in flight."""

    def __init__(self, engine):
        super().__init__(reply_on_page("correct"))
        self.engine = engine
        self.inside = lambda: None
        self.connections_out = []

    def chat(self, messages, classification, **options):
        self.connections_out.append(self.engine.pool.checkedout())
        self.inside()
        return super().chat(messages, classification, **options)


@pytest.fixture
def watched(db_app, core_engine):
    fake = WatchedGateway(core_engine)
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


class Blocked:
    """Runs one submit in a thread and holds it inside the model call until released."""

    def __init__(self, gateway, learner, attempt, answers):
        self.entered, self.release = threading.Event(), threading.Event()
        self.result = {}
        gateway.inside = self._block
        self.worker = threading.Thread(
            target=lambda: self.result.update(body=submit(learner, attempt, answers))
        )

    def _block(self):
        self.entered.set()
        assert self.release.wait(WAIT_S)

    def __enter__(self):
        self.worker.start()
        assert self.entered.wait(WAIT_S)
        return self

    def __exit__(self, *exc):
        self.release.set()
        self.worker.join(WAIT_S)

    def body(self):
        assert not self.worker.is_alive()
        return self.result["body"]


def test_sec25_submit_holds_no_database_connection_while_the_model_grades(
    login_as, module, question, watched, pages, ai_on
):
    learner = login_as("learner1")
    result = submit(learner, start(learner, module), {question["id"]: GOOD})
    assert result["answers"][0]["grade"]["evaluated_by"] == "ai"
    assert (result["status"], result["score_percent"], result["passed"]) == ("final", 100, True)
    assert watched.connections_out == [0]


def test_sec25_another_submit_and_an_approval_complete_while_the_model_grades(
    login_as, instructor, owner, module, question, watched, pages, ai_on
):
    written = write_question(instructor, module, question_body(module))
    first, second = login_as("learner1"), login_as("learner2")
    first_attempt, second_attempt = start(first, module), start(second, module)
    with Blocked(watched, first, first_attempt, {question["id"]: GOOD}) as blocked:
        # The second learner leaves the free-text question out, so no model is asked for it.
        other = submit(second, second_attempt, {})
        assert (other["status"], other["score_percent"]) == ("final", 0)
        assert approve(owner, written)["status"] == "approved"
    assert blocked.body()["status"] == "final"


def test_lrn14_the_answer_waits_as_pending_while_the_model_grades(
    login_as, module, question, watched, pages, ai_on, core_engine
):
    learner = login_as("learner1")
    attempt = start(learner, module)
    with Blocked(watched, learner, attempt, {question["id"]: GOOD}) as blocked:
        seen = learner.get(f"/v1/test-attempts/{attempt['id']}").json()
        assert seen["state"] == "submitted"
        result = seen["result"]
        assert (result["status"], result["score_percent"]) == ("awaiting_review", None)
        answer = result["answers"][0]
        assert answer["grade"] is None
        assert answer["review"] == {"state": "awaiting_human", "reason": "ai_off"}
        assert audit_entries(core_engine, "grade.ai", f"answer/{answer['answer_id']}") == []
    done = blocked.body()
    assert done["answers"][0]["review"] == {"state": "none", "reason": None}
    # The grade and its audit event are both there once the grade is.
    assert len(audit_entries(core_engine, "grade.ai", f"answer/{answer['answer_id']}")) == 1


def test_prn08_a_human_grade_stored_while_the_model_grades_stands(
    login_as, instructor, module, question, watched, pages, ai_on, core_engine
):
    learner = login_as("learner1")
    attempt = start(learner, module)
    with Blocked(watched, learner, attempt, {question["id"]: GOOD}) as blocked:
        seen = learner.get(f"/v1/test-attempts/{attempt['id']}").json()
        answer_id = seen["result"]["answers"][0]["answer_id"]
        response = instructor.post(
            f"/v1/answers/{answer_id}/grades", json={"verdict": "incorrect", "comment": None}
        )
        assert response.status_code == 201, response.text
    result = blocked.body()
    answer = result["answers"][0]
    assert (answer["grade"]["evaluated_by"], answer["grade"]["verdict"]) == ("human", "incorrect")
    assert [g["evaluated_by"] for g in answer["grade_history"]] == ["human"]
    assert (result["status"], result["score_percent"], result["passed"]) == ("final", 0, False)
    assert audit_entries(core_engine, "grade.ai", f"answer/{answer_id}") == []  # discarded


def test_lrn14_a_gateway_failure_leaves_the_answer_pending_and_the_attempt_awaiting_review(
    login_as, module, question, watched, pages, ai_on
):
    watched.fail = GatewayError
    learner = login_as("learner1")
    result = submit(learner, start(learner, module), {question["id"]: GOOD})
    assert (result["status"], result["score_percent"], result["passed"]) == (
        "awaiting_review",
        None,
        None,
    )
    assert result["answers"][0]["review"] == {"state": "awaiting_human", "reason": "ai_off"}


def test_lrn14_a_grader_that_raises_leaves_the_attempt_submitted_and_the_answer_pending(
    db_app, login_as, module, question, watched, pages, ai_on
):
    class Broken:
        def grade(self, *_):
            raise RuntimeError("the grader broke")

    learner = login_as("learner1")
    attempt = start(learner, module)
    db_app.dependency_overrides[get_free_text_grader] = Broken
    try:
        with pytest.raises(RuntimeError):
            submit(learner, attempt, {question["id"]: GOOD})
    finally:
        del db_app.dependency_overrides[get_free_text_grader]
    seen = learner.get(f"/v1/test-attempts/{attempt['id']}").json()
    assert seen["state"] == "submitted"
    assert seen["result"]["status"] == "awaiting_review"
    answer = seen["result"]["answers"][0]
    assert answer["answer"] == {"text": GOOD}
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_off"}
    # The attempt is over: a second submit is refused.
    submit(learner, attempt, {question["id"]: GOOD}, expect=409)


def test_scn06_the_ai_switch_turned_off_while_the_model_grades_discards_the_grade(
    login_as, admin, module, question, watched, pages, ai_on
):
    watched.inside = lambda: admin.put("/v1/admin/ai", json={"enabled": False})
    learner = login_as("learner1")
    result = submit(learner, start(learner, module), {question["id"]: GOOD})
    assert result["status"] == "awaiting_review"
    assert result["answers"][0]["grade"] is None
    assert result["answers"][0]["review"] == {"state": "awaiting_human", "reason": "ai_off"}
