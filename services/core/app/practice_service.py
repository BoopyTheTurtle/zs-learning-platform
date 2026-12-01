"""Practice outside graded tests: the draw and the start of an attempt (LRN-01, LRN-04, #225).

A practice attempt is a row of `learning_test_attempts` with `practice_course_id` set. It
practises one module (`module_id` set) or a whole course. `attempts_service` stores and grades
its answers as any attempt's; it changes no score, pass state, module progress, or attempt limit
(LRN-09), and its answers count for the weak-topic rule and question statistics only.

Selection is a rule and asks no model, so practice works while the AI is off (SCN-06). The draw
takes approved questions only (CNT-03), without repeats, in this order:
1. `weak_topic`: a topic of the question is on the learner's weak list (rule R7);
2. `your_level`: the question is at the learner's level in the course;
3. `stretch`: the question is one level above it (none at level 3);
4. the remaining questions, lowest level first, with the reason `your_level`.
A question with no level counts as level 1. Within a step the order is random. A question the
learner answered right in their previous practice attempt of the same module or course waits
behind all the others, so it returns only when too few others remain. The attempt fixes its
questions and their reasons when it starts.
"""

import random
import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, func, insert, select, text

from app import recommendations, tests_service
from app.attempts_service import practice_level_of
from app.courses_service import modules_of, not_found
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_test_attempts,
)
from app.questions_service import fields_of

LEVELS = (1, 2, 3)
DEFAULT_LEVEL = 1


def learner_level(conn: Connection, learner_id: str, course_id: UUID) -> int:
    """The learner's practice level in the course. Every learner starts at level 1; ticket #226
    stores the level and moves it."""
    return DEFAULT_LEVEL


# --- the draw ------------------------------------------------------------------------------


def _level(question: Row) -> int:
    return practice_level_of({"level": question.level})


def _by_rule(questions: list[Row], weak: set[str], level: int) -> list[tuple[Row, str]]:
    """Every question once, in the order of the rule, each with its reason."""
    shuffled = random.sample(questions, len(questions))
    steps = (
        ("weak_topic", lambda q: bool(weak.intersection(q.topics or []))),
        ("your_level", lambda q: _level(q) == level),
        ("stretch", lambda q: _level(q) == level + 1),
    )
    ordered: list[tuple[Row, str]] = []
    left = shuffled
    for reason, fits in steps:
        ordered += [(q, reason) for q in left if fits(q)]
        left = [q for q in left if not fits(q)]
    return ordered + [(q, "your_level") for q in sorted(left, key=_level)]


def draw(
    pool: list[Row], weak: set[str], level: int, count: int, right_last_time: set[UUID]
) -> list[tuple[Row, str]]:
    """`count` questions of `pool` with their reasons, or all of them when the pool is smaller."""
    fresh = [q for q in pool if q.id not in right_last_time]
    held = [q for q in pool if q.id in right_last_time]
    return (_by_rule(fresh, weak, level) + _by_rule(held, weak, level))[:count]


# --- an attempt ----------------------------------------------------------------------------


def _same_scope(learner_id: str, course_id: UUID, module_id: UUID | None) -> tuple[Any, ...]:
    attempts = learning_test_attempts
    return (
        attempts.c.learner_id == learner_id,
        attempts.c.practice_course_id == course_id,
        attempts.c.module_id.is_(None) if module_id is None else attempts.c.module_id == module_id,
    )


def _right_last_time(conn: Connection, scope: tuple[Any, ...]) -> set[UUID]:
    """The questions answered right in the learner's previous practice attempt of the scope."""
    attempts = learning_test_attempts
    previous = conn.execute(
        select(attempts.c.id)
        .where(*scope, attempts.c.state == "submitted")
        .order_by(attempts.c.number.desc())
        .limit(1)
    ).scalar()
    if previous is None:
        return set()
    return set(
        conn.execute(
            select(learning_answers.c.question_id).where(
                learning_answers.c.attempt_id == previous, learning_answers.c.correct.is_(True)
            )
        ).scalars()
    )


def start_practice(
    conn: Connection,
    learner_id: str,
    course_id: UUID,
    module: Row | None,
    count: int,
    weak_threshold: int,
) -> tuple[Row, bool]:
    """The learner's open practice attempt of the scope (resumed, False) or a new one (True).
    `module` None practises the whole course."""
    attempts = learning_test_attempts
    module_id = None if module is None else module.id
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"practice:{learner_id}:{course_id}"},
    )
    scope = _same_scope(learner_id, course_id, module_id)
    open_attempt = conn.execute(select(attempts).where(*scope, attempts.c.state == "open")).first()
    if open_attempt is not None:
        return open_attempt, False

    modules = [module] if module is not None else modules_of(conn, course_id)
    pool = [q for m in modules for q in tests_service.approved_questions(conn, m.id)]
    if not pool:
        raise not_found()
    drawn = draw(
        pool,
        recommendations.weak_topic_names(conn, learner_id, weak_threshold),
        learner_level(conn, learner_id, course_id),
        count,
        _right_last_time(conn, scope),
    )
    # The number counts the learner's practice attempts in the course; it limits nothing.
    started = conn.execute(
        select(func.count())
        .select_from(attempts)
        .where(attempts.c.learner_id == learner_id, attempts.c.practice_course_id == course_id)
    ).scalar()
    attempt_id = uuid.uuid4()
    conn.execute(
        insert(attempts).values(
            id=attempt_id,
            practice_course_id=course_id,
            module_id=module_id,
            learner_id=learner_id,
            number=started + 1,
        )
    )
    conn.execute(
        insert(learning_attempt_questions),
        [
            {
                "attempt_id": attempt_id,
                "question_id": q.id,
                "position": position,
                "question_version": q.version,
                "snapshot": fields_of(q),
                "reason": reason,
            }
            for position, (q, reason) in enumerate(drawn, start=1)
        ],
    )
    return conn.execute(select(attempts).where(attempts.c.id == attempt_id)).one(), True
