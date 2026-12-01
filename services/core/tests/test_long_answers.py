"""LRN-14, PRN-08: a long written answer, and the correction per expected point (#232).

The length limit is configuration. The grade names each expected point as covered or missing and
carries the slide quote; a learner reads them with the result, after submit, and never before.
"""

import pytest

from app.config import get_settings
from tests.ai_grading_helpers import CASES, case
from tests.questions_helpers import approved_question

# The AI grading fixtures are test arguments here, which ruff reads as redefinitions.
# ruff: noqa: F811
from tests.test_ai_grading_api import (  # noqa: F401
    admin,
    answer_one,
    catalog,
    empty_courses,
    gateway,
    instructor,
    module,
    owner,
    pages,
    question,
    reply_on_page,
)
from tests.test_module_tests_api import start, submit


@pytest.fixture
def ai_on(admin):
    """The AI switch on, and back as found: other test files rely on the state they get."""
    before = admin.get("/v1/ai/status").json()["enabled"]
    assert admin.put("/v1/admin/ai", json={"enabled": True}).status_code == 200
    yield
    assert admin.put("/v1/admin/ai", json={"enabled": before}).status_code == 200


@pytest.fixture
def limit_of_ten(db_app):
    """The answer limit set to ten characters, as an operator would by configuration."""
    before = db_app.dependency_overrides[get_settings]
    settings = before().model_copy(update={"answer_max_chars": 10})
    db_app.dependency_overrides[get_settings] = lambda: settings
    yield 10
    db_app.dependency_overrides[get_settings] = before


# --- the length limit ----------------------------------------------------------------------


def test_lrn14_a_written_answer_may_hold_six_thousand_characters(
    login_as, module, question, gateway, pages, ai_on
):
    learner = login_as("learner1")
    attempt = start(learner, module)
    result = submit(learner, attempt, {question["id"]: "a" * 6000})
    assert len(result["answers"][0]["answer"]["text"]) == 6000


def test_lrn14_a_written_answer_above_the_limit_is_refused_and_nothing_is_stored(
    login_as, module, question
):
    learner = login_as("learner1")
    attempt = start(learner, module)
    submit(learner, attempt, {question["id"]: "a" * 6001}, expect=422)
    assert learner.get(f"/v1/test-attempts/{attempt['id']}").json()["state"] == "open"


def test_lrn14_the_length_limit_is_configuration_in_the_route_and_in_the_attempt(
    login_as, module, question, limit_of_ten
):
    learner = login_as("learner1")
    attempt = start(learner, module)
    assert attempt["questions"][0]["answer_max_chars"] == 10
    submit(learner, attempt, {question["id"]: "a" * 11}, expect=422)
    submit(learner, attempt, {question["id"]: "a" * 10})


def test_lrn14_the_attempt_tells_the_limit_for_a_written_answer_only(
    login_as, instructor, owner, module, question
):
    choice = approved_question(instructor, owner, module)
    attempt = start(login_as("learner1"), module)
    limits = {q["id"]: q["answer_max_chars"] for q in attempt["questions"]}
    assert limits == {question["id"]: 6000, choice["id"]: None}


# --- the points and the quote ---------------------------------------------------------------


def test_lrn14_the_ai_grade_names_each_expected_point_as_covered_or_missing(
    login_as, module, question, gateway, pages, ai_on
):
    gateway.text = reply_on_page("partial")
    answer, _ = answer_one(login_as("learner1"), module, question, case("partial")["answer"])
    grade = answer["grade"]
    assert grade["points"] == [
        {"text": CASES["expected_points"][0], "covered": True, "weight": 1},
        {"text": CASES["expected_points"][1], "covered": False, "weight": 1},
    ]
    assert grade["quote"] in CASES["page_text"]
    assert answer["grade_history"][-1]["points"] == grade["points"]


def test_lrn14_a_point_reads_in_the_requested_language_and_falls_back_to_latvian(
    login_as, instructor, owner, module, gateway, pages, ai_on
):
    from tests.questions_helpers import free_text_body

    body = free_text_body(module, grader="ai")
    body["expected_points"] = [{"lv": "Aplej ar ūdeni", "en": "Douse with water"}, {"lv": "Pelni"}]
    asked = approved_question(instructor, owner, module, body)
    gateway.text = reply_on_page("partial")
    learner = login_as("learner1")
    attempt = start(learner, module)
    submit(learner, attempt, {asked["id"]: "Jāaplej."})
    shown = learner.get(f"/v1/test-attempts/{attempt['id']}", params={"lang": "en"}).json()
    points = shown["result"]["answers"][0]["grade"]["points"]
    assert [p["text"] for p in points] == ["Douse with water", "Pelni"]


def test_prn08_an_open_attempt_holds_no_expected_point_and_no_quote(
    login_as, module, question, gateway, pages, ai_on
):
    """Before submit the learner gets the question and the limit, and nothing of the answer."""
    learner = login_as("learner1")
    attempt = start(learner, module)
    assert "result" not in attempt
    assert set(attempt["questions"][0]) == {
        "id",
        "version",
        "type",
        "text",
        "options",
        "answer_max_chars",
    }
    raw = learner.get(f"/v1/test-attempts/{attempt['id']}").text
    for secret in [*CASES["expected_points"], "expected_points", "quote"]:
        assert secret not in raw
