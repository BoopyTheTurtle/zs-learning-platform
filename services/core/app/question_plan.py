"""The plan of one drafting run: how many questions, at which levels, from which pages (#240).

Pure functions, no database and no model. `question_drafting` asks the model once per page
group and files what passes the validator. A deck over the prompt budget becomes several groups,
and every page with text goes to exactly one group, so no page is cut for length (CNT-03, AUT-04).
"""

from dataclasses import dataclass

from app.deck_client import Deck, DeckChunk

LEVELS = (1, 2, 3)
SEED_TARGET_STEP = {"similar": 0, "harder": 1, "easier": -1}


@dataclass(frozen=True)
class Slot:
    """One question to ask for."""

    free_text: bool
    level: int


@dataclass(frozen=True)
class Group:
    """The pages of one model call and the deck text that covers them."""

    first: int
    last: int
    deck: Deck


def seed_target_level(level: int | None, direction: str) -> int:
    """The level a seeded run asks for. A seed without a level counts as level 1."""
    return min(3, max(1, (level or 1) + SEED_TARGET_STEP[direction]))


def slots(count: int, free_text: int, levels: list[int], *, free: bool | None = None) -> list[Slot]:
    """`count` slots spread evenly over `levels`, lowest first when `count` does not divide.

    The levels alternate, so any share of the slots holds a mix. The last `free_text` slots are
    free-text questions. With `free` set, every slot has that kind (a seeded run).
    """
    ordered = sorted(levels)
    base, extra = divmod(count, len(ordered))
    left = {level: base + (1 if i < extra else 0) for i, level in enumerate(ordered)}
    levels_in_order: list[int] = []
    while any(left.values()):
        for level in ordered:
            if left[level]:
                levels_in_order.append(level)
                left[level] -= 1
    first_free = count - free_text
    return [
        Slot(free if free is not None else i >= first_free, level)
        for i, level in enumerate(levels_in_order)
    ]


def share(all_slots: list[Slot], part: int, parts: int) -> list[Slot]:
    """The slots of model call `part` of `parts`.

    The slots are dealt out in turn, with a shift after each round, so every call gets a mix of
    levels and kinds even when the number of levels equals the number of calls.
    """
    return [slot for i, slot in enumerate(all_slots) if (i + i // parts) % parts == part]


def _clip(chunk: DeckChunk, first: int, last: int) -> tuple[int, int]:
    return max(chunk.page_start, first), min(chunk.page_end, last)


def groups(deck: Deck, first: int, last: int, max_chars: int) -> tuple[list[Group], list[int]]:
    """The page groups of a run and the requested pages that hold no text.

    A group is a run of neighbouring chunks whose text fits `max_chars`; a chunk longer than
    that stands alone, whole. Groups never overlap, and a page without text ends a group, so
    `groups` plus the returned pages cover `first` to `last` exactly.
    """
    chunks = sorted(
        (c for c in deck.chunks if c.page_end >= first and c.page_start <= last),
        key=lambda c: (c.page_start, c.page_end),
    )
    covered: set[int] = set()
    runs: list[list[DeckChunk]] = []
    spans: list[list[int]] = []
    used = 0
    for chunk in chunks:
        start, end = _clip(chunk, first, last)
        covered.update(range(start, end + 1))
        size = len(chunk.text.strip()) + 20
        if spans and end <= spans[-1][1]:
            runs[-1].append(chunk)  # inside pages already grouped: its text rides along
            used += size
        elif spans and start <= spans[-1][1] + 1 and used + size <= max_chars:
            runs[-1].append(chunk)
            spans[-1][1] = end
            used += size
        else:
            runs.append([chunk])
            spans.append([max(start, spans[-1][1] + 1) if spans else start, end])
            used = size
    found = [
        Group(a, b, Deck(deck.classification, run)) for run, (a, b) in zip(runs, spans, strict=True)
    ]
    return found, [p for p in range(first, last + 1) if p not in covered]
