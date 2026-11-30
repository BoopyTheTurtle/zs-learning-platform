"""The score of a test attempt as a whole percent (LRN-09). No other module holds this rule."""


def percent(correct: int, total: int) -> int:
    """The score as a whole percent, halves rounded up (2 of 3 is 67). Integer maths only."""
    return (correct * 200 + total) // (2 * total) if total else 0
