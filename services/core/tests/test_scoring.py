"""LRN-09: a test score is a whole percent."""

from decimal import Decimal

from app.scoring import percent, point_score


def test_lrn09_scores_are_whole_percents_with_halves_rounded_up():
    assert [percent(c, t) for c, t in [(2, 3), (1, 3), (7, 8), (4, 5), (0, 4), (3, 3)]] == [
        67,
        33,
        88,
        80,
        0,
        100,
    ]


def test_lrn09_a_test_with_no_question_scores_zero():
    assert percent(0, 0) == 0


def test_lrn14_a_written_answer_scores_covered_weight_over_total_weight():
    three = [{"lv": "a"}, {"lv": "b"}, {"lv": "c"}]
    assert point_score(three, [True, True, False]) == Decimal("0.6667")
    assert point_score(three, [True, True, True]) == Decimal(1)
    assert point_score(three, [False, False, False]) == Decimal(0)
    weighted = [{"lv": "a", "weight": 3}, {"lv": "b"}, {"lv": "c", "weight": 1}]
    assert point_score(weighted, [True, False, False]) == Decimal("0.6")


def test_lrn09_the_percent_follows_a_fractional_score():
    assert percent(Decimal("3.6667"), 4) == 92
    assert percent(Decimal("0.6667"), 1) == 67
    assert percent(Decimal("0.5"), 100) == 1  # halves round up
