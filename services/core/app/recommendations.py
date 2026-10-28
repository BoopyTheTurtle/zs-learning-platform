"""Weak topics (rule R7) and the two recommendation outputs built from them (LRN-03, LRN-04).

A topic joins a learner's weak list once they have answered questions tagged with it wrongly
`threshold` times (spec 7: "missed twice or more"; `CORE_WEAK_TOPIC_MISSES`). Every wrong answer in
a submitted attempt counts, a question left unanswered included. The list reads the stored
answers, so it is current the moment an attempt is submitted.

Two outputs come from one list and stay separate (LRN-04): a suggestion for the learner and a flag
for the instructor. Both are data only. Nothing here writes, and nothing changes a learning
path: the third output, automatic sequence change, does not ship.
"""

import datetime as dt
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, func, select, true

from app import content_repo
from app import content_tables as T
from app.quiz_tables import quiz_answers as A
from app.quiz_tables import quiz_attempts as Q


@dataclass(frozen=True)
class WeakTopic:
    topic: str
    misses: int
    answers: int
    critical_misses: int
    lessons: dict[str, int]  # lesson ID -> wrong answers on this topic in that lesson


def weak_topics(
    conn: Connection, learner_ids: list[str], threshold: int
) -> dict[str, list[WeakTopic]]:
    """Each learner's weak list, most misses first. Learners with none are absent."""
    if not learner_ids:
        return {}
    tag = func.jsonb_array_elements_text(T.questions.c.topics).table_valued("value").lateral("tag")
    wrong = A.c.is_correct.is_(False)
    rows = conn.execute(
        select(
            A.c.learner_id,
            tag.c.value.label("topic"),
            A.c.lesson_id,
            func.count().label("answers"),
            func.count().filter(wrong).label("misses"),
            func.count().filter(wrong, T.questions.c.critical).label("critical_misses"),
        )
        .select_from(
            A.join(Q, Q.c.id == A.c.attempt_id)
            .join(
                T.questions,
                (T.questions.c.id == A.c.question_id)
                & (T.questions.c.version == A.c.question_version),
            )
            .join(tag, true())
        )
        .where(A.c.learner_id.in_(learner_ids), Q.c.submitted_at.is_not(None))
        .group_by(A.c.learner_id, tag.c.value, A.c.lesson_id)
    ).mappings()

    parts: dict[tuple[str, str], list[Any]] = {}
    for r in rows:
        parts.setdefault((r["learner_id"], r["topic"]), []).append(r)
    found: dict[str, list[WeakTopic]] = {}
    for (learner_id, topic), pieces in parts.items():
        misses = sum(p["misses"] for p in pieces)
        if misses < threshold:
            continue
        found.setdefault(learner_id, []).append(
            WeakTopic(
                topic=topic,
                misses=misses,
                answers=sum(p["answers"] for p in pieces),
                critical_misses=sum(p["critical_misses"] for p in pieces),
                lessons={p["lesson_id"]: p["misses"] for p in pieces if p["misses"] > 0},
            )
        )
    for topics in found.values():
        topics.sort(key=lambda w: (-w.misses, w.topic))
    return found


def _titles(conn: Connection, lang: str) -> dict[str, str]:
    return {x["id"]: x["title"][lang] for x in content_repo.served_lessons(conn)}


def _lesson_refs(lesson_ids: list[str], titles: dict[str, str]) -> list[dict[str, str]]:
    """Lessons a learner can still open, in lesson order; a retired lesson drops out."""
    ordered = sorted((i for i in lesson_ids if i in titles), key=content_repo.lesson_sort_key)
    return [{"id": i, "title": titles[i]} for i in ordered]


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def for_learner(conn: Connection, learner_id: str, threshold: int, lang: str) -> dict[str, Any]:
    """Output 1: what the learner may do about their weak topics. A suggestion only."""
    titles = _titles(conn, lang)
    weak = weak_topics(conn, [learner_id], threshold).get(learner_id, [])
    per_lesson: dict[str, int] = {}
    for w in weak:
        for lesson_id, misses in w.lessons.items():
            per_lesson[lesson_id] = per_lesson.get(lesson_id, 0) + misses
    by_misses = sorted(per_lesson, key=lambda i: (-per_lesson[i], content_repo.lesson_sort_key(i)))
    return {
        "audience": "learner",
        "effect": "suggestion_only",
        "learner_id": learner_id,
        "generated_at": _now(),
        "threshold": threshold,
        "weak_topics": [
            {
                "topic": w.topic,
                "misses": w.misses,
                "answers": w.answers,
                "lessons": _lesson_refs(list(w.lessons), titles),
            }
            for w in weak
        ],
        "review_lessons": [{"id": i, "title": titles[i]} for i in by_misses if i in titles],
        "automatic_sequence_change": "off",
    }


def for_instructor(conn: Connection, learner_id: str, threshold: int, lang: str) -> dict[str, Any]:
    """Output 2: a flag for the instructor, who decides. It carries what a decision needs."""
    titles = _titles(conn, lang)
    weak = weak_topics(conn, [learner_id], threshold).get(learner_id, [])
    return {
        "audience": "instructor",
        "effect": "flag_for_review",
        "learner_id": learner_id,
        "generated_at": _now(),
        "threshold": threshold,
        "flags": [
            {
                "kind": "weak_topic",
                "topic": w.topic,
                "misses": w.misses,
                "answers": w.answers,
                "critical_misses": w.critical_misses,
                "lessons": _lesson_refs(list(w.lessons), titles),
            }
            for w in weak
        ],
        "automatic_sequence_change": "off",
    }
