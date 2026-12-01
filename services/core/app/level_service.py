"""The learner's practice level: the rule, the learner's own choice, and the instructor (#226).

One level, 1 to 3, per learner and course; 1 until something sets it (LRN-01, LRN-05). It
steers practice only: which questions a practice attempt draws. Nothing here touches a graded
test, a sequence, access, or an assessment (PRN-07).

The level in force is the instructor's value while one stands, else the higher of the learner's
own level and the highest floor among the learner's groups in the course.

The rule moves the own level. It reads the learner's graded practice answers in the course, in
the order given, since the learner last set the level or an instructor last cleared a value (the
base). Only answers to questions at the level then in force count: `up_run` right answers in a
row raise the level by one, `down_run` wrong answers in a row lower it by one, never above 3,
below 1, or under the floor. An answer that awaits a grade belongs to no run and breaks none;
once graded it counts at the place it was given. An assisted answer, one given after hint step 3
(#227), belongs to no run and breaks none either. The rule is a replay of that history, so it has
no counter to drift: `current` runs it and stores the level when it moved. While an instructor's
value stands the rule does not run, and the answers given meanwhile never count.

An instructor's change writes an audit event (`level.set`, `level.clear`, `level.floor`); a
learner's own change writes none.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app import audit
from app.attempts_service import EXPLANATION_HINT, practice_level_of
from app.course_tables import learning_course_groups
from app.errors import DomainError
from app.level_tables import learning_group_level_floors, learning_practice_levels
from app.models import memberships
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_test_attempts,
)

LOWEST, HIGHEST = 1, 3


@dataclass(frozen=True)
class Runs:
    """The rule's settings: how many answers in a row move the level."""

    up: int
    down: int


def _lock(conn: Connection, learner_id: str, course_id: UUID) -> None:
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"level:{learner_id}:{course_id}"},
    )


def _row(conn: Connection, learner_id: str, course_id: UUID) -> Row | None:
    levels = learning_practice_levels
    return conn.execute(
        select(levels).where(levels.c.learner_id == learner_id, levels.c.course_id == course_id)
    ).first()


def _store(conn: Connection, learner_id: str, course_id: UUID, **values: Any) -> None:
    values["updated_at"] = func.now()
    conn.execute(
        pg_insert(learning_practice_levels)
        .values(learner_id=learner_id, course_id=course_id, **values)
        .on_conflict_do_update(index_elements=["learner_id", "course_id"], set_=values)
    )


def _floor(conn: Connection, learner_id: str, course_id: UUID) -> Row | None:
    """The highest floor among the learner's groups that have the course."""
    floors = learning_group_level_floors
    return conn.execute(
        select(floors.c.level, floors.c.set_at)
        .join(
            learning_course_groups,
            (learning_course_groups.c.group_id == floors.c.group_id)
            & (learning_course_groups.c.course_id == floors.c.course_id),
        )
        .join(memberships, memberships.c.group_id == floors.c.group_id)
        .where(
            floors.c.course_id == course_id,
            memberships.c.user_id == learner_id,
            memberships.c.member_role == "learner",
        )
        .order_by(floors.c.level.desc(), floors.c.set_at.desc())
        .limit(1)
    ).first()


# --- the rule ------------------------------------------------------------------------------


def replay(answers: list[tuple[int, bool]], base: int, floor: int | None, runs: Runs) -> int:
    """The own level after `answers`, each a question level and whether the answer was right,
    starting from `base`."""
    lowest = max(LOWEST, floor or LOWEST)
    level, right, wrong = base, 0, 0
    for question_level, correct in answers:
        in_force = max(level, lowest)
        if question_level != in_force:
            continue
        right, wrong = (right + 1, 0) if correct else (0, wrong + 1)
        if right >= runs.up:
            level, right = min(HIGHEST, in_force + 1), 0
        elif wrong >= runs.down:
            level, wrong = max(lowest, in_force - 1), 0
    return level


def _answers_since(conn: Connection, learner_id: str, course_id: UUID, since: Any) -> list[Any]:
    """The learner's graded practice answers in the course after `since`, in the order given."""
    a, t, s = learning_answers, learning_test_attempts, learning_attempt_questions
    query = (
        select(s.c.snapshot["level"].as_integer().label("level"), a.c.correct)
        .select_from(
            a.join(t, t.c.id == a.c.attempt_id).join(
                s, (s.c.attempt_id == a.c.attempt_id) & (s.c.question_id == a.c.question_id)
            )
        )
        .where(
            t.c.learner_id == learner_id,
            t.c.practice_course_id == course_id,
            a.c.grade_state == "graded",
            # An assisted answer counts in no run (#227).
            ~s.c.hints_used.contains([EXPLANATION_HINT]),
        )
        .order_by(a.c.created_at, t.c.number, s.c.position)
    )
    if since is not None:
        query = query.where(a.c.created_at > since)
    return list(conn.execute(query))


def current(conn: Connection, learner_id: str, course_id: UUID, runs: Runs) -> int:
    """The level in force, after the rule has read every answer given so far."""
    _lock(conn, learner_id, course_id)
    row = _row(conn, learner_id, course_id)
    if row is not None and row.instructor_level is not None:
        return row.instructor_level
    floor = _floor(conn, learner_id, course_id)
    floor_level = floor.level if floor else None
    base = row.base_level if row else LOWEST
    answers = [
        (practice_level_of({"level": r.level}), bool(r.correct))
        for r in _answers_since(conn, learner_id, course_id, row.base_set_at if row else None)
    ]
    own = replay(answers, base, floor_level, runs)
    if own != (row.own_level if row else LOWEST):
        _store(conn, learner_id, course_id, own_level=own, own_source="rule")
    return max(own, floor_level or LOWEST)


