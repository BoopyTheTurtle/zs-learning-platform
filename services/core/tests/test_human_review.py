"""PRN-08, LRN-14, LRN-13, SEC-19, PRN-09, SEC-25: a learner asks a human to review an AI grade,
and an instructor of the learner's group grades the answer. The AI never writes a human grade."""

import json

import pytest

from tests.ai_grading_helpers import case
from tests.courses_helpers import ID
from tests.questions_helpers import approved_question, free_text_body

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
from tests.test_module_tests_api import module_progress, start, submit, view_all


def _set_ai(admin, enabled: bool):
    """Set the AI switch and put it back as found: other test files rely on the state they get."""
    before = admin.get("/v1/ai/status").json()["enabled"]
    assert admin.put("/v1/admin/ai", json={"enabled": enabled}).status_code == 200
    yield
    assert admin.put("/v1/admin/ai", json={"enabled": before}).status_code == 200


@pytest.fixture
def ai_on(admin):
    yield from _set_ai(admin, True)


@pytest.fixture
def ai_off(admin):
    yield from _set_ai(admin, False)


GOOD = case("correct")["answer"]
BAD = case("wrong")["answer"]


def graded_correct(login_as, module, question, gateway, pages, ai_on):
    """learner1 answers; the AI grades it correct."""
    learner = login_as("learner1")
    answer, result = answer_one(learner, module, question, GOOD)
    assert answer["grade"]["evaluated_by"] == "ai"
    return learner, answer, result


def graded_incorrect(login_as, module, question, gateway, pages, ai_on):
    gateway.text = reply_on_page("wrong")
    learner = login_as("learner1")
    answer, result = answer_one(learner, module, question, BAD)
    assert answer["grade"]["verdict"] == "incorrect"
    return learner, answer, result


