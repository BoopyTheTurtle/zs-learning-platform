"""The instructor dashboard: one group's progress in its courses (ANA-07, ANA-02, NFR-12).

It reports on the database courses (ADR-0015): the published courses assigned to the group,
each learner's module progress and test results in them, the group's weak topics, and its
most-missed questions. Everything is derived from stored progress and submitted attempts when
asked, with no cache, so an answer shows on the next request after its attempt is submitted.
The page polls well inside the 10 seconds (NFR-12).

`app.course_answers` holds the counting rules: which answers count, by which grade, and for
which module. Only active learner members of the group count, and only their attempts in the
group's courses (SEC-19): the caller passes a group ID that `app.visibility.instructed_group`
already checked.

Transition (#171): the web still reads the deprecated lesson-level fields, so they stay until
the web moves and #183 removes them. Each mirrors the field that replaces it: `lessons_passed`
is `modules_completed`, `lessons_total` is `modules_total`, and `lesson_id` is the module's ID.
"""

import datetime as dt
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, Subquery, func, select

from app import course_answers
from app.attempts_service import localized
from app.course_answers import TopicTally
from app.course_progress import course_progress
from app.courses_service import final_test_of, modules_of
from app.models import groups, memberships, users


def _group_learner_ids(conn: Connection, group_id: str) -> list[str]:
    rows = conn.execute(
        select(memberships.c.user_id)
        .join(users, users.c.id == memberships.c.user_id)
        .where(
            memberships.c.group_id == group_id,
            memberships.c.member_role == "learner",
            users.c.active,
        )
        .order_by(memberships.c.user_id)
    )
    return [r.user_id for r in rows]


def _iso(value: dt.datetime | None) -> str | None:
    return value.isoformat() if value else None


def _course(conn: Connection, course: Row) -> dict[str, Any]:
    return {
        "id": str(course.id),
        "title": course.title,
        "modules_total": len(modules_of(conn, course.id)),
        "has_final_test": final_test_of(conn, course.id) is not None,
    }


def _tallies(conn: Connection, counted: Subquery) -> dict[str, Row]:
    """Per learner: the answers that count, and how many of them are wrong."""
    rows = conn.execute(
        select(
            counted.c.learner_id,
            func.count().label("answers"),
            func.count().filter(counted.c.wrong).label("misses"),
        ).group_by(counted.c.learner_id)
    )
    return {r.learner_id: r for r in rows}


def _latest_versions(conn: Connection, counted: Subquery, question_ids: list[UUID]) -> dict:
    """Per question, the row of the version answered most recently."""
    newest_first = func.row_number().over(
        partition_by=counted.c.question_id,
        order_by=(counted.c.submitted_at.desc(), counted.c.question_version.desc()),
    )
    answered = (
        select(
            counted.c.question_id,
            counted.c.snapshot,
            counted.c.module_id,
            newest_first.label("rank"),
        )
        .where(counted.c.question_id.in_(question_ids))
        .subquery("answered")
    )
    rows = conn.execute(select(answered).where(answered.c.rank == 1))
    return {r.question_id: r for r in rows}


def _most_missed(
    conn: Connection, counted: Subquery, limit: int, lang: str
) -> list[dict[str, Any]]:
    """Questions with a wrong answer: most misses first, then miss rate, then question ID."""
    misses = func.count().filter(counted.c.wrong)
    rate = misses * 1.0 / func.count()
    ranked = list(
        conn.execute(
            select(counted.c.question_id, func.count().label("answers"), misses.label("misses"))
            .group_by(counted.c.question_id)
            .having(misses > 0)
            .order_by(misses.desc(), rate.desc(), counted.c.question_id)
            .limit(limit)
        )
    )
    latest = _latest_versions(conn, counted, [r.question_id for r in ranked])
    modules = course_answers.modules_by_id(conn, [v.module_id for v in latest.values()])
    result = []
    for r in ranked:
        asked = latest[r.question_id]
        module = modules[asked.module_id]
        result.append(
            {
                "question_id": str(r.question_id),
                "module": course_answers.module_ref(module, lang),
                "lesson_id": str(module.id),  # deprecated; see the module docstring
                "text": localized(asked.snapshot["text"], lang),
                "critical": bool(asked.snapshot["critical"]),
                "answers": r.answers,
                "misses": r.misses,
                "miss_rate_percent": (r.misses * 200 + r.answers) // (2 * r.answers),
            }
        )
    return result


def _group_weak_topics(
    tallies: dict[str, list[TopicTally]], threshold: int
) -> list[dict[str, Any]]:
    """Every topic on the weak list of at least one learner: most learners first, then most
    misses, then by topic. Misses and answers count every learner of the group."""
    totals: dict[str, dict[str, int]] = {}
    for per_learner in tallies.values():
        for t in per_learner:
            total = totals.setdefault(t.topic, {"learners": 0, "misses": 0, "answers": 0})
            total["learners"] += t.misses >= threshold
            total["misses"] += t.misses
            total["answers"] += t.answers
    listed = [
        {"topic": topic, "title": course_answers.topic_title(topic), **total}
        for topic, total in totals.items()
        if total["learners"] > 0
    ]
    return sorted(listed, key=lambda w: (-w["learners"], -w["misses"], w["topic"]))


def _learner(
    learner_id: str,
    progress: list[dict[str, Any]],
    tally: Row | None,
    last: dt.datetime | None,
    weak: list[TopicTally],
) -> dict[str, Any]:
    completed = sum(p["modules_completed"] for p in progress)
    total = sum(p["modules_total"] for p in progress)
    return {
        "id": learner_id,
        "modules_completed": completed,
        "modules_total": total,
        "courses": progress,
        "lessons_passed": completed,  # deprecated; see the module docstring
        "lessons_total": total,  # deprecated
        "answers": tally.answers if tally else 0,
        "misses": tally.misses if tally else 0,
        "last_answer_at": _iso(last),
        "weak_topics": [course_answers.topic_title(t.topic) for t in weak],
    }


def build(
    conn: Connection,
    group_id: str,
    lang: str,
    limit: int,
    weak_threshold: int,
    default_pass_mark: int,
) -> dict[str, Any]:
    label = conn.execute(select(groups.c.label).where(groups.c.id == group_id)).scalar_one()
    learner_ids = _group_learner_ids(conn, group_id)
    courses = course_answers.published_courses(conn, [group_id])
    course_ids = [c.id for c in courses]

    counted = course_answers.counted_answers(learner_ids, course_ids)
    tallies = _tallies(conn, counted)
    last = course_answers.last_submissions(conn, learner_ids, course_ids)
    topics = course_answers.topic_tallies(conn, learner_ids, course_ids)

    learners = [
        _learner(
            learner_id,
            [course_progress(conn, learner_id, c, default_pass_mark) for c in course_ids],
            tallies.get(learner_id),
            last.get(learner_id),
            course_answers.weak(topics.get(learner_id, []), weak_threshold),
        )
        for learner_id in learner_ids
    ]
    return {
        "group": {"id": group_id, "label": label},
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "courses": [_course(conn, c) for c in courses],
        "summary": {
            "learners": len(learner_ids),
            "answers": sum(t.answers for t in tallies.values()),
            "misses": sum(t.misses for t in tallies.values()),
            "last_answer_at": _iso(max(last.values(), default=None)),
        },
        "weak_topics": _group_weak_topics(topics, weak_threshold),
        "most_missed": _most_missed(conn, counted, limit, lang),
        "learners": learners,
    }
