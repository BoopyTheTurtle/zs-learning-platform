"""Load course files from `content/` into core's tables (ADR-0010, CNT-03, CNT-05).

    uv run python -m app.content_loader [--dir /content] [--check]

The load is idempotent. Each item has a hash of its parsed content:
- unchanged hash: nothing changes;
- changed hash: the old row stays (not `current`) and a row with the next version is added;
- item gone from the files: its current row is retired, so learners stop seeing it.

Drafts are stored but never served; `app.content_repo` is the only read path and filters them.

Approval seam: when a load makes an `approved` version current, the loader calls
`on_approved` with an `ApprovalEvent` after the transaction commits. The default sink writes
one JSON log line. The command line swaps in `app.audit.approval_sink`, which appends an audit
event; nothing else in the loader changes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, Table, insert, select, text, update

from app import content_tables as T
from app.content_format import (
    ContentSet,
    Issue,
    content_hash,
    dump,
    errors,
    validate_directory,
)

log = logging.getLogger("zs.content")

ADVISORY_LOCK = 727401  # one loader at a time, whatever starts it


@dataclass(frozen=True)
class ApprovalEvent:
    """An approved version became current: the merged approval of the content owner."""

    kind: str  # table name, e.g. "lessons"
    item_id: str
    version: int
    approved_by: str
    approved_at: dt.datetime
    content_hash: str


ApprovalSink = Callable[[ApprovalEvent], None]


def log_approval(event: ApprovalEvent) -> None:
    """Default sink: one structured log line per approval."""
    log.info(
        json.dumps(
            {
                "event": "content.approved",
                "kind": event.kind,
                "id": event.item_id,
                "version": event.version,
                "approved_by": event.approved_by,
                "approved_at": event.approved_at.isoformat(),
                "content_hash": event.content_hash,
            }
        )
    )


@dataclass
class LoadResult:
    created: int = 0
    updated: int = 0  # a changed item got its next version
    restored: int = 0  # an item came back with unchanged content
    unchanged: int = 0
    retired: int = 0
    approvals: list[ApprovalEvent] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        d = asdict(self)
        d.pop("approvals")
        return d


class ContentInvalid(Exception):
    def __init__(self, issues: list[Issue]):
        super().__init__(f"{len(issues)} content errors")
        self.issues = issues


# --- files to rows ---------------------------------------------------------------------------


def _utc(value: dt.datetime | None) -> dt.datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value


def _common(item: Any, source: Any) -> dict[str, Any]:
    return {
        "status": item.status,
        "approved_by": item.approved_by,
        "approved_at": _utc(item.approved_at),
        "source": dump(source) if source is not None else None,
    }


def build_rows(cs: ContentSet) -> dict[Table, list[dict[str, Any]]]:
    """The rows each table should hold for this content set, before versioning."""
    rows: dict[Table, list[dict[str, Any]]] = {t: [] for t in T.ALL_TABLES}
    for e in cs.glossary:
        m = e.model
        rows[T.glossary_terms].append({"id": m.id, "en": m.en, "lv": m.lv, **_common(m, m.source)})
    for e in cs.courses:
        m = e.model
        rows[T.courses].append(
            {
                "id": m.id,
                "title": dump(m.title),
                "safety_critical": m.safety_critical,
                **_common(m, m.source),
            }
        )
    for e in cs.modules:
        m = e.model
        rows[T.modules].append(
            {"id": m.id, "course_id": m.course, "title": dump(m.title), **_common(m, m.source)}
        )
        for topic in m.topics:
            rows[T.topics].append(
                {
                    "id": topic.id,
                    "module_id": m.id,
                    "title": dump(topic.title),
                    **_common(m, m.source),
                }
            )
    for e in cs.lessons:
        meta = e.model.meta
        rows[T.lessons].append(
            {
                "id": meta.id,
                "module_id": meta.module,
                "topic_id": meta.topic,
                "tier": meta.tier,
                "title": dump(meta.title),
                "blocks": {lang: dump(b) for lang, b in e.model.blocks.items()},
                "terms": meta.terms,
                **_common(meta, meta.source),
            }
        )
    for e in cs.questions:
        q = e.model
        rows[T.questions].append(
            {
                "id": q.id,
                "lesson_id": q.lesson,
                "objective": q.objective,
                "type": q.type,
                "critical": q.critical,
                "tier": q.tier,
                "image": q.image,
                "text": dump(q.text),
                # Unset fields stay out of the stored JSON, so a format extension (an option's
                # `area`) does not change the hash, and so the version, of existing questions.
                "options": [o.model_dump(mode="json", exclude_none=True) for o in q.options],
                "answer": q.answer,
                "explanation": dump(q.explanation),
                "topics": q.topics,
                "terms": q.terms,
                # Left out when empty, so existing questions keep their hash and version.
                **({"blocks": q.blocks} if q.blocks else {}),
                **_common(q, q.source),
            }
        )
    return rows


# --- versioned upsert ------------------------------------------------------------------------


def _upsert(conn: Connection, table: Table, row: dict[str, Any], result: LoadResult) -> None:
    digest = content_hash(row)
    latest = conn.execute(
        select(table.c.version, table.c.content_hash, table.c.current)
        .where(table.c.id == row["id"])
        .order_by(table.c.version.desc())
        .limit(1)
    ).first()
    if latest is not None and latest.content_hash == digest:
        if latest.current:
            result.unchanged += 1
            return
        conn.execute(
            update(table)
            .where(table.c.id == row["id"], table.c.version == latest.version)
            .values(current=True)
        )
        result.restored += 1
        version = latest.version
    else:
        version = 1 if latest is None else latest.version + 1
        conn.execute(
            update(table).where(table.c.id == row["id"], table.c.current).values(current=False)
        )
        conn.execute(
            insert(table).values(**row, version=version, current=True, content_hash=digest)
        )
        if latest is None:
            result.created += 1
        else:
            result.updated += 1
    if row["status"] == "approved":
        result.approvals.append(
            ApprovalEvent(
                kind=table.name,
                item_id=row["id"],
                version=version,
                approved_by=row["approved_by"],
                approved_at=row["approved_at"],
                content_hash=digest,
            )
        )


def _retire_missing(conn: Connection, table: Table, keep: set[str], result: LoadResult) -> None:
    stmt = update(table).where(table.c.current).values(current=False)
    if keep:
        stmt = stmt.where(table.c.id.not_in(keep))
    result.retired += conn.execute(stmt).rowcount


def apply(conn: Connection, cs: ContentSet) -> LoadResult:
    """Write a validated content set in the caller's transaction."""
    conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK})
    result = LoadResult()
    for table, rows in build_rows(cs).items():
        for row in rows:
            _upsert(conn, table, row, result)
        _retire_missing(conn, table, {r["id"] for r in rows}, result)
    return result


