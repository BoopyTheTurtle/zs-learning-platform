"""Events other services report to the audit log (SEC-25, PRN-11, NFR-09).

A service cannot read or write core's tables (ADR-0002), so it reports through
`POST /v1/audit/events`. Core decides what it accepts: an allow-list of action codes, and for each
code the detail keys with the type or value set each key may hold. Anything else is refused, so a
careless or compromised sender cannot put free text, a name, or a question into the log. The
entry then goes through `audit.append`, which scrubs again and keeps the hash chain.

Core's own codes (`ai.switch`, `user.access`, `content.approve`) are absent on purpose: a service
cannot write an event that claims a core decision.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import Connection, select, text

from app import audit
from app.models import audit_log

Check = Callable[[Any], Any]  # returns the cleaned value, or raises ValueError

MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]{0,99}$")
MAX_IDS = 20


def _uuid(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("expected a UUID")
    return str(uuid.UUID(value))


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("expected a count")
    return value


def _version_number(value: Any) -> int:
    if _count(value) < 1:
        raise ValueError("expected a version number")
    return value


def _flag(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("expected true or false")
    return value


def _one_of(*allowed: str) -> Check:
    def check(value: Any) -> str:
        if value not in allowed:
            raise ValueError("not an allowed value")
        return value

    return check


def _model(value: Any) -> str:
    if not isinstance(value, str) or not MODEL_NAME.match(value):
        raise ValueError("expected a model name or version code")
    return value


def _uuids(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_IDS:
        raise ValueError(f"expected at most {MAX_IDS} IDs")
    return [_uuid(item) for item in value]


MAX_GROUPS = 50
GROUP_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _group_ids(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_GROUPS:
        raise ValueError(f"expected at most {MAX_GROUPS} group IDs")
    if not all(isinstance(item, str) and GROUP_ID.match(item) for item in value):
        raise ValueError("expected group IDs")
    return value


CLASSIFICATION = _one_of("public", "internal", "restricted")
# The codes knowledge sends for a refusal, and the reasons a curator gives for a rejection.
REFUSAL_REASON = _one_of(
    "medic_level",
    "off_topic",
    "no_source",
    "invalid_answer",
    "answer_incomplete",
    "ai_unavailable",
)
REJECT_REASON = _one_of(
    "content_wrong", "extraction_poor", "outdated", "duplicate", "out_of_scope", "other"
)
VERSION = {
    "document_id": _uuid,
    "version_number": _version_number,
    "classification": CLASSIFICATION,
}

ACTIONS: dict[str, dict[str, Check]] = {
    "version.upload": {
        **VERSION,
        "chunks": _count,
        "embedding_model": _model,
        "via": _one_of("approve"),
    },
    "version.withdraw": {**VERSION, "chunks_removed": _count, "by_uploader": _flag},
    "version.approve": {**VERSION, "chunks": _count, "embedding_model": _model},
    "version.supersede": {**VERSION, "superseded_by": _uuid},
    "version.revoke": {**VERSION, "chunks_removed": _count},
    "version.classify": {
        "document_id": _uuid,
        "version_number": _version_number,
        "from": CLASSIFICATION,
        "to": CLASSIFICATION,
    },
    "version.reject": {**VERSION, "reason": REJECT_REASON},
    # The target is the document ID; the detail holds the switch position before and after.
    "document.safety_critical": {"from": _flag, "to": _flag},
    # The target is the document ID; the lists hold group IDs.
    "document.audience": {"added": _group_ids, "removed": _group_ids},
    # Never the query or its terms.
    "search.query": {"results": _count, "mode": _one_of("hybrid", "keyword")},
    # The target is the answer outcome ID. The question never enters the log.
    "eval_case.mark": {"eval_case": _flag},
    "eval_case.unmark": {"eval_case": _flag},
    # The target is `eval-export`.
    "eval.export": {"cases": _count, "clearance": CLASSIFICATION},
    "ai.answer": {
        "outcome": _one_of("answered", "refused"),
        "reason": REFUSAL_REASON,
        "mode": _one_of("quotes", "explanation"),
        "prompt_version": _model,
        "model": _model,
        "model_version": _model,
        "locality": _one_of("local", "private_cloud", "public_cloud"),
        "showcase": _flag,
        "document_ids": _uuids,
        "version_ids": _uuids,
    },
}
# Set by core, never by the sender.
RESERVED = frozenset({"event_id", "reported_by"})


def validate(action: str, detail: dict[str, Any]) -> dict[str, Any]:
    """Return the cleaned detail. Raises ValueError that names a key, never echoes a value."""
    keys = ACTIONS.get(action)
    if keys is None:
        raise ValueError("unknown action code")
    cleaned: dict[str, Any] = {}
    for key, value in detail.items():
        if key in RESERVED or key not in keys:
            raise ValueError(f"detail key {key!r} is not allowed for {action}")
        try:
            cleaned[key] = keys[key](value)
        except (ValueError, TypeError, AttributeError):
            raise ValueError(f"detail key {key!r} has an invalid value") from None
    audit.scrub(cleaned)
    return cleaned


def append_once(
    conn: Connection,
    *,
    event_id: uuid.UUID,
    reported_by: str,
    actor: str,
    action: str,
    target: str,
    detail: dict[str, Any],
) -> tuple[int, bool]:
    """Append the event unless this `event_id` is already in the log. Returns (seq, created)."""
    cleaned = validate(action, detail)
    # The chain's lock serializes appenders, so two retries of one event cannot both pass.
    conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": audit.ADVISORY_LOCK})
    existing = conn.execute(
        select(audit_log.c.seq).where(audit_log.c.detail["event_id"].astext == str(event_id))
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False
    full = {**cleaned, "event_id": str(event_id), "reported_by": reported_by}
    return audit.append(conn, actor, action, target, full), True
