"""Which test and practice answers count, and what they say per topic (ANA-07, LRN-03).

The group dashboard and the recommendations read the database courses through this module
(ADR-0015, #171), so the counting rules of the contract sit in one place:
- An answer counts once its attempt is submitted, and by its current grade: a human grade that
  replaces an AI grade moves the count.
- A question left unanswered is stored as a wrong answer at submit, so it counts as wrong.
- An answer that waits for a human grade counts as neither right nor wrong.
- A practice answer (#225) counts for the weak-topic rule R7 and nowhere on the dashboard: its
  `answers`, `misses`, `most_missed`, and `last_answer_at` read graded tests only. A practice
  question left without an answer stores no answer, so it counts nowhere.
- An answer counts for the module its question belongs to, also when a final test asked it.
- Only answers in the courses the caller names count. The caller sets the scope (SEC-19) and
  takes the courses from `published_courses`.
- A topic is one entry of `topics` on the question version the learner answered: the attempt's
  snapshot, never today's question. A blank topic has no title to show and is left out.

Rule R7 (LRN-03): a topic is weak for a learner once they answered questions on it wrongly
`threshold` times (`CORE_WEAK_TOPIC_MISSES`). Nothing here writes.
"""

import datetime as dt
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, Subquery, func, select, true

from app.attempts_service import localized
from app.course_tables import learning_course_groups, learning_courses, learning_modules
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_final_tests,
    learning_questions,
    learning_test_attempts,
)

A, T, S = learning_answers, learning_test_attempts, learning_attempt_questions
M, Q = learning_modules, learning_questions


def published_courses(conn: Connection, group_ids: list[str]) -> list[Row]:
    """The published courses assigned to any of the groups, by Latvian title, then by ID."""
    assigned = select(learning_course_groups.c.course_id).where(
        learning_course_groups.c.group_id.in_(group_ids)
    )
    return list(
        conn.execute(
            select(learning_courses)
            .where(learning_courses.c.status == "published", learning_courses.c.id.in_(assigned))
            .order_by(learning_courses.c.title["lv"].astext, learning_courses.c.id)
        )
    )


def counted_answers(
    learner_ids: list[str], course_ids: list[UUID], practice: bool = True
) -> Subquery:
    """One row per answer that counts: its learner, question, module, snapshot, and `wrong`.
    `practice=False` leaves practice answers out."""
    graded_tests = () if practice else (T.c.practice_course_id.is_(None),)
    return (
        select(
            T.c.learner_id,
            T.c.submitted_at,
            A.c.question_id,
            A.c.question_version,
            A.c.correct.is_(False).label("wrong"),
            S.c.snapshot,
            Q.c.module_id,
        )
        .select_from(
            A.join(T, T.c.id == A.c.attempt_id)
            .join(S, (S.c.attempt_id == A.c.attempt_id) & (S.c.question_id == A.c.question_id))
            .join(Q, Q.c.id == A.c.question_id)
            .join(M, M.c.id == Q.c.module_id)
        )
        .where(
            T.c.learner_id.in_(learner_ids),
            T.c.state == "submitted",
            A.c.grade_state == "graded",
            M.c.course_id.in_(course_ids),
            *graded_tests,
        )
        .subquery("counted")
    )


def last_submissions(
    conn: Connection, learner_ids: list[str], course_ids: list[UUID]
) -> dict[str, dt.datetime]:
    """When each learner last submitted a module test or a final test in the courses. An
    attempt whose answers all wait for a grade counts here: the learner did submit it."""
    final = learning_final_tests
    rows = conn.execute(
        select(T.c.learner_id, func.max(T.c.submitted_at).label("last"))
        .select_from(
            T.outerjoin(M, M.c.id == T.c.module_id).outerjoin(
                final, final.c.id == T.c.final_test_id
            )
        )
        .where(
            T.c.learner_id.in_(learner_ids),
            T.c.state == "submitted",
            T.c.practice_course_id.is_(None),
            func.coalesce(M.c.course_id, final.c.course_id).in_(course_ids),
        )
        .group_by(T.c.learner_id)
    )
    return {row.learner_id: row.last for row in rows}


@dataclass(frozen=True)
class TopicTally:
    """One learner's answers on one topic."""

    topic: str
    misses: int
    answers: int
    critical_misses: int
    modules: dict[UUID, int]  # module ID -> wrong answers on the topic to that module's questions


def topic_tallies(
    conn: Connection, learner_ids: list[str], course_ids: list[UUID]
) -> dict[str, list[TopicTally]]:
    """Per learner, every topic they have a counted answer on: most misses first, then by
    topic. Learners with no counted answer are absent."""
    c = counted_answers(learner_ids, course_ids)
    tag = func.jsonb_array_elements_text(c.c.snapshot["topics"]).table_valued("value").lateral("t")
    critical = c.c.snapshot["critical"].as_boolean()
    rows = conn.execute(
        select(
            c.c.learner_id,
            tag.c.value.label("topic"),
            c.c.module_id,
            func.count().label("answers"),
            func.count().filter(c.c.wrong).label("misses"),
            func.count().filter(c.c.wrong, critical).label("critical_misses"),
        )
        .select_from(c.join(tag, true()))
        .where(func.btrim(tag.c.value) != "")
        .group_by(c.c.learner_id, tag.c.value, c.c.module_id)
    ).mappings()

    parts: dict[tuple[str, str], list[Any]] = {}
    for r in rows:
        parts.setdefault((r["learner_id"], r["topic"]), []).append(r)
    found: dict[str, list[TopicTally]] = {}
    for (learner_id, topic), pieces in parts.items():
        found.setdefault(learner_id, []).append(
            TopicTally(
                topic=topic,
                misses=sum(p["misses"] for p in pieces),
                answers=sum(p["answers"] for p in pieces),
                critical_misses=sum(p["critical_misses"] for p in pieces),
                modules={p["module_id"]: p["misses"] for p in pieces if p["misses"] > 0},
            )
        )
    for tallies in found.values():
        tallies.sort(key=lambda t: (-t.misses, t.topic))
    return found


def weak(tallies: list[TopicTally], threshold: int) -> list[TopicTally]:
    """Rule R7: the topics missed at least `threshold` times, in the order given."""
    return [t for t in tallies if t.misses >= threshold]


def topic_title(topic: str) -> str:
    """The topic as a reader sees it. Core holds no topic register, so the title is the topic
    as its author wrote it; a later register changes this function only (#76)."""
    return topic


def modules_by_id(conn: Connection, module_ids: list[UUID]) -> dict[UUID, Row]:
    return {m.id: m for m in conn.execute(select(M).where(M.c.id.in_(module_ids)))}


def module_ref(module: Row, lang: str) -> dict[str, str]:
    """`ModuleRef` of the contract: the title in the requested language, or in Latvian."""
    return {
        "id": str(module.id),
        "course_id": str(module.course_id),
        "title": localized(module.title, lang),
    }
