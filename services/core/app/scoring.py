"""The scoring rules of a test (LRN-09, LRN-14, #233). No other module holds them.

An answer scores from 0 to 1. A choice answer scores 1 or 0. A written answer scores the weight
of the expected points it covers over the total weight, to four decimals. An attempt scores the
sum of its answers' scores, and its percent is that sum over the number of questions.
"""

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

FULL = Decimal(1)
NONE = Decimal(0)
_FOUR_DECIMALS = Decimal("0.0001")


def percent(score: int | Decimal, total: int) -> int:
    """The score as a whole percent of `total`, halves rounded up (2 of 3 is 67)."""
    if not total:
        return 0
    return int((Decimal(score) * 100 / total).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def point_weight(point: dict[str, Any]) -> int:
    """A point written before weights existed counts 1."""
    return int(point.get("weight") or 1)


def point_score(expected_points: Sequence[dict[str, Any]], covered: Sequence[bool]) -> Decimal:
    """Covered weight over total weight, to four decimals. `covered` holds one judgement per
    expected point, in order. It is 1 exactly when every point is covered."""
    weights = [point_weight(point) for point in expected_points]
    total = sum(weights)
    if not total:
        return NONE
    hit = sum(weight for weight, yes in zip(weights, covered, strict=True) if yes)
    return (Decimal(hit) / Decimal(total)).quantize(_FOUR_DECIMALS, rounding=ROUND_HALF_UP)


def all_or_none(right: bool) -> Decimal:
    return FULL if right else NONE
