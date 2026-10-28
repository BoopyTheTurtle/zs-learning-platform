"""Audit events behind a seam. Approvals, revocations, and supersessions each emit one (ADR-0003,
SEC-25). The default sink writes a JSON line. Core owns the hash-chained log; a sink that posts
events to it replaces this one by configuration, and no route changes.
"""

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol

from fastapi import Depends

from app.config import Settings, get_settings

log = logging.getLogger("knowledge.audit")


@dataclass(frozen=True)
class AuditEvent:
    action: str  # version.approve, version.revoke, version.supersede
    actor: str  # pseudonymous ID, or service:<name>
    target: str  # the version ID
    detail: dict[str, Any]  # coded values only; no names or free text
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    # A sink that retries uses this to stay idempotent.
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))


class AuditSink(Protocol):
    def emit(self, event: AuditEvent) -> None: ...


class LogAuditSink:
    def emit(self, event: AuditEvent) -> None:
        log.info(
            json.dumps(
                {
                    "event": "audit",
                    "event_id": event.event_id,
                    "action": event.action,
                    "actor": event.actor,
                    "target": event.target,
                    "detail": event.detail,
                    "occurred_at": event.occurred_at.isoformat(),
                }
            )
        )


AUDIT_SINKS: dict[str, Callable[[Settings], AuditSink]] = {"log": lambda settings: LogAuditSink()}


def build_audit_sink(settings: Settings) -> AuditSink:
    try:
        return AUDIT_SINKS[settings.audit_sink](settings)
    except KeyError:
        raise RuntimeError(f"unknown KNOWLEDGE_AUDIT_SINK {settings.audit_sink!r}") from None


def get_audit_sink(settings: Annotated[Settings, Depends(get_settings)]) -> AuditSink:
    return build_audit_sink(settings)


def emit_safely(sink: AuditSink, event: AuditEvent) -> None:
    """The change has committed; a failing sink must not turn it into an error. The event goes to
    the error log instead, where an operator can replay it."""
    try:
        sink.emit(event)
    except Exception:
        log.exception(
            "audit sink failed; replay by hand: %s %s %s", event.action, event.actor, event.target
        )
