"""PRN-08, LRN-14, SEC-23, SEC-25: AI grading of a submitted free-text answer."""

import json
import logging

import pytest
from sqlalchemy import text

from app.gateway_client import GatewayError, get_gateway
from app.page_text_client import get_page_texts
from tests import courses_helpers
from tests.ai_grading_helpers import CASES, HOSTED, FakeGateway, FakePages, case
from tests.courses_helpers import ID
from tests.questions_helpers import (
    add_module,
    approved_question,
    free_text_body,
    make_course,
    publish,
)
from tests.test_module_tests_api import start, submit

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

SOURCE_PAGE = 2  # the page the helper questions cite


def reply_on_page(name: str, page: int = SOURCE_PAGE) -> str:
    return json.dumps({**case(name)["model_reply"], "page": page}, ensure_ascii=False)


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def admin(login_as):
    return login_as("admin1")


@pytest.fixture
def module(instructor, owner):
    course = make_course(instructor)
    made = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    for seeded in instructor.get(f"/v1/modules/{made['id']}/questions").json():
        assert owner.post(f"/v1/questions/{seeded['id']}/withdraw").status_code == 200
    return made


@pytest.fixture
def question(instructor, owner, module):
    body = free_text_body(
        module,
        grader="ai",
        text={"lv": CASES["question"], "en": "What to do with a campfire before leaving?"},
    )
    body["expected_points"] = [{"lv": p} for p in CASES["expected_points"]]
    return approved_question(instructor, owner, module, body)


@pytest.fixture
def gateway(db_app):
    fake = FakeGateway(reply_on_page("correct"))
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


@pytest.fixture
def pages(db_app):
    fake = FakePages()
    db_app.dependency_overrides[get_page_texts] = lambda: fake
    return fake


@pytest.fixture
def ai_on(admin):
    assert admin.put("/v1/admin/ai", json={"enabled": True}).status_code == 200
    yield
    assert admin.put("/v1/admin/ai", json={"enabled": False}).status_code == 200


@pytest.fixture
def real_learner(core_engine):
    """learner1 as a real learner: the seed marks every user a demo account."""
    with core_engine.begin() as conn:
        conn.execute(
            text("UPDATE core.users SET demo = false WHERE id = :id"), {"id": ID["learner1"]}
        )
    yield
    with core_engine.begin() as conn:
        conn.execute(
            text("UPDATE core.users SET demo = true WHERE id = :id"), {"id": ID["learner1"]}
        )


def answer_one(learner, module, question, words):
    attempt = start(learner, module)
    result = submit(learner, attempt, {question["id"]: words})
    return result["answers"][0], result


def test_lrn14_a_correct_answer_gets_an_ai_grade_with_reason_quote_page_and_label(
    login_as, module, question, gateway, pages, ai_on
):
    learner = login_as("learner1")
    answer, result = answer_one(learner, module, question, case("correct")["answer"])

    grade = answer["grade"]
    assert (grade["evaluated_by"], grade["verdict"], grade["score"]) == ("ai", "correct", 1)
    assert grade["label"] == "ai_evaluated" and grade["reason"]
    assert grade["quote"] in CASES["page_text"]
    assert grade["source_page"] == SOURCE_PAGE
    assert grade["generation"]["model"] == "local-model"
    assert grade["generation"]["locality"] == "local"
    assert answer["correct"] is True
    assert answer["review"] == {"state": "none", "reason": None}
    assert (result["status"], result["score_percent"], result["pending_answers"]) == (
        "final",
        100,
        0,
    )


def test_lrn14_a_wrong_answer_is_incorrect_with_the_slide_it_relies_on(
    login_as, module, question, gateway, pages, ai_on
):
    gateway.text = reply_on_page("wrong")
    answer, result = answer_one(login_as("learner1"), module, question, case("wrong")["answer"])
    assert answer["grade"]["verdict"] == "incorrect"
    assert answer["grade"]["source_page"] == SOURCE_PAGE
    assert (answer["correct"], result["score_percent"], result["passed"]) == (False, 0, False)


def test_lrn14_a_partial_answer_is_incorrect(login_as, module, question, gateway, pages, ai_on):
    gateway.text = reply_on_page("partial")
    answer, _ = answer_one(login_as("learner1"), module, question, case("partial")["answer"])
    assert (answer["grade"]["verdict"], answer["correct"]) == ("incorrect", False)