def load_content(
    engine: Engine, root: Path, on_approved: ApprovalSink = log_approval
) -> tuple[LoadResult, list[Issue]]:
    """Validate `root`, then load it in one transaction. Invalid content loads nothing."""
    cs, issues = validate_directory(root)
    if errors(issues):
        raise ContentInvalid(issues)
    with engine.begin() as conn:
        result = apply(conn, cs)
    for event in result.approvals:
        on_approved(event)
    return result, issues


# --- command line ----------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    from app.audit import approval_sink
    from app.config import get_settings
    from app.db import get_engine

    parser = argparse.ArgumentParser(prog="python -m app.content_loader")
    parser.add_argument("--dir", help="content directory (default: CORE_CONTENT_DIR or /content)")
    parser.add_argument("--check", action="store_true", help="validate only; touch no database")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    root = Path(args.dir or get_settings().content_dir)
    if args.check:
        _, issues = validate_directory(root)
        for issue in issues:
            print(issue, file=sys.stderr)
        return 1 if errors(issues) else 0
    try:
        engine = get_engine()
        result, issues = load_content(engine, root, on_approved=approval_sink(engine))
    except ContentInvalid as exc:
        for issue in exc.issues:
            print(issue, file=sys.stderr)
        log.error(json.dumps({"event": "content.rejected", "errors": len(errors(exc.issues))}))
        return 1
    for issue in issues:
        print(issue, file=sys.stderr)
    log.info(json.dumps({"event": "content.loaded", **result.summary()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
