"""What each question's history says: answers, misses, option shares, AI grades, overrides,
open reports (ANA-02, ANA-03, LRN-15, SEC-19). Read-only; no learner ID leaves this module.

`stats_for` is the one computation. The routes call it, and the suggestion job (#248) calls it
too, so a number on the page and a number in a suggestion cannot differ.

Counting rules, as the contract states them:
- An answer counts once its attempt is submitted, by its current grade, at the version the
  learner answered. Module tests, final tests, and practice (#225) all count: practice shows
  the question's real difficulty, and these numbers carry no learner, so no score reads them.
  A question left unanswered in a test is stored as a wrong answer and counts as a miss; in
  practice no answer is stored, so it counts nowhere.
- An answer that waits for a human grade counts under `awaiting_grade` only.
- A miss is an answer whose `correct` is false, a partly right answer included.
- An AI grade is an answer an AI grade exists for. An override is such an answer whose current
  grade is a human grade with a different score; a human grade that confirms the AI is none.
"""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, func, select, true
from sqlalchemy.dialects.postgresql import distinct_on

from app.course_tables import learning_modules
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_grades,
    learning_questions,
    learning_test_attempts,
)
from app.report_tables import problem_reports

A, T, S, G = (
    learning_answers,
    learning_test_attempts,
    learning_attempt_questions,
    learning_grades,
)
Q, M, R = learning_questions, learning_modules, problem_reports

SORTS = ("miss_rate", "answers", "open_reports", "override_rate")


def percent(part: int, whole: int) -> int | None:
    """A whole percent, halves rounded up; None when there is nothing to divide."""
    return (part * 200 + whole) // (2 * whole) if whole else None


def _empty(version: int | None) -> dict[str, Any]:
    return {
        "version": version,
        "answers": 0,
        "misses": 0,
        "miss_rate_percent": None,
        "awaiting_grade": 0,
        "options": [],
        "ai_grades": 0,
        "ai_overrides": 0,
        "override_rate_percent": None,
        "open_reports": 0,
    }


def _finish(entry: dict[str, Any]) -> dict[str, Any]:
    entry["miss_rate_percent"] = percent(entry["misses"], entry["answers"])
    entry["override_rate_percent"] = percent(entry["ai_overrides"], entry["ai_grades"])
    for option in entry["options"]:
        option["share_percent"] = percent(option["chosen"], entry["answers"])
    return entry


def _history(conn: Connection, question_ids: list[UUID]) -> list[Row]:
    """One row per question and version answered: the counts, and one snapshot for the options."""
    latest_ai = (
        select(G.c.answer_id, G.c.score.label("ai_score"))
        .where(G.c.evaluated_by == "ai")
        .ext(distinct_on(G.c.answer_id))
        .order_by(G.c.answer_id, G.c.graded_at.desc(), G.c.id)
        .subquery("latest_ai")
    )
    current = (
        select(G.c.answer_id, G.c.score.label("now_score"), G.c.evaluated_by.label("now_by"))
        .where(G.c.current)
        .subquery("current_grade")
    )
    graded = A.c.grade_state == "graded"
    override = (
        graded
        & latest_ai.c.ai_score.is_not(None)
        & (current.c.now_by == "human")
        & (current.c.now_score != latest_ai.c.ai_score)
    )
    return list(
        conn.execute(
            select(
                A.c.question_id,
                A.c.question_version.label("version"),
                func.count().filter(graded).label("answers"),
                func.count().filter(graded, A.c.correct.is_(False)).label("misses"),
                func.count().filter(A.c.grade_state == "pending").label("awaiting"),
                func.count().filter(graded, latest_ai.c.ai_score.is_not(None)).label("ai_grades"),
                func.count().filter(override).label("ai_overrides"),
                func.min(S.c.snapshot["options"].astext).label("options"),
            )
            .select_from(
                A.join(T, T.c.id == A.c.attempt_id)
                .join(S, (S.c.attempt_id == A.c.attempt_id) & (S.c.question_id == A.c.question_id))
                .outerjoin(latest_ai, latest_ai.c.answer_id == A.c.id)
                .outerjoin(current, current.c.answer_id == A.c.id)
            )
            .where(A.c.question_id.in_(question_ids), T.c.state == "submitted")
            .group_by(A.c.question_id, A.c.question_version)
        )
    )


def _chosen(conn: Connection, question_ids: list[UUID]) -> dict[tuple[UUID, int, str], int]:
    """Graded answers per question, version, and chosen option."""
    picked = func.jsonb_array_elements_text(A.c.option_ids).table_valued("value").lateral("picked")
    rows = conn.execute(
        select(A.c.question_id, A.c.question_version, picked.c.value, func.count().label("n"))
        .select_from(A.join(T, T.c.id == A.c.attempt_id).join(picked, true()))
        .where(
            A.c.question_id.in_(question_ids),
            T.c.state == "submitted",
            A.c.grade_state == "graded",
            func.jsonb_typeof(A.c.option_ids) == "array",
        )
        .group_by(A.c.question_id, A.c.question_version, picked.c.value)
    )
    return {(r.question_id, r.question_version, r.value): r.n for r in rows}


