"""PRN-08, LRN-14, SEC-19, SEC-23, SEC-25: an instructor's decision is remembered (#235).

When an instructor grades an answer the AI graded or left pending, core keeps the answer and the
decision as a confirmed example of that question. The grader's prompt carries up to five examples
of the question, newest first, marked as instructor decisions. An example informs the grader and
decides nothing: the model still judges, core still checks the quote, and a human can still
override. A real learner's example makes the grading call `restricted`.
"""

import json

import pytest
from sqlalchemy import text

from app.ai_grading import PROMPT_VERSION
from tests.ai_grading_helpers import CASES, HOSTED, case
from tests.courses_helpers import ID
from tests.questions_helpers import approved_question, free_text_body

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
    real_learner,
    reply_on_page,
)
from tests.test_human_review import _set_ai, audit_entries
from tests.test_module_tests_api import start, submit

# Slang a model does not recognise as "douse it with water and feel that the ashes are cold".
# Invented for this test; it names no person and no place.
SLANG = "Ugunskuru nočurkstinu un pelnus pačamdu ar ķepu."
GOOD = case("correct")["answer"]


@pytest.fixture
def ai_on(admin):
    yield from _set_ai(admin, True)


@pytest.fixture
def ai_off(admin):
    yield from _set_ai(admin, False)


def answer_as(learner, module, question, words):
    attempt = start(learner, module)
    result = submit(learner, attempt, {question["id"]: words})
    answer = next(a for a in result["answers"] if a["question_id"] == question["id"])
    return {**answer, "attempt_id": attempt["id"]}


