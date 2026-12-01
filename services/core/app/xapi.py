"""Learning events as xAPI statements (#263, spec #216, INT-05, ADR-0012).

Core tells an operator's record store (an LRS) what learners do. Off by default: with no
`CORE_XAPI_ENDPOINT` nothing is written and nothing is sent.

Which events go out, and which stay in:

- Out: a module viewed (the learner's first slide of it), a test attempt submitted, a grade
  given to an answer, and a grade overridden by an instructor.
- In: practice attempts and their answers, tutor conversations, and the rule-based grade of a
  choice answer (the submitted attempt carries that result). Practice and tutor events hold the
  most personal learning traces, and they serve the learner only (ADR-0012).

Every statement names the actor by a pseudonym: a keyed hash of the user's ID under
`CORE_XAPI_ACTOR_SALT`, on the account home page `CORE_XAPI_ACTOR_HOMEPAGE`. No statement holds a
name, an e-mail address, the text of an answer, or a question. Activities are `urn:zs:` IDs.

Like grade return, an event first becomes a row of the outbox `xapi_outbox` in the transaction
that made it, so a record store that is down never blocks a learner. The worker
(`app.lti_worker`, kind `xapi`) posts the rows that are due and retries a failure with a growing
wait until it gives up. The statement's own ID makes a retry safe: a store ignores a statement
it holds.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import logging
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, Engine, Row, insert, select, update

from app.config import Settings, get_settings
from app.lti_services import PlatformHttp, PlatformUnreachable
from app.xapi_tables import xapi_outbox

log = logging.getLogger(__name__)

VERSION = "1.0.3"
BATCH = 50
# The wait after the first, second, ... failed try. A later try waits as long as the last.
BACKOFF_S = (60, 300, 900, 3600, 14400)
CLAIM_S = 600

ADL = "http://adlnet.gov/expapi/verbs/"
VERBS = {
    "module_viewed": ("http://id.tincanapi.com/verb/viewed", "viewed"),
    "attempt_submitted": (ADL + "completed", "completed"),
    "grade_given": (ADL + "scored", "scored"),
    "grade_overridden": ("urn:zs:xapi:verb:overrode-grade", "overrode the grade of"),
}
ACTIVITY_TYPES = {
    "module": "http://adlnet.gov/expapi/activities/module",
    "attempt": "http://adlnet.gov/expapi/activities/attempt",
    "answer": "http://adlnet.gov/expapi/activities/question",
}
EVALUATED_BY = "urn:zs:xapi:extension:evaluated-by"


def enabled(settings: Settings) -> bool:
    return bool(settings.xapi_endpoint)


def actor(settings: Settings, user_id: str) -> dict[str, Any]:
    """The learner as a pseudonym: the same user is the same name in every statement, and the
    name cannot be turned back into the user without the salt."""
    digest = hmac.new(
        settings.xapi_actor_salt.encode(), user_id.encode(), hashlib.sha256
    ).hexdigest()
    return {
        "objectType": "Agent",
        "account": {"homePage": settings.xapi_actor_homepage, "name": digest},
    }


def _activity(kind: str, key: Any) -> dict[str, Any]:
    return {
        "objectType": "Activity",
        "id": f"urn:zs:{kind}:{key}",
        "definition": {"type": ACTIVITY_TYPES[kind]},
    }


def _statement(
    settings: Settings,
    event: str,
    user_id: str,
    obj: dict[str, Any],
    parent: dict[str, Any] | None = None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    iri, display = VERBS[event]
    statement: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "actor": actor(settings, user_id),
        "verb": {"id": iri, "display": {"en": display}},
        "object": obj,
        "timestamp": dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds"),
    }
    if parent is not None:
        statement["context"] = {"contextActivities": {"parent": [parent]}}
    if result is not None:
        statement["result"] = result
    return statement


def _queue(conn: Connection, event: str, statement: dict[str, Any]) -> None:
    conn.execute(
        insert(xapi_outbox).values(id=uuid.UUID(statement["id"]), kind=event, statement=statement)
    )


def _scaled(score: Decimal | float | int) -> float:
    return round(float(score), 4)


# --- the four events -------------------------------------------------------------------------


def module_viewed(conn: Connection, learner_id: str, module_id: Any) -> None:
    """The learner's first slide of a module. Call it only when that view is new."""
    settings = get_settings()
    if not enabled(settings):
        return
    statement = _statement(settings, "module_viewed", learner_id, _activity("module", module_id))
    _queue(conn, "module_viewed", statement)