def queue(client, **params):
    response = client.get("/v1/review-queue", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def audit_entries(admin):
    """The whole log, page by page: over a test session it outgrows one page of 500."""
    entries, after = [], 0
    while page := admin.get("/v1/audit", params={"after": after, "limit": 500}).json()["entries"]:
        entries += page
        after = page[-1]["seq"]
    return entries


# --- the learner asks ----------------------------------------------------------------------


def test_lrn14_a_learner_asks_a_human_to_review_an_ai_grade(
    login_as, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    response = learner.post(f"/v1/answers/{answer['answer_id']}/review-requests")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["review"] == {"state": "requested", "reason": "learner_request", "note": None}
    assert body["grade"]["evaluated_by"] == "ai"  # the AI grade stays until a human decides


def test_lrn14_a_second_request_on_the_same_grade_is_refused(
    login_as, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    url = f"/v1/answers/{answer['answer_id']}/review-requests"
    assert learner.post(url).status_code == 201
    again = learner.post(url)
    assert again.status_code == 409 and again.json()["code"] == "already_requested"


def test_lrn14_only_an_ai_grade_can_be_sent_to_review(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    learner = login_as("learner1")
    choice = approved_question(instructor, owner, module)  # single choice, scored by rule
    attempt = start(learner, module)
    ids = [q["id"] for q in attempt["questions"]]
    result = submit(
        learner,
        attempt,
        {
            q: (GOOD if q == question["id"] else ["a"])
            for q in ids
            if q in (question["id"], choice["id"])
        },
    )
    by_question = {a["question_id"]: a for a in result["answers"]}
    rule_graded = by_question[choice["id"]]
    assert rule_graded["grade"]["evaluated_by"] == "rule"
    response = learner.post(f"/v1/answers/{rule_graded['answer_id']}/review-requests")
    assert response.status_code == 409 and response.json()["code"] == "not_ai_graded"


def test_sec19_another_learners_answer_is_not_found(
    login_as, module, question, gateway, pages, ai_on
):
    _, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    other = login_as("learner2")
    assert other.post(f"/v1/answers/{answer['answer_id']}/review-requests").status_code == 404


@pytest.mark.parametrize("who", ["instructor1", "owner1", "admin1"])
def test_prn09_only_a_learner_can_ask_for_a_review(
    login_as, module, question, gateway, pages, ai_on, who
):
    _, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    response = login_as(who).post(f"/v1/answers/{answer['answer_id']}/review-requests")
    assert response.status_code == 403


def test_sec25_a_request_writes_an_audit_event_without_the_answer_text(
    login_as, admin, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    learner.post(f"/v1/answers/{answer['answer_id']}/review-requests")
    (event,) = [
        e
        for e in audit_entries(admin)
        if e["action"] == "review.request" and e["target"] == f"answer/{answer['answer_id']}"
    ]
    assert event["actor"] == ID["learner1"]
    assert event["detail"]["question_id"] == question["id"]
    assert BAD not in json.dumps(event, ensure_ascii=False)


# --- the queue -----------------------------------------------------------------------------


def test_lrn14_a_requested_answer_reaches_the_queue_of_the_learners_instructor(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    assert queue(instructor) == []  # nobody asked yet
    learner.post(f"/v1/answers/{answer['answer_id']}/review-requests")
    (item,) = queue(instructor)
    assert item["answer_id"] == answer["answer_id"]
    assert item["review"] == {"state": "requested", "reason": "learner_request", "note": None}
    assert item["learner_id"] == ID["learner1"]  # a pseudonymous ID, never a name
    assert item["answer"] == {"text": BAD}
    assert item["grade"]["evaluated_by"] == "ai" and item["grade"]["reason"]
    assert item["grade"]["quote"] and item["grade"]["source_page"]
    assert item["question"]["id"] == question["id"]
    assert item["module"]["id"] == module["id"]
    assert item["resolved_at"] is None


def test_sec19_an_instructor_of_another_group_sees_nothing(
    login_as, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    learner.post(f"/v1/answers/{answer['answer_id']}/review-requests")
    assert queue(login_as("instructor2")) == []


def test_sec19_a_group_the_caller_does_not_instruct_is_not_found(login_as, instructor):
    other_group = login_as("instructor2").get("/v1/groups").json()[0]["id"]
    response = instructor.get("/v1/review-queue", params={"group_id": other_group})
    assert response.status_code == 404


@pytest.mark.parametrize("who", ["learner1", "owner1", "admin1"])
def test_prn09_only_instructors_read_the_queue(login_as, who):
    assert login_as(who).get("/v1/review-queue").status_code == 403


def test_prn08_answers_no_grade_exists_for_wait_in_the_queue(
    login_as, instructor, module, question, gateway, pages, ai_off
):
    """The AI is off, so the free-text answer waits for a human from the start."""
    learner = login_as("learner1")
    answer, _ = answer_one(learner, module, question, GOOD)
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_off"}
    (item,) = queue(instructor)
    assert item["answer_id"] == answer["answer_id"]
    assert item["grade"] is None and item["grade_history"] == []


def test_prn08_a_human_graded_question_goes_straight_to_the_queue(
    login_as, instructor, owner, module, gateway, pages, ai_on
):
    human = approved_question(instructor, owner, module, free_text_body(module))
    answer, _ = answer_one(login_as("learner1"), module, human, "Drošība.")
    (item,) = queue(instructor)
    assert item["review"] == {"state": "awaiting_human", "reason": "grader_human"}
    assert item["answer_id"] == answer["answer_id"] and gateway.calls == []


# --- the instructor decides ----------------------------------------------------------------


def test_prn08_an_instructor_overrides_an_ai_grade_and_the_history_keeps_it(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    assert (result["score_percent"], result["passed"]) == (0, False)
    learner.post(f"/v1/answers/{answer['answer_id']}/review-requests")

    response = instructor.post(
        f"/v1/answers/{answer['answer_id']}/grades",
        json={"verdict": "correct", "comment": "Atbilde aptver visus punktus."},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    grade = body["grade"]
    assert (grade["evaluated_by"], grade["verdict"], grade["current"]) == ("human", "correct", True)
    assert grade["graded_by"] == ID["instructor1"]
    assert grade["comment"] == "Atbilde aptver visus punktus."
    assert "label" not in grade  # a human grade is not AI-evaluated
    history = body["grade_history"]
    assert [g["evaluated_by"] for g in history] == ["ai", "human"]
    assert [g["current"] for g in history] == [False, True]
    assert history[1]["supersedes"] == history[0]["id"]
    assert history[0]["reason"] and history[0]["verdict"] == "incorrect"  # the AI grade is kept
    assert body["correct"] is True
    assert body["review"] == {"state": "resolved", "reason": "learner_request", "note": None}


def test_lrn13_the_override_replaces_the_ai_grade_in_the_score_and_in_module_progress(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    instructor.post(f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "correct"})
    after = learner.get(f"/v1/test-attempts/{result['attempt_id']}").json()["result"]
    assert (after["score_percent"], after["passed"], after["status"]) == (100, True, "final")
    assert after["correct"] == 1
    assert after["answers"][0]["grade"]["evaluated_by"] == "human"
    course_id = module["course_id"]
    test = module_progress(learner, module, course_id)["test"]
    assert (test["passed"], test["best_score_percent"], test["awaiting_review"]) == (
        True,
        100,
        False,
    )


def test_lrn13_a_human_grade_finishes_an_attempt_that_waited_for_one(
    login_as, instructor, module, question, gateway, pages, ai_off
):
    learner = login_as("learner1")
    answer, result = answer_one(learner, module, question, GOOD)  # the AI is off
    assert (result["status"], result["score_percent"]) == ("awaiting_review", None)
    response = instructor.post(
        f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "correct"}
    )
    assert response.status_code == 201
    assert response.json()["grade_history"][0]["supersedes"] is None
    after = learner.get(f"/v1/test-attempts/{result['attempt_id']}").json()["result"]
    assert (after["status"], after["score_percent"], after["passed"]) == ("final", 100, True)
    assert after["pending_answers"] == 0
    assert queue(instructor) == []


def test_lrn13_confirming_the_ai_grade_resolves_the_request_without_changing_the_score(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    learner.post(f"/v1/answers/{answer['answer_id']}/review-requests")
    instructor.post(f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "incorrect"})
    after = learner.get(f"/v1/test-attempts/{result['attempt_id']}").json()["result"]
    assert (after["score_percent"], after["passed"]) == (0, False)
    assert queue(instructor) == []
    (resolved,) = queue(instructor, state="resolved")
    assert resolved["answer_id"] == answer["answer_id"]
    assert resolved["resolved_at"] and resolved["review"]["state"] == "resolved"


def test_lrn13_a_module_the_learner_already_completed_stays_complete(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_correct(login_as, module, question, gateway, pages, ai_on)
    course_id = module["course_id"]
    view_all(learner, module)
    before = module_progress(learner, module, course_id)
    assert before["status"] == "completed" and before["completed_at"]
    instructor.post(f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "incorrect"})
    after = module_progress(learner, module, course_id)
    assert after["test"]["passed"] is False  # the new grade lowers the attempt's score ...
    assert (after["status"], after["completed_at"]) == ("completed", before["completed_at"])


def test_sec19_an_instructor_of_another_group_cannot_grade_the_answer(
    login_as, module, question, gateway, pages, ai_on
):
    _, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    response = login_as("instructor2").post(
        f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "correct"}
    )
    assert response.status_code == 404


@pytest.mark.parametrize("who", ["learner1", "owner1", "admin1"])
def test_prn09_only_instructors_grade(login_as, module, question, gateway, pages, ai_on, who):
    _, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    response = login_as(who).post(
        f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "correct"}
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"verdict": "maybe"},
        {},
        {"verdict": "correct", "evaluated_by": "ai"},
        {"verdict": "correct", "graded_by": "someone-else"},
        {"verdict": "correct", "comment": "x" * 1001},
    ],
)
def test_prn08_a_grade_through_the_api_cannot_name_another_grader(
    login_as, instructor, module, question, gateway, pages, ai_on, body
):
    _, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    response = instructor.post(f"/v1/answers/{answer['answer_id']}/grades", json=body)
    assert response.status_code == 422


def test_sec25_a_human_grade_writes_an_audit_event_with_the_verdicts_and_no_text(
    login_as, instructor, admin, module, question, gateway, pages, ai_on
):
    _, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    instructor.post(
        f"/v1/answers/{answer['answer_id']}/grades",
        json={"verdict": "correct", "comment": "Slepens-komentārs-4k2m"},
    )
    (event,) = [
        e
        for e in audit_entries(admin)
        if e["action"] == "grade.human" and e["target"] == f"answer/{answer['answer_id']}"
    ]
    assert event["actor"] == ID["instructor1"]
    assert (event["detail"]["from"], event["detail"]["to"]) == ("incorrect", "correct")
    dumped = json.dumps(event, ensure_ascii=False)
    assert BAD not in dumped and "Slepens-komentārs-4k2m" not in dumped


def test_prn08_an_instructor_may_grade_an_answer_that_was_not_in_the_queue(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    _, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    response = instructor.post(
        f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "correct"}
    )
    assert response.status_code == 201
    assert response.json()["review"] == {"state": "none", "reason": None}
    assert queue(instructor, state="resolved") == []  # there was no request to resolve