# --- the level as the API shows it ---------------------------------------------------------


def level_json(conn: Connection, learner_id: str, course_id: UUID, runs: Runs) -> dict[str, Any]:
    """`LearnerLevel`: the level in force and where it comes from."""
    level = current(conn, learner_id, course_id, runs)
    row = _row(conn, learner_id, course_id)
    floor = _floor(conn, learner_id, course_id)
    own = row.own_level if row else LOWEST
    locked = row is not None and row.instructor_level is not None
    if locked:
        source, changed = "instructor", row.updated_at
    elif floor is not None and floor.level > own:
        source, changed = "group_floor", floor.set_at
    else:
        source = row.own_source if row else "default"
        changed = row.updated_at if row and source != "default" else None
    return {
        "course_id": str(course_id),
        "learner_id": learner_id,
        "level": level,
        "source": source,
        "own_level": own,
        "instructor_level": row.instructor_level if row else None,
        "instructor_set_by": row.instructor_set_by if row else None,
        "group_floor": floor.level if floor else None,
        "locked": locked,
        "updated_at": changed.isoformat() if changed else None,
    }


# --- who sets it ---------------------------------------------------------------------------


def set_own(conn: Connection, learner_id: str, course_id: UUID, level: int) -> None:
    """The learner sets their own level; the rule moves it from there. No audit event."""
    _lock(conn, learner_id, course_id)
    row = _row(conn, learner_id, course_id)
    if row is not None and row.instructor_level is not None:
        raise DomainError(409, "level_locked", "an instructor set this level")
    floor = _floor(conn, learner_id, course_id)
    if floor is not None and level < floor.level:
        raise DomainError(409, "below_floor", "the level is below the floor of the group")
    _store(
        conn,
        learner_id,
        course_id,
        own_level=level,
        own_source="learner",
        base_level=level,
        base_set_at=func.now(),
    )


def set_by_instructor(
    conn: Connection, instructor_id: str, learner_id: str, course_id: UUID, level: int
) -> None:
    """An instructor's value: it is the level until an instructor clears it (audited)."""
    _lock(conn, learner_id, course_id)
    row = _row(conn, learner_id, course_id)
    before = row.instructor_level if row else None
    _store(conn, learner_id, course_id, instructor_level=level, instructor_set_by=instructor_id)
    audit.append(
        conn,
        instructor_id,
        "level.set",
        learner_id,
        {"course_id": str(course_id), "from": before, "to": level},
    )


def clear_by_instructor(
    conn: Connection, instructor_id: str, learner_id: str, course_id: UUID
) -> None:
    """Remove the instructor's value. The own level stands as it was, and the rule starts a
    new run from it: answers given under the instructor's value never count."""
    _lock(conn, learner_id, course_id)
    row = _row(conn, learner_id, course_id)
    if row is None or row.instructor_level is None:
        return
    _store(
        conn,
        learner_id,
        course_id,
        instructor_level=None,
        instructor_set_by=None,
        base_level=row.own_level,
        base_set_at=func.now(),
    )
    audit.append(
        conn,
        instructor_id,
        "level.clear",
        learner_id,
        {"course_id": str(course_id), "from": row.instructor_level},
    )


# --- the group floor -----------------------------------------------------------------------


def _floor_row(conn: Connection, group_id: str, course_id: UUID, lock: bool = False) -> Row | None:
    floors = learning_group_level_floors
    query = select(floors).where(floors.c.group_id == group_id, floors.c.course_id == course_id)
    return conn.execute(query.with_for_update() if lock else query).first()


def floor_json(conn: Connection, group_id: str, course_id: UUID) -> dict[str, Any]:
    """`GroupLevelFloor`; `level` is null when no floor is set."""
    row = _floor_row(conn, group_id, course_id)
    return {
        "group_id": group_id,
        "course_id": str(course_id),
        "level": row.level if row else None,
        "set_by": row.set_by if row else None,
        "set_at": row.set_at.isoformat() if row else None,
    }


def set_floor(
    conn: Connection, instructor_id: str, group_id: str, course_id: UUID, level: int | None
) -> None:
    """Set the floor of a group in a course, or clear it with `level` None (audited). Clearing
    a floor that is not set changes nothing and writes no event."""
    floors = learning_group_level_floors
    row = _floor_row(conn, group_id, course_id, lock=True)
    if level is None:
        if row is None:
            return
        conn.execute(
            delete(floors).where(floors.c.group_id == group_id, floors.c.course_id == course_id)
        )
    else:
        values = {"level": level, "set_by": instructor_id, "set_at": func.now()}
        conn.execute(
            pg_insert(floors)
            .values(group_id=group_id, course_id=course_id, **values)
            .on_conflict_do_update(index_elements=["group_id", "course_id"], set_=values)
        )
    audit.append(
        conn,
        instructor_id,
        "level.floor",
        group_id,
        {"course_id": str(course_id), "from": row.level if row else None, "to": level},
    )
