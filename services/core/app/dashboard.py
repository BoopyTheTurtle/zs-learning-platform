"""The instructor dashboard: one group's progress and its most-missed questions (ANA-07, NFR-12).

Everything is derived from the stored answers when asked, with no cache, so an answer shows on the
next request after its attempt is submitted. The page polls well inside the 10 seconds (NFR-12).

Only submitted attempts count, and only answers of the group's own learners (SEC-19): the caller
passes a group ID that `app.visibility.instructed_group` already checked.
"""

import datetime as dt
from typing import Any

from sqlalchemy import Connection, func, select

from app import content_repo
from app.models import groups, memberships, users
from app.quiz_tables import lesson_progress as P
from app.quiz_tables import quiz_answers as A
from app.quiz_tables import quiz_attempts as Q
from app.recommendations import weak_topics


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


def _most_missed(
    conn: Connection, learner_ids: list[str], limit: int, lang: str
) -> list[dict[str, Any]]:
    """Questions with a wrong answer: most misses first, then miss rate, then question ID."""
    misses = func.count().filter(A.c.is_correct.is_(False))
    rate = misses * 1.0 / func.count()
    rows = conn.execute(
        select(
            A.c.question_id,
            func.max(A.c.question_version).label("version"),
            func.count().label("answers"),
            misses.label("misses"),
        )
        .join(Q, Q.c.id == A.c.attempt_id)
        .where(A.c.learner_id.in_(learner_ids), Q.c.submitted_at.is_not(None))
        .group_by(A.c.question_id)
        .having(misses > 0)
        .order_by(misses.desc(), rate.desc(), A.c.question_id)
        .limit(limit)
    ).mappings()
    ranked = [dict(r) for r in rows]
    served = content_repo.questions_by_version(
        conn, [(r["question_id"], r["version"]) for r in ranked]
    )
    result = []
    for r in ranked:
        question = served.get((r["question_id"], r["version"]))
        if question is None:  # the newest version is not approved: leave it off the list
            continue
        result.append(
            {
                "question_id": r["question_id"],
                "lesson_id": question["lesson_id"],
                "text": question["text"][lang],
                "critical": question["critical"],
                "answers": r["answers"],
                "misses": r["misses"],
                "miss_rate_percent": (r["misses"] * 200 + r["answers"]) // (2 * r["answers"]),
            }
        )
    return result


def build(
    conn: Connection, group_id: str, lang: str, limit: int, weak_threshold: int
) -> dict[str, Any]:
    label = conn.execute(select(groups.c.label).where(groups.c.id == group_id)).scalar_one()
    learner_ids = _group_learner_ids(conn, group_id)

    tallies = {
        r.learner_id: r
        for r in conn.execute(
            select(
                A.c.learner_id,
                func.count().label("answers"),
                func.count().filter(A.c.is_correct.is_(False)).label("misses"),
                func.max(Q.c.submitted_at).label("last_answer_at"),
            )
            .join(Q, Q.c.id == A.c.attempt_id)
            .where(A.c.learner_id.in_(learner_ids), Q.c.submitted_at.is_not(None))
            .group_by(A.c.learner_id)
        )
    }
    passed = {
        r.learner_id: r.passed
        for r in conn.execute(
            select(P.c.learner_id, func.count().label("passed"))
            .where(P.c.learner_id.in_(learner_ids), P.c.status == "passed")
            .group_by(P.c.learner_id)
        )
    }
    weak = weak_topics(conn, learner_ids, weak_threshold)
    lessons_total = len(content_repo.served_lessons(conn))

    learners = []
    for learner_id in learner_ids:
        tally = tallies.get(learner_id)
        learners.append(
            {
                "id": learner_id,
                "lessons_passed": passed.get(learner_id, 0),
                "lessons_total": lessons_total,
                "answers": tally.answers if tally else 0,
                "misses": tally.misses if tally else 0,
                "last_answer_at": _iso(tally.last_answer_at) if tally else None,
                "weak_topics": [w.topic for w in weak.get(learner_id, [])],
            }
        )
    last = max((t.last_answer_at for t in tallies.values()), default=None)
    return {
        "group": {"id": group_id, "label": label},
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "summary": {
            "learners": len(learner_ids),
            "answers": sum(t.answers for t in tallies.values()),
            "misses": sum(t.misses for t in tallies.values()),
            "last_answer_at": _iso(last),
        },
        "most_missed": _most_missed(conn, learner_ids, limit, lang),
        "learners": learners,
    }