def grade(instructor, answer, expect=201, **body):
    response = instructor.post(f"/v1/answers/{answer['answer_id']}/grades", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def examples(owner, question, **params):
    response = owner.get(f"/v1/questions/{question['id']}/examples", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def prompt(gateway, call=-1):
    """The system and the user message of a recorded grading call."""
    messages, _ = gateway.calls[call]
    return messages[0]["content"], messages[1]["content"]


def overridden(login_as, instructor, module, question, gateway, words=SLANG, who="learner1"):
    """`who` writes `words`, the AI marks it wrong, the instructor marks it right."""
    gateway.text = reply_on_page("wrong")
    answer = answer_as(login_as(who), module, question, words)
    assert answer["grade"]["evaluated_by"] == "ai" and answer["correct"] is False
    return answer, grade(instructor, answer, verdict="correct")


# --- the owner's example: slang the model does not know -----------------------------------------


def test_prn08_an_instructors_override_reaches_the_grader_the_next_time_the_same_answer_comes(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    # learner1 writes slang; the model does not see it as correct.
    answer, human = overridden(login_as, instructor, module, question, gateway)
    system, user = prompt(gateway)
    assert "<instructor_decisions>" not in user  # nothing was remembered yet
    # The instructor marked it right, and core remembered the decision.
    assert human["correct"] is True
    (kept,) = examples(owner, question)
    assert kept["answer_text"] == SLANG
    assert [p["covered"] for p in kept["points"]] == [True, True]

    # learner2 writes the same thing; the grading call carries the instructor's decision.
    gateway.text = reply_on_page("correct")
    second = answer_as(login_as("learner2"), module, question, SLANG)

    system, user = prompt(gateway)
    assert "instructor" in system and "<instructor_decisions>" in system
    decisions = user[user.index("<instructor_decisions>") : user.index("</instructor_decisions>")]
    assert f"<example_answer>\n{SLANG}\n</example_answer>" in decisions
    assert "<points>[true, true]</points>" in decisions
    # The learner's own answer still comes after the examples, in its own block.
    assert user.rindex("<answer>") > user.index("</instructor_decisions>")
    # The model answered with the example in view; core stored its grade as any AI grade.
    assert (second["grade"]["evaluated_by"], second["correct"], second["score"]) == ("ai", True, 1)


def test_sec25_the_ai_grade_names_the_examples_the_grader_saw_and_the_new_prompt_version(
    login_as, instructor, owner, admin, module, question, gateway, pages, ai_on
):
    first, _ = overridden(login_as, instructor, module, question, gateway)
    (kept,) = examples(owner, question)
    second = answer_as(login_as("learner2"), module, question, SLANG)
    events = [e for e in audit_entries(admin) if e["action"] == "grade.ai"]
    first_event = next(e for e in events if e["target"] == f"answer/{first['answer_id']}")
    assert first_event["detail"]["example_ids"] == []
    event = next(e for e in events if e["target"] == f"answer/{second['answer_id']}")
    assert event["detail"]["example_ids"] == [kept["id"]]
    assert event["detail"]["prompt_version"] == PROMPT_VERSION == "grade-free-text-2"
    assert second["grade"]["generation"]["prompt_version"] == "grade-free-text-2"


def test_prn08_an_example_decides_nothing_the_quote_check_still_holds(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    overridden(login_as, instructor, module, question, gateway)
    lying = {**case("correct")["model_reply"], "page": 2, "quote": "Šāda teikuma lapā nav."}
    gateway.text = json.dumps(lying, ensure_ascii=False)
    second = answer_as(login_as("learner2"), module, question, SLANG)
    assert second["grade"] is None
    assert second["review"] == {"state": "awaiting_human", "reason": "ai_unverified"}


# --- when an example is stored -------------------------------------------------------------------


def test_prn08_a_stored_example_holds_the_decision_and_never_the_learner(
    login_as, instructor, owner, admin, module, question, gateway, pages, ai_on
):
    answer, human = overridden(login_as, instructor, module, question, gateway)
    (kept,) = examples(owner, question)
    assert set(kept) == {
        "id",
        "question_id",
        "question_version",
        "answer_text",
        "points",
        "score",
        "verdict",
        "classification",
        "graded_by",
        "grade_id",
        "created_at",
    }
    assert kept["points"] == [
        {"text": CASES["expected_points"][0], "covered": True, "weight": 1},
        {"text": CASES["expected_points"][1], "covered": True, "weight": 1},
    ]
    assert (kept["question_id"], kept["question_version"]) == (question["id"], question["version"])
    assert (kept["score"], kept["verdict"], kept["classification"]) == (1, "correct", "public")
    assert (kept["graded_by"], kept["grade_id"]) == (ID["instructor1"], human["grade"]["id"])
    assert ID["learner1"] not in json.dumps(kept)
    assert human["grade"]["reuse"] is True

    event = [e for e in audit_entries(admin) if e["action"] == "grade.example"][-1]
    assert (event["actor"], event["target"]) == (ID["instructor1"], f"example/{kept['id']}")
    assert event["detail"]["question_id"] == question["id"]
    assert event["detail"]["grade_id"] == human["grade"]["id"]
    assert SLANG not in json.dumps(event, ensure_ascii=False)


def test_prn08_a_per_point_decision_is_remembered_per_point(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    gateway.text = reply_on_page("wrong")
    answer = answer_as(login_as("learner1"), module, question, SLANG)
    grade(instructor, answer, points=[True, False])
    (kept,) = examples(owner, question)
    assert [p["covered"] for p in kept["points"]] == [True, False]
    assert (kept["score"], kept["verdict"]) == (0.5, "incorrect")
    answer_as(login_as("learner2"), module, question, SLANG)
    assert "<points>[true, false]</points>" in prompt(gateway)[1]


def test_prn08_do_not_reuse_stores_no_example(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    gateway.text = reply_on_page("wrong")
    answer = answer_as(login_as("learner1"), module, question, SLANG)
    human = grade(instructor, answer, verdict="correct", reuse=False)
    assert (human["grade"]["reuse"], human["correct"]) == (False, True)  # the grade itself stands
    assert examples(owner, question) == []
    answer_as(login_as("learner2"), module, question, SLANG)
    assert "<instructor_decisions>" not in prompt(gateway)[1]


def test_prn08_an_answer_the_ai_left_pending_becomes_an_example_when_an_instructor_grades_it(
    login_as, instructor, owner, module, question, gateway, pages, ai_off
):
    answer = answer_as(login_as("learner1"), module, question, SLANG)
    assert answer["review"] == {"state": "awaiting_human", "reason": "ai_off"}
    grade(instructor, answer, points=[True, True])
    assert [e["answer_text"] for e in examples(owner, question)] == [SLANG]


def test_prn08_an_answer_the_ai_never_met_becomes_no_example(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    """A question a human grades, and a choice answer: the AI grades neither, so neither
    decision teaches it."""
    human_graded = approved_question(
        instructor, owner, module, free_text_body(module, grader="human")
    )
    choice = approved_question(instructor, owner, module)
    learner = login_as("learner1")
    attempt = start(learner, module)
    gateway.text = reply_on_page("correct")
    result = submit(
        learner,
        attempt,
        {question["id"]: GOOD, human_graded["id"]: "Drošība.", choice["id"]: ["b"]},
    )
    by_question = {a["question_id"]: a for a in result["answers"]}
    grade(instructor, by_question[human_graded["id"]], verdict="correct")
    grade(instructor, by_question[choice["id"]], verdict="correct")
    assert examples(owner, human_graded) == []
    assert examples(owner, choice) == []
    assert examples(owner, question) == []  # the AI's own grade is no instructor decision


def test_prn08_a_later_human_grade_replaces_the_answers_example(
    login_as, instructor, owner, admin, module, question, gateway, pages, ai_on
):
    answer, _ = overridden(login_as, instructor, module, question, gateway)
    (first,) = examples(owner, question)
    again = grade(instructor, answer, points=[True, False])
    (second,) = examples(owner, question)
    assert second["id"] != first["id"] and second["grade_id"] == again["grade"]["id"]
    assert [p["covered"] for p in second["points"]] == [True, False]
    # A later "do not reuse" on the same answer leaves none.
    grade(instructor, answer, verdict="correct", reuse=False)
    assert examples(owner, question) == []
    deleted = [e for e in audit_entries(admin) if e["action"] == "grade.example_delete"]
    assert [e["target"] for e in deleted[-2:]] == [
        f"example/{first['id']}",
        f"example/{second['id']}",
    ]


# --- the prompt carries up to five, newest first -------------------------------------------------


def test_prn08_the_prompt_carries_at_most_five_examples_newest_first(
    login_as, instructor, owner, admin, module, question, gateway, pages, ai_on
):
    learner = login_as("learner1")
    gateway.text = reply_on_page("wrong")
    for n in range(1, 7):  # six attempts, six overridden answers
        grade(
            instructor,
            answer_as(learner, module, question, f"Atbilde numur {n}."),
            verdict="correct",
        )
    listed = examples(owner, question)
    assert [e["answer_text"] for e in listed] == [f"Atbilde numur {n}." for n in range(6, 0, -1)]

    last = answer_as(login_as("learner2"), module, question, SLANG)

    _, user = prompt(gateway)
    assert user.count("<decision>") == 5 and "Atbilde numur 1." not in user
    positions = [user.index(f"Atbilde numur {n}.") for n in range(6, 1, -1)]
    assert positions == sorted(positions)  # newest first
    event = next(
        e
        for e in audit_entries(admin)
        if e["action"] == "grade.ai" and e["target"] == f"answer/{last['answer_id']}"
    )
    assert event["detail"]["example_ids"] == [e["id"] for e in listed[:5]]
    assert len(examples(owner, question, limit=2)) == 2


# --- hygiene: an example belongs to the expected points it judged --------------------------------


def edit(instructor, question, **changes):
    response = instructor.patch(f"/v1/questions/{question['id']}", json=changes)
    assert response.status_code == 200, response.text
    return response.json()


FIRST, SECOND = CASES["expected_points"]


@pytest.mark.parametrize(
    "points",
    [
        [{"lv": FIRST + " pamatīgi"}, {"lv": SECOND}],  # the text
        [{"lv": SECOND}, {"lv": FIRST}],  # the order
        [{"lv": FIRST}],  # the number
        [{"lv": FIRST}, {"lv": SECOND}, {"lv": "Neatstāj bez uzraudzības"}],
        [{"lv": FIRST, "weight": 2}, {"lv": SECOND}],  # a weight
    ],
)
def test_prn08_a_change_to_the_expected_points_drops_the_questions_examples(
    login_as, instructor, owner, admin, module, question, gateway, pages, ai_on, points
):
    overridden(login_as, instructor, module, question, gateway)
    (kept,) = examples(owner, question)
    edit(instructor, question, expected_points=points)
    assert examples(owner, question) == []
    event = [e for e in audit_entries(admin) if e["action"] == "grade.example_delete"][-1]
    assert (event["target"], event["actor"]) == (f"example/{kept['id']}", ID["instructor1"])


def test_prn08_any_other_edit_keeps_the_examples(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    overridden(login_as, instructor, module, question, gateway)
    edit(
        instructor,
        question,
        explanation={"lv": "Jauns skaidrojums."},
        expected_points=[{"lv": FIRST, "weight": 1}, {"lv": SECOND}],  # the same points, resent
    )
    assert len(examples(owner, question)) == 1


def test_cnt05_an_attempt_drawn_with_other_points_is_graded_without_the_new_examples(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    """An example judged today's points. An attempt that drew the question before an edit
    answers the old points, so the example does not fit it."""
    waiting = login_as("learner2")
    attempt = start(waiting, module)  # draws the two-point version
    edited = edit(instructor, question, expected_points=[{"lv": FIRST}])
    owner.post(f"/v1/proposals/{edited['proposal_id']}/approve")
    gateway.text = json.dumps({**case("wrong")["model_reply"], "page": 2, "points": [False]})
    answer = answer_as(login_as("learner1"), module, question, SLANG)
    grade(instructor, answer, verdict="correct")
    assert len(examples(owner, question)) == 1
    gateway.text = reply_on_page("wrong")
    submit(waiting, attempt, {question["id"]: SLANG})
    assert "<instructor_decisions>" not in prompt(gateway)[1]


# --- classification (SEC-23) ---------------------------------------------------------------------


def test_sec23_a_real_learners_example_makes_the_grading_call_restricted(
    login_as, instructor, owner, module, question, gateway, pages, ai_on, real_learner
):
    """learner1 is a real learner here; learner2 is a demo account, whose own answer alone
    would be `public`."""
    overridden(login_as, instructor, module, question, gateway)
    assert examples(owner, question)[0]["classification"] == "restricted"
    answer_as(login_as("learner2"), module, question, GOOD)
    messages, classification = gateway.calls[-1]
    assert SLANG in messages[1]["content"] and classification == "restricted"


def test_sec23_a_demo_accounts_example_keeps_a_demo_call_public(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    overridden(login_as, instructor, module, question, gateway)
    assert examples(owner, question)[0]["classification"] == "public"
    answer_as(login_as("learner2"), module, question, GOOD)
    assert gateway.calls[-1][1] == "public"


def test_sec23_a_real_learners_example_never_reaches_a_hosted_model(
    login_as, instructor, owner, module, question, gateway, pages, ai_on, core_engine
):
    """Two examples, one from a real learner. On the labeled showcase the demo learner is graded
    with the public example only, and the call stays `public`."""
    overridden(login_as, instructor, module, question, gateway, words="Publiska atbilde.")
    with core_engine.begin() as conn:
        conn.execute(
            text("UPDATE core.users SET demo = false WHERE id = :id"), {"id": ID["learner4"]}
        )
    try:
        overridden(login_as, instructor, module, question, gateway, words=SLANG, who="learner4")
    finally:
        with core_engine.begin() as conn:
            conn.execute(
                text("UPDATE core.users SET demo = true WHERE id = :id"), {"id": ID["learner4"]}
            )
    kept = examples(owner, question)
    assert [e["classification"] for e in kept] == ["restricted", "public"]

    gateway._info = HOSTED
    gateway.text = reply_on_page("correct")
    answer = answer_as(login_as("learner2"), module, question, GOOD)

    messages, classification = gateway.calls[-1]
    assert classification == "public"
    assert SLANG not in json.dumps(messages, ensure_ascii=False)
    assert "Publiska atbilde." in messages[1]["content"]
    assert answer["grade"]["generation"]["locality"] == "hosted_showcase"


# --- the content owner reads and removes examples (SEC-19) ---------------------------------------


@pytest.mark.parametrize("who", ["instructor1", "admin1", "learner1"])
def test_sec19_only_a_content_owner_reads_and_removes_examples(
    login_as, instructor, owner, module, question, gateway, pages, ai_on, who
):
    overridden(login_as, instructor, module, question, gateway, who="learner2")
    (kept,) = examples(owner, question)
    client = login_as(who)
    assert client.get(f"/v1/questions/{question['id']}/examples").status_code == 403
    assert client.delete(f"/v1/questions/{question['id']}/examples/{kept['id']}").status_code == 403
    assert len(examples(owner, question)) == 1


def test_sec19_a_question_or_an_example_that_does_not_exist_is_not_found(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    overridden(login_as, instructor, module, question, gateway)
    (kept,) = examples(owner, question)
    other = approved_question(instructor, owner, module, free_text_body(module, grader="ai"))
    nowhere = "00000000-0000-4000-8000-000000000000"
    assert owner.get(f"/v1/questions/{nowhere}/examples").status_code == 404
    assert owner.get("/v1/questions/not-a-uuid/examples").status_code == 404
    for path in (
        f"/v1/questions/{question['id']}/examples/{nowhere}",
        f"/v1/questions/{other['id']}/examples/{kept['id']}",  # another question's example
        f"/v1/questions/{nowhere}/examples/{kept['id']}",
    ):
        assert owner.delete(path).status_code == 404, path
    assert owner.get(f"/v1/questions/{question['id']}/examples?limit=0").status_code == 422
    assert len(examples(owner, question)) == 1


def test_sec25_a_content_owner_deletes_an_example_and_the_delete_is_audited(
    login_as, instructor, owner, admin, module, question, gateway, pages, ai_on
):
    answer, human = overridden(login_as, instructor, module, question, gateway)
    (kept,) = examples(owner, question)
    response = owner.delete(f"/v1/questions/{question['id']}/examples/{kept['id']}")
    assert (response.status_code, response.content) == (204, b"")
    assert examples(owner, question) == []

    event = [e for e in audit_entries(admin) if e["action"] == "grade.example_delete"][-1]
    assert (event["actor"], event["target"]) == (ID["owner1"], f"example/{kept['id']}")
    assert event["detail"]["question_id"] == question["id"]
    assert event["detail"]["question_version"] == question["version"]
    assert SLANG not in json.dumps(event, ensure_ascii=False)
    # The grade the example came from, and the learner's score, stay as they are.
    after = login_as("learner1").get(f"/v1/test-attempts/{answer['attempt_id']}").json()["result"]
    assert after["answers"][0]["grade"]["id"] == human["grade"]["id"]
    assert (after["score"], after["score_percent"], after["passed"]) == (1, 100, True)
    # The grader no longer sees the example.
    answer_as(login_as("learner2"), module, question, SLANG)
    assert "<instructor_decisions>" not in prompt(gateway)[1]
    assert owner.delete(f"/v1/questions/{question['id']}/examples/{kept['id']}").status_code == 404
