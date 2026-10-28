"""Append-only, hash-chained audit log (SEC-25, NFR-09, PRN-11).

Every approval, revocation, role change, and AI switch appends one entry in the caller's
transaction, so the action and its record commit together or not at all. Each entry's hash
covers its fields and the previous entry's hash; `verify` recomputes the chain and names the
first entry that fails.

Entries hold pseudonymous IDs and coded values only. `append` refuses personal-data keys and
anything shaped like an email address, so a careless caller fails loudly instead of leaking.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, Engine, insert, select, text

from app.content_loader import ApprovalEvent
from app.models import audit_log

GENESIS_HASH = "0" * 64
ADVISORY_LOCK = 727402  # one appender at a time keeps the chain linear
MAX_STRING = 200

# Keys that would hold personal data or free text. A detail never carries them.
FORBIDDEN_KEYS = frozenset(
    {
        "name",
        "full_name",
        "email",
        "phone",
        "address",
        "username",
        "password",
        "token",
        "text",
        "message",
        "comment",
        "note",
        "answer",
        "question",
    }
)
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def _check_value(value: Any, path: str) -> None:
    if value is None or isinstance(value, bool | int | float):
        return
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            raise ValueError(f"audit detail {path} is longer than {MAX_STRING} characters")
        if EMAIL.search(value):
            raise ValueError(f"audit detail {path} looks like an email address")
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            _check_value(item, f"{path}[{i}]")
        return
    if isinstance(value, dict):
        scrub(value, path)
        return
    raise ValueError(f"audit detail {path} has an unsupported type")


def scrub(detail: dict[str, Any], path: str = "detail") -> None:
    """Raise ValueError when `detail` could carry personal data."""
    for key, value in detail.items():
        if not isinstance(key, str) or key.lower() in FORBIDDEN_KEYS:
            raise ValueError(f"audit {path} may not use the key {key!r}")
        _check_value(value, f"{path}.{key}")


def entry_hash(
    seq: int, at: dt.datetime, actor: str, action: str, target: str, detail: dict, prev_hash: str
) -> str:
    at_utc = at.astimezone(dt.UTC).isoformat(timespec="microseconds")
    body = json.dumps(
        [seq, at_utc, actor, action, target, detail, prev_hash],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def append(
    conn: Connection, actor: str, action: str, target: str, detail: dict[str, Any] | None = None
) -> int:
    """Add one entry and return its `seq`. Runs in the caller's transaction."""
    detail = detail or {}
    scrub(detail)
    conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK})
    last = conn.execute(
        select(audit_log.c.seq, audit_log.c.hash).order_by(audit_log.c.seq.desc()).limit(1)
    ).first()
    seq = 1 if last is None else last.seq + 1
    prev_hash = GENESIS_HASH if last is None else last.hash
    at = dt.datetime.now(dt.UTC)  # Postgres keeps microseconds, so the hash round-trips
    digest = entry_hash(seq, at, actor, action, target, detail, prev_hash)
    conn.execute(
        insert(audit_log).values(
            seq=seq,
            at=at,
            actor=actor,
            action=action,
            target=target,
            detail=detail,
            prev_hash=prev_hash,
            hash=digest,
        )
    )
    return seq


def read(conn: Connection, after: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(audit_log).where(audit_log.c.seq > after).order_by(audit_log.c.seq).limit(limit)
    )
    return [
        {
            "seq": row.seq,
            "at": row.at.astimezone(dt.UTC).isoformat(),
            "actor": row.actor,
            "action": row.action,
            "target": row.target,
            "detail": row.detail,
            "prev_hash": row.prev_hash,
            "hash": row.hash,
        }
        for row in rows
    ]


@dataclass(frozen=True)
class Verification:
    valid: bool
    entries: int
    broken_at: int | None


def verify(conn: Connection) -> Verification:
    """Recompute every hash in order. `broken_at` is the first `seq` that does not check out."""
    prev_hash, expected_seq, checked = GENESIS_HASH, 1, 0
    result = conn.execution_options(stream_results=True).execute(
        select(audit_log).order_by(audit_log.c.seq)
    )
    for row in result:
        checked += 1
        ok = (
            row.seq == expected_seq
            and row.prev_hash == prev_hash
            and row.hash
            == entry_hash(row.seq, row.at, row.actor, row.action, row.target, row.detail, prev_hash)
        )
        if not ok:
            return Verification(False, checked, row.seq)
        prev_hash, expected_seq = row.hash, expected_seq + 1
    return Verification(True, checked, None)


def approval_sink(engine: Engine):
    """A content-loader sink that records each merged approval as `content.approve` (CNT-02)."""

    def sink(event: ApprovalEvent) -> None:
        with engine.begin() as conn:
            append(
                conn,
                event.approved_by,
                "content.approve",
                f"{event.kind}/{event.item_id}",
                {"version": event.version, "content_hash": event.content_hash},
            )

    return sink
