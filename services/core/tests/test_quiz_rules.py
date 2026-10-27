"""LRN-09, LRN-06: rules R1 and R2, grading, and question selection as pure functions."""

import random

import pytest

from app import quiz_grading, quiz_selection
from app.config import Settings
from app.content_repo import lesson_sort_key
from app.quiz_rules import Outcome, QuizRules, evaluate

RULES = QuizRules(pass_mark_percent=80, critical_must_pass=True, retry_questions=3, test_size=6)


def outcomes(right: int = 0, wrong: int = 0, critical_wrong: int = 0, critical_right: int = 0):
    return (
        [Outcome(True, False)] * right
        + [Outcome(False, False)] * wrong
        + [Outcome(False, True)] * critical_wrong
        + [Outcome(True, True)] * critical_right
    )


def test_rules_come_from_settings_not_constants():
    rules = QuizRules.from_settings(Settings(quiz_pass_mark_percent=70, quiz_retry_questions=5))
    assert (rules.pass_mark_percent, rules.retry_questions) == (70, 5)
    assert QuizRules.from_settings(Settings()).pass_mark_percent == 80  # R1 default


def test_r1_passes_at_exactly_80_percent():
    verdict = evaluate(outcomes(right=4, wrong=1), RULES)
    assert verdict.passed and verdict.score_percent == 80


def test_r1_fails_just_below_80_percent():
    verdict = evaluate(outcomes(right=7, wrong=2), RULES)  # 77.7 percent
    assert not verdict.passed and verdict.score_percent == 77


def test_r1_critical_question_wrong_fails_despite_a_high_score():
    verdict = evaluate(outcomes(right=7, wrong=1, critical_right=1, critical_wrong=1), RULES)
    assert verdict.score_percent == 80
    assert verdict.critical_missed == 1
    assert not verdict.passed


def test_r1_all_critical_right_and_80_percent_passes():
    verdict = evaluate(outcomes(right=3, wrong=1, critical_right=1), RULES)
    assert verdict.passed and verdict.critical_total == 1


def test_critical_rule_is_configuration():
    lenient = QuizRules(80, False, 3, 6)
    assert evaluate(outcomes(right=7, wrong=1, critical_right=1, critical_wrong=1), lenient).passed


def test_pass_mark_is_configuration():
    strict = QuizRules(100, True, 3, 6)
    assert not evaluate(outcomes(right=4, wrong=1), strict).passed
    assert evaluate(outcomes(right=5), strict).passed


def test_an_empty_attempt_never_passes():
    assert not evaluate([], RULES).passed


def test_three_retry_questions_need_all_three_right_at_80_percent():
    assert evaluate(outcomes(right=3), RULES).passed
    assert not evaluate(outcomes(right=2, wrong=1), RULES).passed


# --- grading ---------------------------------------------------------------------------------


def question(kind, answer, options=(), image=None):
    return {
        "type": kind,
        "answer": answer,
        "options": [{"id": i, "text": {"lv": i, "en": i}} for i in options],
        "image": image,
    }


def tap_question():
    q = question("tap_on_picture", {"zone": "left"}, ("left", "right"), "images/p.svg")
    for option in q["options"]:
        option["area"] = {"x": 0, "y": 0, "w": 10, "h": 10}
    return q


GRADING = [
    (question("single_choice", {"option": "a"}, ("a", "b")), {"option": "a"}, {"option": "b"}),
    (question("true_false", {"value": True}), {"value": True}, {"value": False}),
    (
        question("order", {"order": ["a", "b", "c"]}, ("a", "b", "c")),
        {"order": ["a", "b", "c"]},
        {"order": ["c", "b", "a"]},
    ),
    (tap_question(), {"zone": "left"}, {"zone": "right"}),
]


@pytest.mark.parametrize(("q", "right", "wrong"), GRADING, ids=lambda x: str(x)[:20])
def test_each_question_type_is_graded_on_the_server(q, right, wrong):
    assert quiz_grading.is_correct(q, quiz_grading.parse_answer(q, right)) is True
    assert quiz_grading.is_correct(q, quiz_grading.parse_answer(q, wrong)) is False


