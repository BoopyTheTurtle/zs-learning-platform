"""LRN-14, SEC-19, SEC-25: a learner asks for a review of an AI grade with a note (#234).

The note is the learner's own words on what is wrong with the correction. The learner reads it on
their own answer and the instructors of the learner's group read it in the review queue, beside
the answer, the points, and the quote. It reaches no audit entry and no model.
"""

import pytest

from tests.ai_grading_helpers import CASES

# The AI grading fixtures are test arguments here, which ruff reads as redefinitions.
# ruff: noqa: F811
from tests.test_ai_grading_api import (  # noqa: F401
    admin,
    catalog,
    empty_courses,
    gateway,
    instructor,
    module,
    owner,
    pages,
    question,
)
from tests.test_human_review import (  # noqa: F401
    ai_on,
    audit_entries,
    graded_incorrect,
    queue,
)

NOTE = "Es rakstīju par ūdeni, tikai citiem vārdiem."


def ask(learner, answer, expect=201, **body):
    response = learner.post(f"/v1/answers/{answer['answer_id']}/review-requests", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def test_lrn14_a_review_request_carries_the_learners_note(
    login_as, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    body = ask(learner, answer, note=NOTE)
    assert body["review"] == {"state": "requested", "reason": "learner_request", "note": NOTE}
    assert body["grade"]["evaluated_by"] == "ai"  # the AI grade stays until a human decides
    again = learner.get(f"/v1/test-attempts/{result['attempt_id']}").json()["result"]
    assert again["answers"][0]["review"]["note"] == NOTE  # the learner reads their own note


def test_lrn14_the_note_reaches_the_instructors_queue_with_the_answer_the_points_and_the_quote(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    ask(learner, answer, note=NOTE)
    (item,) = queue(instructor)
    assert item["review"] == {"state": "requested", "reason": "learner_request", "note": NOTE}
    assert item["answer"] == {"text": answer["answer"]["text"]}
    assert [p["text"] for p in item["grade"]["points"]] == CASES["expected_points"]
    assert [p["covered"] for p in item["grade"]["points"]] == [False, False]
    assert item["grade"]["quote"] in CASES["page_text"]


def test_lrn14_a_request_without_a_note_still_works_and_reads_as_no_note(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    no_body = learner.post(f"/v1/answers/{answer['answer_id']}/review-requests")
    assert no_body.status_code == 201, no_body.text
    assert no_body.json()["review"] == {
        "state": "requested",
        "reason": "learner_request",
        "note": None,
    }
    assert queue(instructor)[0]["review"]["note"] is None


def test_lrn14_an_empty_body_is_a_request_without_a_note(
    login_as, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    assert ask(learner, answer)["review"]["note"] is None


def test_lrn14_the_note_is_trimmed(login_as, module, question, gateway, pages, ai_on):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    assert ask(learner, answer, note=f"  {NOTE}\n")["review"]["note"] == NOTE


@pytest.mark.parametrize(
    "body",
    [{"note": ""}, {"note": "x" * 501}, {"note": 7}, {"note": NOTE, "verdict": "correct"}],
)
def test_lrn14_a_note_outside_one_to_five_hundred_characters_is_refused_and_nothing_is_filed(
    login_as, instructor, module, question, gateway, pages, ai_on, body
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    ask(learner, answer, expect=422, **body)
    assert queue(instructor) == []
    assert ask(learner, answer, note="x" * 500)["review"]["note"] == "x" * 500


def test_lrn14_a_second_request_on_the_same_grade_is_refused_and_keeps_the_first_note(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    ask(learner, answer, note=NOTE)
    again = ask(learner, answer, expect=409, note="Cita piezīme.")
    assert again["code"] == "already_requested"
    assert queue(instructor)[0]["review"]["note"] == NOTE


def test_lrn14_the_note_stays_with_the_answer_after_the_instructor_decides(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    ask(learner, answer, note=NOTE)
    graded = instructor.post(
        f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": "correct"}
    )
    assert graded.json()["review"] == {
        "state": "resolved",
        "reason": "learner_request",
        "note": NOTE,
    }
    (resolved,) = queue(instructor, state="resolved")
    assert resolved["review"]["note"] == NOTE


def test_sec19_only_the_learner_and_the_groups_instructors_read_the_note(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    ask(learner, answer, note=NOTE)
    # Another learner has no such attempt and no such answer.
    other = login_as("learner2")
    assert other.get(f"/v1/test-attempts/{result['attempt_id']}").status_code == 404
    assert (
        other.post(f"/v1/answers/{answer['answer_id']}/review-requests", json={}).status_code == 404
    )
    # An instructor of another group gets an empty queue; the owner and the admin get none.
    assert NOTE not in login_as("instructor2").get("/v1/review-queue").text
    for who in ("owner1", "admin1"):
        assert login_as(who).get("/v1/review-queue").status_code == 403


def test_sec25_the_audit_event_says_a_note_came_and_never_holds_it(
    login_as, admin, module, question, gateway, pages, ai_on
):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    ask(learner, answer, note=NOTE)
    entries = audit_entries(admin)
    request = [e for e in entries if e["action"] == "review.request"][-1]
    assert request["target"] == f"answer/{answer['answer_id']}"
    assert request["detail"]["with_note"] is True
    assert NOTE not in str(entries)


def test_prn08_the_note_goes_to_no_model(login_as, module, question, gateway, pages, ai_on):
    learner, answer, _ = graded_incorrect(login_as, module, question, gateway, pages, ai_on)
    calls = len(gateway.calls)
    ask(learner, answer, note=NOTE)
    assert len(gateway.calls) == calls
    assert NOTE not in str(gateway.calls)