def attempt_submitted(conn: Connection, attempt: Row, result: Row) -> None:
    """A test attempt was submitted and scored once. `result` holds its status, score, pass state.
    A practice attempt sends nothing."""
    settings = get_settings()
    if not enabled(settings) or attempt.test_id is None:
        return
    body: dict[str, Any] = {"completion": True}
    if result.status == "final" and result.score_percent is not None:
        body["score"] = {"scaled": result.score_percent / 100, "min": 0, "max": 1}
        body["success"] = bool(result.passed)
    statement = _statement(
        settings,
        "attempt_submitted",
        attempt.learner_id,
        _activity("attempt", attempt.id),
        parent={
            "objectType": "Activity",
            "id": f"urn:zs:test:{attempt.test_id}",
        },
        result=body,
    )
    _queue(conn, "attempt_submitted", statement)


def grade_recorded(
    conn: Connection,
    attempt: Row,
    answer_id: Any,
    score: Decimal,
    evaluated_by: str,
    overridden: bool,
) -> None:
    """A grade was stored for an answer. It is an override when an instructor replaced a grade
    that stood. A practice attempt sends nothing."""
    settings = get_settings()
    if not enabled(settings) or attempt.test_id is None:
        return
    event = "grade_overridden" if overridden else "grade_given"
    statement = _statement(
        settings,
        event,
        attempt.learner_id,
        _activity("answer", answer_id),
        parent=_activity("attempt", attempt.id),
        result={
            "score": {"scaled": _scaled(score), "min": 0, "max": 1},
            "extensions": {EVALUATED_BY: evaluated_by},
        },
    )
    _queue(conn, event, statement)


# --- the worker's step -----------------------------------------------------------------------


def _headers(settings: Settings) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "X-Experience-API-Version": VERSION}
    if settings.xapi_key or settings.xapi_secret:
        token = base64.b64encode(f"{settings.xapi_key}:{settings.xapi_secret}".encode()).decode()
        headers["Authorization"] = "Basic " + token
    return headers


def _send_one(settings: Settings, http: PlatformHttp, row: Row) -> str | None:
    """Post one statement. Returns None on success, else a short code of what went wrong. The
    store's own words are dropped."""
    url = settings.xapi_endpoint.rstrip("/") + "/statements"
    try:
        # PUT with the statement's ID: a retry that the store already holds is a no-op.
        reply = http("PUT", f"{url}?statementId={row.id}", _headers(settings), None, row.statement)
    except PlatformUnreachable:
        return "store_unreachable"
    if 200 <= reply.status < 300 or reply.status == 409:  # 409: the store holds it already
        return None
    if reply.status in (401, 403):
        return "store_refused_credentials"
    if reply.status >= 500:
        return "store_unreachable"
    return "statement_refused"


def send_due(
    engine: Engine, settings: Settings, http: PlatformHttp, now: dt.datetime | None = None
) -> dict[str, int]:
    """Send the statements that are due; return how many were sent, will retry, or failed.
    Does nothing while no record store is configured. No transaction is open during a call."""
    counts = {"sent": 0, "retry": 0, "failed": 0}
    if not enabled(settings):
        return counts
    now = now or dt.datetime.now(dt.UTC)
    rows = xapi_outbox
    due = (
        select(rows.c.id)
        .where(rows.c.state == "pending", rows.c.next_try_at <= now)
        .order_by(rows.c.next_try_at, rows.c.created_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )
    with engine.begin() as conn:
        claimed = conn.execute(
            update(rows)
            .where(rows.c.id.in_(due))
            .values(
                tries=rows.c.tries + 1,
                last_tried_at=now,
                next_try_at=now + dt.timedelta(seconds=CLAIM_S),
            )
            .returning(rows)
        ).all()
    for row in sorted(claimed, key=lambda r: r.created_at):
        error = _send_one(settings, http, row)
        if error is None:
            values: dict[str, Any] = {"state": "sent", "sent_at": now, "last_error": None}
            counts["sent"] += 1
        else:
            gave_up = row.tries >= settings.xapi_max_tries
            wait = BACKOFF_S[min(row.tries, len(BACKOFF_S)) - 1]
            values = {
                "state": "failed" if gave_up else "pending",
                "last_error": error,
                "next_try_at": now + dt.timedelta(seconds=wait),
            }
            counts["failed" if gave_up else "retry"] += 1
            log.warning("xAPI statement %s: %s (try %s)", row.id, error, row.tries)
        with engine.begin() as conn:
            conn.execute(update(rows).where(rows.c.id == row.id).values(**values))
    return counts