@pytest.mark.parametrize(
    ("q", "bad"),
    [
        (GRADING[0][0], {"option": "zzz"}),
        (GRADING[0][0], {"value": True}),
        (GRADING[0][0], "a"),
        (GRADING[1][0], {"value": "true"}),
        (GRADING[1][0], {"value": 1}),
        (GRADING[2][0], {"order": ["a", "b"]}),
        (GRADING[2][0], {"order": ["a", "a", "b"]}),
        (GRADING[3][0], {"zone": "middle"}),
        (GRADING[3][0], {"zone": "left", "extra": 1}),
    ],
)
def test_answers_of_the_wrong_shape_are_refused(q, bad):
    with pytest.raises(quiz_grading.AnswerError):
        quiz_grading.parse_answer(q, bad)


def test_types_the_test_cannot_serve_are_not_servable():
    assert not quiz_grading.is_servable(question("multiple_choice", {"options": ["a"]}, ("a", "b")))
    bare_tap = question("tap_on_picture", {"zone": "x"}, (), "images/p.svg")
    assert not quiz_grading.is_servable(bare_tap)
    assert quiz_grading.is_servable(tap_question())


# --- selection -------------------------------------------------------------------------------


def pool_of(n, critical=()):
    return [
        {
            "id": f"q-{i}",
            "topics": [f"t{i}"],
            "objective": f"ELO-{i:02d}",
            "critical": i in critical,
        }
        for i in range(1, n + 1)
    ]


def test_first_attempt_holds_every_critical_question():
    pool = pool_of(10, critical={2, 9})
    for seed in range(20):
        chosen = quiz_selection.choose_first(pool, 4, random.Random(seed))
        assert len(chosen) == 4
        assert {"q-2", "q-9"} <= {q["id"] for q in chosen}


def test_first_attempt_keeps_all_critical_questions_past_the_test_size():
    pool = pool_of(6, critical={1, 2, 3})
    assert len(quiz_selection.choose_first(pool, 2, random.Random(1))) == 3


def test_retry_prefers_new_questions():
    pool = pool_of(10)
    seen = {"q-1", "q-2", "q-3", "q-4"}
    pick = quiz_selection.choose_retry(pool, seen, [pool[0]], 3, random.Random(3))
    assert len(pick.questions) == 3
    assert not {q["id"] for q in pick.questions} & seen
    assert (pick.new_questions, pick.pool_too_small) == (3, False)


def test_retry_prefers_questions_on_the_missed_topic():
    pool = pool_of(10)
    pool[7]["topics"] = ["t1"]  # q-8 shares a topic with the missed q-1
    pick = quiz_selection.choose_retry(pool, {"q-1"}, [pool[0]], 1, random.Random(5))
    assert [q["id"] for q in pick.questions] == ["q-8"]


def test_retry_says_so_when_the_pool_is_too_small():
    pool = pool_of(4)
    seen = {"q-1", "q-2", "q-3"}
    pick = quiz_selection.choose_retry(pool, seen, [pool[1]], 3, random.Random(0))
    ids = [q["id"] for q in pick.questions]
    assert "q-4" in ids and "q-2" in ids  # the new one, then the missed one
    assert len(ids) == 3
    assert (pick.new_questions, pick.requested, pick.pool_too_small) == (1, 3, True)


def test_retry_with_a_tiny_pool_returns_what_exists():
    pool = pool_of(2)
    pick = quiz_selection.choose_retry(pool, {"q-1", "q-2"}, [pool[0]], 3, random.Random(0))
    assert len(pick.questions) == 2 and pick.pool_too_small and pick.new_questions == 0


def test_lessons_sort_by_number_not_text():
    ids = ["1.10", "1.2", "1.4", "2.1"]
    assert sorted(ids, key=lesson_sort_key) == ["1.2", "1.4", "1.10", "2.1"]
