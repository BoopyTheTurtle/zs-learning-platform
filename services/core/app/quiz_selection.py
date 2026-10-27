"""Which questions a test holds (LRN-09). Pure functions: the caller supplies the randomness.

First attempt: every critical question, then random others up to the test size.
Retry (rule R2): every critical question the learner missed comes back, even when that makes the
retry larger than the configured size. The remaining places go to new questions first, those
that share a topic or objective with the missed ones before the rest, critical ones before
non-critical. When fewer new questions exist than places, seen ones fill the gap, missed ones
first, and `pool_too_small` says so.
"""

import random
from dataclasses import dataclass
from typing import Any

Question = dict[str, Any]


def choose_first(pool: list[Question], size: int, rng: random.Random) -> list[Question]:
    critical = [q for q in pool if q["critical"]]
    others = [q for q in pool if not q["critical"]]
    rng.shuffle(others)
    chosen = critical + others[: max(0, size - len(critical))]
    rng.shuffle(chosen)
    return chosen


@dataclass(frozen=True)
class RetryPick:
    questions: list[Question]
    new_questions: int  # how many of `questions` the learner has not seen
    requested: int  # the retry size: the configured size, or more for missed critical questions
    pool_too_small: bool  # fewer new questions exist than places left after the critical ones


def choose_retry(
    pool: list[Question],
    seen_ids: set[str],
    missed: list[Question],
    count: int,
    rng: random.Random,
) -> RetryPick:
    by_id = {q["id"]: q for q in pool}
    missed_critical = [q["id"] for q in missed if q["critical"]]
    forced = [by_id[i] for i in missed_critical if i in by_id]  # a retired one cannot return
    forced_ids = {q["id"] for q in forced}
    requested = max(count, len(missed_critical))
    places = requested - len(forced)

    missed_topics = {t for q in missed for t in q["topics"]}
    missed_objectives = {q["objective"] for q in missed}

    def relevance(q: Question) -> tuple[bool, bool]:
        related = bool(missed_topics & set(q["topics"])) or q["objective"] in missed_objectives
        return related, bool(q["critical"])

    unseen = [q for q in pool if q["id"] not in seen_ids and q["id"] not in forced_ids]
    rng.shuffle(unseen)
    unseen.sort(key=relevance, reverse=True)  # stable: ties keep the shuffled order
    picked = unseen[:places]
    new_questions = len(picked)

    if len(picked) < places:
        missed_ids = {q["id"] for q in missed}
        seen = [q for q in pool if q["id"] in seen_ids and q["id"] not in forced_ids]
        rng.shuffle(seen)
        seen.sort(key=lambda q: q["id"] in missed_ids, reverse=True)
        picked += seen[: places - len(picked)]

    questions = forced + picked
    rng.shuffle(questions)
    return RetryPick(
        questions=questions,
        new_questions=new_questions,
        requested=requested,
        pool_too_small=len(unseen) < places,
    )
