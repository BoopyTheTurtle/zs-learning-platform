"""LRN-09: a test score is a whole percent."""

from app.scoring import percent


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
