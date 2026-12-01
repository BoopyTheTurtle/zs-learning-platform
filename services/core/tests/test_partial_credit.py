"""LRN-13, LRN-14, PRN-08: partial credit by expected points, and a human grade per point (#233).

A written answer scores the weight of its covered points over the total weight. The attempt's
score sums the answers' scores; the percent, the pass state, and module progress follow it.
`correct` stays true only at full score, so a partly right answer is a miss wherever right and
wrong are counted.
"""

import json

import psycopg
import pytest
from alembic import command

from app.seed import ALPHA
from tests.ai_grading_helpers import PAGE_TEXT
from tests.courses_helpers import ID
from tests.questions_helpers import approved_question, free_text_body

# The AI grading fixtures are test arguments here, which ruff reads as redefinitions.
# ruff: noqa: F811
from tests.test_ai_grading_api import (  # noqa: F401
    SOURCE_PAGE,
    admin,
    catalog,
    empty_courses,
    gateway,
    instructor,
    module,
    owner,
    pages,
)
from tests.test_db import alembic_config
from tests.test_module_tests_api import module_progress, start, submit

QUOTE = "Pirms aiziešanas ugunskuru aplej ar ūdeni un ar roku pārbauda, vai pelni ir auksti."
assert QUOTE in PAGE_TEXT
THREE = ["Aplej ar ūdeni", "Pārbauda pelnus", "Neatstāj bez uzraudzības"]


def judged(*points: bool) -> str:
    """What a well-behaved model answers when it judges the points so."""
    return json.dumps(
        {"points": list(points), "reason": "Pamatojums.", "quote": QUOTE, "page": SOURCE_PAGE},
        ensure_ascii=False,
    )


@pytest.fixture
def ai_on(admin):
    """The AI switch on, and back as found: other test files rely on the state they get."""
    before = admin.get("/v1/ai/status").json()["enabled"]
    assert admin.put("/v1/admin/ai", json={"enabled": True}).status_code == 200
    yield
    assert admin.put("/v1/admin/ai", json={"enabled": before}).status_code == 200


def three_point_body(module, weights=(None, None, None), **overrides):
    body = free_text_body(module, grader="ai", **overrides)
    body["expected_points"] = [
        {"lv": text} if weight is None else {"lv": text, "weight": weight}
        for text, weight in zip(THREE, weights, strict=True)
    ]
    return body


@pytest.fixture
def question(instructor, owner, module):
    """An approved free-text question with three expected points of equal weight."""
    return approved_question(instructor, owner, module, three_point_body(module))


def take(learner, module, answers):
    attempt = start(learner, module)
    result = submit(learner, attempt, answers)
    return {a["question_id"]: a for a in result["answers"]}, result


# --- the score of an answer and of an attempt ------------------------------------------------


def test_lrn14_two_of_three_points_score_two_thirds_and_the_attempt_follows(
    login_as, module, question, gateway, pages, ai_on
):
    gateway.text = judged(True, True, False)
    answers, result = take(login_as("learner1"), module, {question["id"]: "Aplej un pārbauda."})
    answer = answers[question["id"]]
    assert (answer["score"], answer["correct"]) == (0.6667, False)
    assert (answer["grade"]["score"], answer["grade"]["verdict"]) == (0.6667, "incorrect")
    assert (result["score"], result["total"], result["correct"]) == (0.6667, 1, 0)
    assert (result["score_percent"], result["passed"]) == (67, False)


