"""Suggestions of what to fix, raised from use (#248, ANA-03, PRN-07).

A rule raises a suggestion from the numbers of `app.question_stats.stats_for`, the same numbers
the question list shows, so a page and a suggestion cannot differ. No model takes part. A
suggestion is a draft: only a content owner accepts or dismisses it, and each decision writes an
audit event. Nothing here edits a question, a document, a grade, or access.

One suggestion exists per kind and target, ever. The target of a question suggestion is the
question at one version, so an edit makes a new target and a new suggestion may follow. A
dismissed or accepted suggestion is not raised again for the same target.
"""

import datetime as dt
import logging
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Connection, Row, select, update
from sqlalchemy.dialects.postgresql import insert

from app import audit, question_stats
from app.config import Settings
from app.course_tables import learning_modules
from app.errors import DomainError
from app.question_tables import learning_questions
from app.suggestion_tables import learning_suggestions as S

log = logging.getLogger(__name__)

KINDS = ("high_miss_rate", "ai_overridden", "dead_distractor", "unanswered_topic")
TOPIC_REASONS = ("off_topic", "no_source")
ACTOR_JOB = "service:core"
CHOICE_TYPES = ("single", "multiple")


def _question_target(stat: dict[str, Any], version: int) -> dict[str, Any]:
    return {
        "type": "question",
        "question_id": stat["question_id"],
        "question_version": version,
        "module_id": stat["module_id"],
        "course_id": stat["course_id"],
    }


def _question_candidates(stat: dict[str, Any], settings: Settings) -> list[tuple[str, dict, dict]]:
    """The suggestions one approved question earns at its current version."""
    version = next((v for v in stat["versions"] if v["version"] == stat["current_version"]), None)
    if version is None:
        return []
    target = _question_target(stat, version["version"])
    found: list[tuple[str, dict, dict]] = []
    answers, misses = version["answers"], version["misses"]
    if (
        answers >= settings.suggestion_min_answers
        and misses * 100 >= settings.suggestion_miss_rate_percent * answers
    ):
        found.append(
            (
                "high_miss_rate",
                target,
                {
                    "answers": answers,
                    "misses": misses,
                    "miss_rate_percent": version["miss_rate_percent"],
                    "threshold_percent": settings.suggestion_miss_rate_percent,
                    "min_answers": settings.suggestion_min_answers,
                },
            )
        )
    grades, overrides = version["ai_grades"], version["ai_overrides"]
    if (
        grades >= settings.suggestion_min_ai_grades
        and overrides * 100 >= settings.suggestion_override_rate_percent * grades
    ):
        found.append(
            (
                "ai_overridden",
                target,
                {
                    "ai_grades": grades,
                    "ai_overrides": overrides,
                    "override_rate_percent": version["override_rate_percent"],
                    "threshold_percent": settings.suggestion_override_rate_percent,
                    "min_ai_grades": settings.suggestion_min_ai_grades,
                },
            )
        )
    if stat["type"] in CHOICE_TYPES and answers >= settings.suggestion_dead_min_answers:
        for option in version["options"]:
            if (
                not option["correct"]
                and option["chosen"] * 100 < settings.suggestion_dead_share_percent * answers
            ):
                found.append(
                    (
                        "dead_distractor",
                        target,
                        {
                            "option_id": option["option_id"],
                            "chosen": option["chosen"],
                            "answers": answers,
                            "share_percent": option["share_percent"],
                            "threshold_percent": settings.suggestion_dead_share_percent,
                            "min_answers": settings.suggestion_dead_min_answers,
                        },
                    )
                )
                break  # one open suggestion per kind and target
    return found


def _topic_candidates(topics: list[dict], settings: Settings) -> list[tuple[str, dict, dict]]:
    found = []
    for topic in topics:
        refusals = sum(r["count"] for r in topic["by_reason"] if r["reason"] in TOPIC_REASONS)
        if refusals < settings.suggestion_topic_min_refusals:
            continue
        documents = topic.get("documents") or []
        found.append(
            (
                "unanswered_topic",
                {
                    "type": "topic",
                    "topic": topic["topic"],
                    "document_id": documents[0]["document_id"] if documents else None,
                },
                {
                    "refusals": refusals,
                    "not_helpful": topic["not_helpful"],
                    "by_reason": {
                        r["reason"]: r["count"]
                        for r in topic["by_reason"]
                        if r["reason"] in TOPIC_REASONS
                    },
                    "window_days": settings.suggestion_topic_window_days,
                    "min_refusals": settings.suggestion_topic_min_refusals,
                },
            )
        )
    return found


