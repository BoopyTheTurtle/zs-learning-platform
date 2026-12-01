"""ANA-02, SEC-19: AI grades and the human overrides of them, per question (#246)."""

# The AI grading fixtures are test arguments here, which ruff reads as redefinitions.
# ruff: noqa: F811
from tests.ai_grading_helpers import case
from tests.courses_helpers import ID
from tests.test_ai_grading_api import (  # noqa: F401
    admin,
    ai_on,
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


def test_ana02_an_override_counts_only_when_the_human_changes_the_score(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    # learner1: AI says wrong, the instructor overrides to right.
    gateway.text = reply_on_page("wrong")
    first, _ = answer_one(login_as("learner1"), module, question, case("wrong")["answer"])
    assert instructor.post(
        f"/v1/answers/{first['answer_id']}/grades", json={"verdict": "correct"}
    ).status_code in (200, 201)
    # learner2: AI says right, the instructor confirms: no override.
    gateway.text = reply_on_page("correct")
    second, _ = answer_one(login_as("learner2"), module, question, case("correct")["answer"])
    assert instructor.post(
        f"/v1/answers/{second['answer_id']}/grades", json={"verdict": "correct"}
    ).status_code in (200, 201)
    # learner4: AI says wrong and nobody reviews.
    gateway.text = reply_on_page("wrong")
    answer_one(login_as("learner4"), module, question, case("wrong")["answer"])

    body = owner.get(f"/v1/questions/{question['id']}/stats").json()
    totals = body["totals"]
    assert (totals["ai_grades"], totals["ai_overrides"], totals["override_rate_percent"]) == (
        3,
        1,
        33,
    )
    assert (totals["answers"], totals["misses"]) == (3, 1)  # the override moved a miss
    assert body["type"] == "free_text" and totals["options"] == []
    assert not any(ID[n] in str(body) for n in ("learner1", "learner2", "learner4"))
    listed = instructor.get(
        f"/v1/courses/{module['course_id']}/question-stats", params={"sort": "override_rate"}
    )
    assert listed.json()[0]["question_id"] == question["id"]


def test_ana02_an_answer_waiting_for_a_grade_counts_as_awaiting_only(
    login_as, owner, module, question, gateway, pages, admin
):
    # The AI switch is off here, so the written answer waits for a human.
    assert admin.put("/v1/admin/ai", json={"enabled": False}).status_code == 200
    answer_one(login_as("learner1"), module, question, case("correct")["answer"])
    totals = owner.get(f"/v1/questions/{question['id']}/stats").json()["totals"]
    assert (totals["answers"], totals["misses"], totals["awaiting_grade"]) == (0, 0, 1)
    assert totals["miss_rate_percent"] is None and totals["ai_grades"] == 0