def _reports(conn: Connection, question_ids: list[UUID]) -> dict[tuple[UUID, int | None], int]:
    rows = conn.execute(
        select(R.c.question_id, R.c.question_version, func.count().label("n"))
        .where(
            R.c.target_type == "question",
            R.c.status == "open",
            R.c.question_id.in_(question_ids),
        )
        .group_by(R.c.question_id, R.c.question_version)
    )
    return {(r.question_id, r.question_version): r.n for r in rows}


def _options(raw: str | None, chosen: dict, question_id: UUID, version: int) -> list[dict]:
    options = json.loads(raw) if raw else []
    return [
        {
            "option_id": o["id"],
            "correct": bool(o["correct"]),
            "chosen": chosen.get((question_id, version, o["id"]), 0),
            "share_percent": None,
        }
        for o in options
    ]


def stats_for(conn: Connection, questions: list[Row]) -> dict[UUID, dict[str, Any]]:
    """`QuestionStats` of the contract for each question row (a `learning_questions` row, with
    the module's `course_id` as `course_id`). Keyed by question ID."""
    ids = [q.id for q in questions]
    if not ids:
        return {}
    chosen = _chosen(conn, ids)
    reports = _reports(conn, ids)
    history: dict[UUID, dict[int, dict[str, Any]]] = {}
    for h in _history(conn, ids):
        entry = _empty(h.version)
        entry |= {
            "answers": h.answers,
            "misses": h.misses,
            "awaiting_grade": h.awaiting,
            "ai_grades": h.ai_grades,
            "ai_overrides": h.ai_overrides,
            "options": _options(h.options, chosen, h.question_id, h.version),
        }
        history.setdefault(h.question_id, {})[h.version] = entry
    by_id = {q.id: q for q in questions}
    for (question_id, version), n in reports.items():
        if version is None:
            continue
        versions = history.setdefault(question_id, {})
        if version not in versions:  # reported, never answered: the options are the live ones
            entry = _empty(version)
            q = by_id[question_id]
            if q.version == version and q.options:
                entry["options"] = [
                    {"option_id": o["id"], "correct": bool(o["correct"]), "chosen": 0}
                    | {"share_percent": None}
                    for o in q.options
                ]
            versions[version] = entry
        versions[version]["open_reports"] = n

    result = {}
    for q in questions:
        versions = [_finish(v) for _, v in sorted(history.get(q.id, {}).items(), reverse=True)]
        totals = _empty(None)
        for v in versions:
            for key in ("answers", "misses", "awaiting_grade", "ai_grades", "ai_overrides"):
                totals[key] += v[key]
            totals["open_reports"] += v["open_reports"]
        # A report with no version still counts in the totals.
        totals["open_reports"] += reports.get((q.id, None), 0)
        result[q.id] = {
            "question_id": str(q.id),
            "module_id": str(q.module_id),
            "course_id": str(q.course_id),
            "type": q.type,
            "status": q.status,
            "current_version": q.version,
            "totals": _finish(totals),
            "versions": versions,
        }
    return result


def course_stats(
    conn: Connection,
    course_id: UUID,
    module_id: UUID | None,
    sort: str,
    min_answers: int,
    limit: int,
) -> list[dict[str, Any]]:
    """The questions of a course with their numbers, worst first by `sort`."""
    query = (
        select(Q, M.c.course_id).join(M, M.c.id == Q.c.module_id).where(M.c.course_id == course_id)
    )
    if module_id is not None:
        query = query.where(Q.c.module_id == module_id)
    stats = list(stats_for(conn, list(conn.execute(query))).values())
    kept = [
        s
        for s in stats
        if s["totals"]["answers"] >= min_answers and (s["status"] == "approved" or s["versions"])
    ]
    key = {
        "miss_rate": "miss_rate_percent",
        "answers": "answers",
        "open_reports": "open_reports",
        "override_rate": "override_rate_percent",
    }[sort]

    def order(s: dict[str, Any]) -> tuple:
        value = s["totals"][key]
        return (value is None, -(value or 0), -s["totals"]["answers"], s["question_id"])

    return sorted(kept, key=order)[:limit]


def question_row(conn: Connection, question_id: UUID) -> Row | None:
    return conn.execute(
        select(Q, M.c.course_id).join(M, M.c.id == Q.c.module_id).where(Q.c.id == question_id)
    ).first()