def test_lrn14_an_empty_answer_is_wrong_at_once_and_the_model_is_not_asked(
    login_as, module, question, gateway, pages, ai_on
):
    answer, _ = answer_one(login_as("learner1"), module, question, "  ")
    assert answer["grade"]["evaluated_by"] == "rule" and answer["correct"] is False
    assert gateway.calls == [] and pages.calls == []


def test_prn08_a_quote_that_is_not_on_the_page_leaves_the_answer_to_a_human(
    login_as, module, question, gateway, pages, ai_on
):
    pages.text = "Cita lapa, kurā par ugunskuru nekas nav teikts, bet teksta pietiek."
    answer, result = answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    assert (answer["grade"], answer["correct"]) == (None, None)
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_unverified"}
    assert (result["status"], result["score_percent"]) == ("awaiting_review", None)


def test_prn08_a_reply_that_names_another_page_leaves_the_answer_to_a_human(
    login_as, module, question, gateway, pages, ai_on
):
    gateway.text = reply_on_page("correct", page=3)
    answer, _ = answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_unverified"}


@pytest.mark.parametrize("broken", ["gateway", "knowledge"])
def test_lrn14_when_the_gateway_or_knowledge_fails_the_answer_waits_for_a_human(
    login_as, module, question, gateway, pages, ai_on, broken
):
    if broken == "gateway":
        gateway.fail = GatewayError
    else:
        pages.unavailable = True
    answer, _ = answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    assert answer["grade"] is None
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_off"}


def test_scn06_with_the_ai_switched_off_no_model_is_asked(
    login_as, module, question, gateway, pages
):
    answer, _ = answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_off"}
    assert gateway.calls == [] and pages.calls == []


def test_lrn14_a_human_graded_question_never_reaches_the_model(
    instructor, owner, login_as, module, gateway, pages, ai_on
):
    human = approved_question(instructor, owner, module, free_text_body(module))
    answer, _ = answer_one(login_as("learner1"), module, human, "Drošība.")
    assert answer["review"] == {"state": "awaiting_human", "reason": "grader_human"}
    assert gateway.calls == []


def test_sec23_a_real_learners_answer_goes_to_the_gateway_as_restricted(
    login_as, module, question, gateway, pages, ai_on, real_learner
):
    answer, _ = answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    assert answer["grade"]["generation"]["locality"] == "local"
    assert [classification for _, classification in gateway.calls] == ["restricted"]
    assert pages.calls[0][0]  # the learner's own token, so knowledge applies their clearance


def test_sec23_a_real_learners_answer_never_goes_to_a_hosted_model(
    login_as, module, question, gateway, pages, ai_on, real_learner
):
    gateway._info = HOSTED
    answer, _ = answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    assert gateway.calls == []
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_off"}


def test_adr0014_a_demo_answer_may_be_graded_on_the_labeled_showcase(
    login_as, module, question, gateway, pages, ai_on
):
    gateway._info = HOSTED
    answer, _ = answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    assert [classification for _, classification in gateway.calls] == ["public"]
    assert answer["grade"]["generation"]["locality"] == "hosted_showcase"


def test_sec25_each_ai_grade_writes_an_audit_event_with_the_model_and_no_answer_text(
    login_as, admin, module, question, gateway, pages, ai_on
):
    words = case("correct")["answer"]
    answer, _ = answer_one(login_as("learner1"), module, question, words)
    entries = admin.get("/v1/audit", params={"limit": 500}).json()["entries"]
    (event,) = [e for e in entries if e["target"] == f"answer/{answer['answer_id']}"]
    assert event["action"] == "grade.ai"
    assert event["detail"]["model"] == "local-model"
    assert event["detail"]["model_version"] == "cfg-1"
    assert event["detail"]["prompt_version"] == "grade-free-text-1"
    assert event["detail"]["verdict"] == "correct"
    assert words not in json.dumps(event, ensure_ascii=False)


def test_sec23_core_logs_nothing_of_the_answer_the_page_or_the_reply(
    login_as, module, question, gateway, pages, ai_on, caplog
):
    words = "Atbilde-ar-unikālu-tekstu-9z8y7x"
    with caplog.at_level(logging.DEBUG):
        answer_one(login_as("learner1"), module, question, words)
    assert words not in caplog.text
    assert CASES["page_text"][:30] not in caplog.text