def test_lrn13_a_partly_right_answer_lifts_the_attempt_over_the_pass_mark_and_the_module_follows(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    """Three right choice answers and two thirds of a written one: 3.6667 of 4 is 92 percent.
    Counted all or none it would be 75, below the pass mark of 80."""
    choices = [approved_question(instructor, owner, module) for _ in range(3)]
    gateway.text = judged(True, True, False)
    learner = login_as("learner1")
    _, result = take(
        learner,
        module,
        {question["id"]: "Aplej un pārbauda.", **{c["id"]: ["a"] for c in choices}},
    )
    assert (result["score"], result["total"], result["correct"]) == (3.6667, 4, 3)
    assert (result["score_percent"], result["passed"], result["status"]) == (92, True, "final")
    test = module_progress(learner, module, module["course_id"])["test"]
    assert (test["passed"], test["best_score_percent"], test["last_score_percent"]) == (
        True,
        92,
        92,
    )


def test_lrn14_correct_is_true_only_at_full_score(
    login_as, module, question, gateway, pages, ai_on
):
    gateway.text = judged(True, True, True)
    answers, result = take(login_as("learner1"), module, {question["id"]: "Viss."})
    answer = answers[question["id"]]
    assert (answer["score"], answer["correct"], answer["grade"]["verdict"]) == (1, True, "correct")
    assert (result["score"], result["correct"], result["score_percent"]) == (1, 1, 100)


def test_lrn14_a_choice_answer_scores_one_or_nothing_and_a_skipped_one_nothing(
    login_as, instructor, owner, module
):
    right, wrong, skipped = (approved_question(instructor, owner, module) for _ in range(3))
    answers, result = take(login_as("learner1"), module, {right["id"]: ["a"], wrong["id"]: ["b"]})
    assert [answers[q["id"]]["score"] for q in (right, wrong, skipped)] == [1, 0, 0]
    assert [answers[q["id"]]["grade"]["score"] for q in (right, wrong, skipped)] == [1, 0, 0]
    assert (result["score"], result["score_percent"]) == (1, 33)


def test_prn08_an_answer_that_waits_for_a_human_has_no_score_and_neither_has_the_attempt(
    login_as, instructor, owner, module
):
    asked = approved_question(instructor, owner, module, free_text_body(module, grader="human"))
    answers, result = take(login_as("learner1"), module, {asked["id"]: "Drošība."})
    assert (answers[asked["id"]]["score"], answers[asked["id"]]["correct"]) == (None, None)
    assert (result["score"], result["score_percent"], result["status"]) == (
        None,
        None,
        "awaiting_review",
    )


def test_prn08_a_partly_right_answer_counts_as_a_miss_where_right_and_wrong_are_counted(
    login_as, instructor, owner, module, gateway, pages, ai_on
):
    """`correct` is false below full score: the critical count and the dashboard read it."""
    asked = approved_question(
        instructor, owner, module, three_point_body(module, critical=True, topics=["fire"])
    )
    gateway.text = judged(True, True, False)
    _, result = take(login_as("learner1"), module, {asked["id"]: "Aplej un pārbauda."})
    assert result["critical_missed"] == 1
    board = instructor.get(f"/v1/groups/{ALPHA}/dashboard").json()
    assert (board["summary"]["answers"], board["summary"]["misses"]) == (1, 1)


# --- weights ---------------------------------------------------------------------------------


def test_lrn14_an_expected_point_carries_a_weight_and_reads_as_one_without(
    instructor, owner, module
):
    made = approved_question(instructor, owner, module, three_point_body(module, (3, None, 1)))
    assert [p["weight"] for p in made["expected_points"]] == [3, 1, 1]
    again = instructor.get(f"/v1/questions/{made['id']}").json()
    assert [p["weight"] for p in again["expected_points"]] == [3, 1, 1]


@pytest.mark.parametrize("weight", [0, 11, 1.5, "2", True])
def test_lrn14_a_weight_outside_one_to_ten_is_refused(instructor, module, weight):
    body = three_point_body(module, (weight, None, None))
    assert instructor.post(f"/v1/modules/{module['id']}/questions", json=body).status_code == 422


def test_lrn14_the_score_is_covered_weight_over_total_weight(
    login_as, instructor, owner, module, gateway, pages, ai_on
):
    asked = approved_question(instructor, owner, module, three_point_body(module, (3, 1, 1)))
    gateway.text = judged(True, False, False)
    answers, result = take(login_as("learner1"), module, {asked["id"]: "Aplej."})
    grade = answers[asked["id"]]["grade"]
    assert (grade["score"], result["score_percent"]) == (0.6, 60)
    assert [(p["covered"], p["weight"]) for p in grade["points"]] == [
        (True, 3),
        (False, 1),
        (False, 1),
    ]


def test_cnt05_an_attempt_keeps_the_weights_it_drew(
    login_as, instructor, owner, module, question, gateway, pages, ai_on
):
    """A weight edited after the attempt started does not move its score (CNT-05)."""
    learner = login_as("learner1")
    attempt = start(learner, module)
    changed = [
        {"lv": text, "weight": weight} for text, weight in zip(THREE, (1, 1, 8), strict=True)
    ]
    edit = instructor.patch(f"/v1/questions/{question['id']}", json={"expected_points": changed})
    assert edit.status_code == 200, edit.text
    gateway.text = judged(True, True, False)
    result = submit(learner, attempt, {question["id"]: "Aplej un pārbauda."})
    assert result["answers"][0]["score"] == 0.6667


# --- a human grade per point -------------------------------------------------------------------


def graded_by_ai(login_as, module, question, gateway, *points):
    gateway.text = judged(*points)
    learner = login_as("learner1")
    answers, result = take(learner, module, {question["id"]: "Aplej un pārbauda."})
    return learner, answers[question["id"]], result


def grade(instructor, answer, expect=201, **body):
    response = instructor.post(f"/v1/answers/{answer['answer_id']}/grades", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def test_lrn13_a_per_point_override_rescores_the_attempt_and_the_history_keeps_the_ai_grade(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_by_ai(login_as, module, question, gateway, False, False, False)
    assert (result["score"], result["score_percent"]) == (0, 0)

    body = grade(instructor, answer, points=[True, True, False], comment="Divi punkti ir.")

    human = body["grade"]
    assert (human["evaluated_by"], human["verdict"], human["score"]) == (
        "human",
        "incorrect",
        0.6667,
    )
    assert [(p["text"], p["covered"], p["weight"]) for p in human["points"]] == [
        (THREE[0], True, 1),
        (THREE[1], True, 1),
        (THREE[2], False, 1),
    ]
    assert (body["score"], body["correct"]) == (0.6667, False)
    history = body["grade_history"]
    assert [(g["evaluated_by"], g["current"], g["score"]) for g in history] == [
        ("ai", False, 0),
        ("human", True, 0.6667),
    ]
    assert [p["covered"] for p in history[0]["points"]] == [False, False, False]
    after = learner.get(f"/v1/test-attempts/{result['attempt_id']}").json()["result"]
    assert (after["score"], after["score_percent"], after["correct"]) == (0.6667, 67, 0)


def test_lrn13_every_point_covered_is_a_correct_grade(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    learner, answer, result = graded_by_ai(login_as, module, question, gateway, True, False, False)
    body = grade(instructor, answer, points=[True, True, True])
    assert (body["grade"]["verdict"], body["grade"]["score"], body["correct"]) == (
        "correct",
        1,
        True,
    )
    after = learner.get(f"/v1/test-attempts/{result['attempt_id']}").json()["result"]
    assert (after["score_percent"], after["passed"], after["correct"]) == (100, True, 1)


@pytest.mark.parametrize(
    ("verdict", "covered", "score"), [("correct", True, 1), ("incorrect", False, 0)]
)
def test_lrn13_a_plain_verdict_still_works_and_means_all_points_or_none(
    login_as, instructor, module, question, gateway, pages, ai_on, verdict, covered, score
):
    _, answer, _ = graded_by_ai(login_as, module, question, gateway, True, True, False)
    body = grade(instructor, answer, verdict=verdict)
    assert (body["grade"]["verdict"], body["grade"]["score"], body["score"]) == (
        verdict,
        score,
        score,
    )
    assert [p["covered"] for p in body["grade"]["points"]] == [covered] * 3


def test_lrn13_a_verdict_and_points_that_agree_are_accepted(
    login_as, instructor, module, question, gateway, pages, ai_on
):
    _, answer, _ = graded_by_ai(login_as, module, question, gateway, False, False, False)
    body = grade(instructor, answer, verdict="incorrect", points=[True, False, False])
    assert body["grade"]["score"] == 0.3333


@pytest.mark.parametrize(
    "body",
    [
        {},  # neither a verdict nor points
        {"comment": "Tikai komentārs."},
        {"verdict": "correct", "points": [True, True, False]},  # they disagree
        {"verdict": "incorrect", "points": [True, True, True]},
        {"points": [True, True]},  # one judgement per expected point
        {"points": [True, True, True, True]},
        {"points": []},
        {"points": [1, 0, 1]},  # booleans only
    ],
)
def test_lrn13_a_human_grade_that_does_not_fit_the_question_is_refused_and_changes_nothing(
    login_as, instructor, module, question, gateway, pages, ai_on, body
):
    learner, answer, result = graded_by_ai(login_as, module, question, gateway, True, False, False)
    grade(instructor, answer, expect=422, **body)
    after = learner.get(f"/v1/test-attempts/{result['attempt_id']}").json()["result"]
    assert after["answers"][0]["grade"]["evaluated_by"] == "ai"
    assert after["score"] == 0.3333


def test_lrn13_points_judge_a_written_answer_only(login_as, instructor, owner, module):
    choice = approved_question(instructor, owner, module)
    answers, _ = take(login_as("learner1"), module, {choice["id"]: ["b"]})
    grade(instructor, answers[choice["id"]], expect=422, points=[True])
    body = grade(instructor, answers[choice["id"]], verdict="correct")
    assert (body["grade"]["score"], body["grade"]["points"], body["score"]) == (1, [], 1)


def test_prn08_no_weight_and_no_point_reaches_the_learner_before_submit(
    login_as, instructor, owner, module
):
    asked = approved_question(instructor, owner, module, three_point_body(module, (3, 1, 1)))
    learner = login_as("learner1")
    attempt = start(learner, module)
    raw = learner.get(f"/v1/test-attempts/{attempt['id']}").text
    assert "weight" not in raw and THREE[0] not in raw and asked["id"] in raw


# --- the migration ---------------------------------------------------------------------------

OLD_ROWS = """
INSERT INTO core.learning_test_attempts
    (id, test_id, module_id, learner_id, number, state, pass_mark_percent, status, total, correct,
     score_percent, passed, submitted_at)
VALUES
    ('{final}', '{test}', '{module}', '{learner}', 90, 'submitted', 80, 'final', 3, 2, 67, false,
     now()),
    ('{waiting}', '{test}', '{module}', '{learner}', 91, 'submitted', 80, 'awaiting_review', 2, 1,
     NULL, NULL, now());
INSERT INTO core.learning_answers
    (id, attempt_id, question_id, question_version, answer_text, correct, grade_state)
VALUES
    ('{right}', '{final}', '{q1}', 1, 'a', true, 'graded'),
    ('{partly}', '{final}', '{q2}', 1, 'b', false, 'graded'),
    ('{wrong}', '{final}', '{q3}', 1, 'c', false, 'graded'),
    ('{pending}', '{waiting}', '{q1}', 1, 'd', NULL, 'pending'),
    ('{other}', '{waiting}', '{q2}', 1, 'e', true, 'graded');
INSERT INTO core.learning_grades (id, answer_id, verdict, evaluated_by, points, reason, quote,
                                  source_page, generation)
VALUES
    ('{g1}', '{right}', 'correct', 'ai', '[true, true]', 'r', 'q', 2, '{{}}'),
    ('{g2}', '{partly}', 'incorrect', 'ai', '[true, false]', 'r', 'q', 2, '{{}}'),
    ('{g3}', '{wrong}', 'incorrect', 'rule', NULL, NULL, NULL, NULL, NULL),
    ('{g4}', '{other}', 'correct', 'rule', NULL, NULL, NULL, NULL, NULL);
"""


def test_lrn14_grades_stored_before_partial_credit_read_as_all_or_none(pg, core_engine, module):
    """The migration back-fills every stored score from its verdict: 1 or 0, never a share. An
    old AI grade that covered one point of two stays a zero, as the learner was told then."""
    url = pg.url_for("core_owner")
    config = alembic_config(url)
    ids = {
        name: f"00000000-0000-4000-8000-0000000002{n:02d}"
        for n, name in enumerate(
            "final waiting right partly wrong pending other q1 q2 q3 g1 g2 g3 g4".split()
        )
    }
    scores = {}
    try:
        command.downgrade(config, "drop_lesson_model")
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(
                OLD_ROWS.format(
                    test=module["test_id"], module=module["id"], learner=ID["learner1"], **ids
                )
            )
        command.upgrade(config, "head")
        with psycopg.connect(url, autocommit=True) as conn:
            for table in ("learning_answers", "learning_grades", "learning_test_attempts"):
                found = conn.execute(
                    f"SELECT id::text, score FROM core.{table} WHERE id::text = ANY(%s)",
                    (list(ids.values()),),
                ).fetchall()
                scores |= {key: None if value is None else float(value) for key, value in found}
    finally:
        command.upgrade(config, "head")
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(
                "DELETE FROM core.learning_test_attempts WHERE id::text = ANY(%s)",
                ([ids["final"], ids["waiting"]],),
            )
    by_name = {name: scores[ids[name]] for name in ids if ids[name] in scores}
    assert by_name == {
        "right": 1.0,
        "partly": 0.0,
        "wrong": 0.0,
        "pending": None,
        "other": 1.0,
        "g1": 1.0,
        "g2": 0.0,
        "g3": 0.0,
        "g4": 1.0,
        "final": 2.0,
        "waiting": None,
    }