def _target_key(target: dict[str, Any]) -> str:
    if target["type"] == "question":
        return f"question:{target['question_id']}:{target['question_version']}"
    return f"topic:{target['document_id']}:{target['topic']}"


def raise_suggestions(conn: Connection, settings: Settings, topics: list[dict]) -> dict[str, int]:
    """Raise what the numbers single out; return the count raised per kind. Safe to repeat:
    a kind and target that has a suggestion already, in any state, is left alone."""
    rows = list(
        conn.execute(
            select(learning_questions, learning_modules.c.course_id)
            .join(learning_modules, learning_modules.c.id == learning_questions.c.module_id)
            .where(learning_questions.c.status == "approved")
        )
    )
    candidates: list[tuple[str, dict, dict]] = []
    for stat in question_stats.stats_for(conn, rows).values():
        if stat["totals"]["answers"]:
            candidates += _question_candidates(stat, settings)
    candidates += _topic_candidates(topics, settings)
    raised = dict.fromkeys(KINDS, 0)
    for kind, target, evidence in candidates:
        inserted = conn.execute(
            insert(S)
            .values(
                id=uuid4(),
                kind=kind,
                status="open",
                target=target,
                target_key=_target_key(target),
                evidence=evidence,
            )
            .on_conflict_do_nothing(constraint="uq_learning_suggestions_target")
            .returning(S.c.id)
        ).first()
        if inserted is not None:
            raised[kind] += 1
    return raised


def present(row: Row) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "status": row.status,
        "target": row.target,
        "evidence": row.evidence,
        "raised_at": row.raised_at.isoformat(),
        "decided_by": row.decided_by,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "dismiss_reason": row.dismiss_reason,
        "note": row.note,
    }


def listing(
    conn: Connection, status: str, kind: str | None, course_id: UUID | None, limit: int
) -> list[dict[str, Any]]:
    query = select(S).where(S.c.status == status)
    if kind is not None:
        query = query.where(S.c.kind == kind)
    if course_id is not None:
        query = query.where(S.c.target["course_id"].astext == str(course_id))
    rows = conn.execute(query.order_by(S.c.raised_at.desc(), S.c.id).limit(limit))
    return [present(r) for r in rows]


def _not_open() -> DomainError:
    return DomainError(409, "not_open", "the suggestion is not open")


def _decide(
    conn: Connection, suggestion_id: UUID, actor: str, action: str, **fields: Any
) -> dict[str, Any]:
    """Close an open suggestion and audit it, in one transaction. Content stays as it is."""
    row = conn.execute(
        update(S)
        .where(S.c.id == suggestion_id, S.c.status == "open")
        .values(decided_by=actor, decided_at=dt.datetime.now(dt.UTC), **fields)
        .returning(S)
    ).first()
    if row is None:
        exists = conn.execute(select(S.c.id).where(S.c.id == suggestion_id)).first()
        raise _not_open() if exists else HTTPException(status_code=404, detail="not found")
    detail: dict[str, Any] = {"kind": row.kind, "target_type": row.target["type"]}
    for key in ("question_id", "question_version", "document_id"):
        if row.target.get(key) is not None:
            detail[key] = row.target[key]
    if row.dismiss_reason:
        detail["reason"] = row.dismiss_reason  # the coded reason, never the note
    audit.append(conn, actor, action, f"suggestion:{row.id}", detail)
    return present(row)


def accept(conn: Connection, suggestion_id: UUID, actor: str) -> dict[str, Any]:
    return _decide(conn, suggestion_id, actor, "suggestion.accept", status="accepted")


def dismiss(
    conn: Connection, suggestion_id: UUID, actor: str, reason: str, note: str | None
) -> dict[str, Any]:
    return _decide(
        conn,
        suggestion_id,
        actor,
        "suggestion.dismiss",
        status="dismissed",
        dismiss_reason=reason,
        note=note,
    )
