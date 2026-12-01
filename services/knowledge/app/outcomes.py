"""What the assistant and search leave behind for the quality loop (#247, ANA-03, SEC-09, SEC-23).

An answer outcome and a search event hold no user ID. The asker's `answer_id` is random and is the
only thing that links a rating to an outcome. The question text is kept only in a closed
deployment (learner questions stay `restricted`, so they never leave the local model) or for a demo
account; otherwise only the stems. Counts leave the service, never text. A document in a count is
named only to a reader who reaches it: clearance and audience (`app/access.py`).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Engine, delete, insert, text

from app.access import reach
from app.config import Settings
from app.identity import Principal
from app.scope import fold
from app.search import content_stems, short_tokens
from app.tables import answer_outcomes, search_events

log = logging.getLogger("knowledge.outcomes")

# The asker's highest role, most privileged first. Never an ID.
ROLE_ORDER = ("admin", "content_owner", "instructor", "learner")
REASONS = (
    "medic_level",
    "off_topic",
    "no_source",
    "invalid_answer",
    "answer_incomplete",
    "ai_unavailable",
)
DEFAULT_WINDOW_DAYS = 30
MAX_DOCUMENTS = 5


def terms_of(query: str) -> list[str]:
    """The normalized terms of a question or query: the stems of its content words and its
    capitalised abbreviations, diacritics folded, stop words dropped, sorted."""
    return sorted({*content_stems(query), *(fold(t) for t in short_tokens(query))})


def asker_role(principal: Principal) -> str:
    return next((r for r in ROLE_ORDER if r in principal.roles), "learner")


def keeps_question_text(settings: Settings, principal: Principal) -> bool:
    """SEC-23: a real learner's text is kept only where it never leaves the local model."""
    return settings.query_classification == "restricted" or principal.demo


def _purge(conn: Any, table: Any, settings: Settings) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=settings.outcome_retention_days)
    stale = table.c.at < cutoff
    if "eval_case" in table.c:
        stale = stale & table.c.eval_case.is_(False)  # a marked case stays until unmarked (#249)
    conn.execute(delete(table).where(stale))


@dataclass(frozen=True)
class OutcomeInput:
    status: str
    reason: str | None
    mode: str
    question: str
    language: str
    scope_document_id: uuid.UUID | None
    scope_page: int | None
    retrieved_classification: str | None


def record_outcome(
    engine: Engine, settings: Settings, principal: Principal, outcome: OutcomeInput
) -> uuid.UUID | None:
    """Store one outcome and return the asker's `answer_id`. A failure is logged and returns
    None: a broken store never blocks an answer."""
    terms = terms_of(outcome.question)
    answer_id = uuid.uuid4()
    try:
        with engine.begin() as conn:
            _purge(conn, answer_outcomes, settings)
            conn.execute(
                insert(answer_outcomes).values(
                    id=uuid.uuid4(),
                    answer_id=answer_id,
                    status=outcome.status,
                    reason=outcome.reason,
                    mode=outcome.mode,
                    topic=" ".join(terms),
                    stems=terms,
                    question=outcome.question if keeps_question_text(settings, principal) else None,
                    language=outcome.language,
                    asker_role=asker_role(principal),
                    scope_document_id=outcome.scope_document_id,
                    scope_page=outcome.scope_page,
                    retrieved_classification=outcome.retrieved_classification,
                )
            )
    except Exception:
        log.exception("answer outcome not stored")
        return None
    return answer_id


def record_search(engine: Engine, settings: Settings, query: str, result_count: int) -> None:
    """Store one search with its result count and normalized terms. Best effort."""
    try:
        with engine.begin() as conn:
            _purge(conn, search_events, settings)
            conn.execute(
                insert(search_events).values(
                    id=uuid.uuid4(), result_count=result_count, terms=terms_of(query)
                )
            )
    except Exception:
        log.exception("search event not stored")


# A rating, once, by whoever holds the answer_id, while the outcome is younger than the window.
RATE = text(
    """
    UPDATE answer_outcomes SET rating = :rating, rated_at = now()
    WHERE answer_id = :answer_id AND rating IS NULL
      AND at >= now() - make_interval(days => :days)
    RETURNING rating
    """
)
LOOK = text(
    """
    SELECT rating FROM answer_outcomes
    WHERE answer_id = :answer_id AND at >= now() - make_interval(days => :days)
    """
)


def rate(engine: Engine, settings: Settings, answer_id: uuid.UUID, rating: str) -> str:
    """'stored', 'already_rated', or 'not_found'."""
    args = {"answer_id": answer_id, "days": settings.rating_window_days}
    with engine.begin() as conn:
        if conn.execute(RATE, {**args, "rating": rating}).first() is not None:
            return "stored"
        return "already_rated" if conn.execute(LOOK, args).first() is not None else "not_found"


def window(settings: Settings, since: datetime | None) -> tuple[datetime, datetime]:
    """The window of a gap query: from `since` (default 30 days back, never before retention
    allows) to now."""
    until = datetime.now(UTC)
    floor = until - timedelta(days=settings.outcome_retention_days)
    start = since if since is not None else until - timedelta(days=DEFAULT_WINDOW_DAYS)
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    return max(start, floor), until


RANK = "CASE {c} WHEN 'restricted' THEN 3 WHEN 'internal' THEN 2 ELSE 1 END"
TOTALS = text(
    """
    SELECT count(*) AS answers,
           count(*) FILTER (WHERE status = 'refused' AND reason = ANY(:reasons)) AS refusals
    FROM answer_outcomes
    WHERE at >= :since AND at < :until
      AND (CAST(:document_id AS uuid) IS NULL OR scope_document_id = :document_id)
    """
)
TOPICS = text(
    """
    SELECT topic,
           count(*) FILTER (WHERE status = 'refused' AND reason = ANY(:reasons)) AS refusals,
           count(*) FILTER (WHERE rating = 'not_helpful') AS not_helpful
    FROM answer_outcomes
    WHERE at >= :since AND at < :until
      AND (CAST(:document_id AS uuid) IS NULL OR scope_document_id = :document_id)
    GROUP BY topic
    HAVING count(*) FILTER (WHERE status = 'refused' AND reason = ANY(:reasons)) >= :min_count
    ORDER BY refusals DESC, topic
    LIMIT :limit
    """
)
BY_REASON = text(
    """
    SELECT topic, reason, count(*) AS n
    FROM answer_outcomes
    WHERE at >= :since AND at < :until AND status = 'refused' AND reason = ANY(:reasons)
      AND topic = ANY(:topics)
      AND (CAST(:document_id AS uuid) IS NULL OR scope_document_id = :document_id)
    GROUP BY topic, reason
    ORDER BY topic, n DESC, reason
    """
)
DOCUMENTS = """
    SELECT o.topic, o.scope_document_id AS document_id, o.scope_page AS page, count(*) AS n
    FROM answer_outcomes o
    JOIN documents d ON d.id = o.scope_document_id
    WHERE o.at >= :since AND o.at < :until AND o.status = 'refused' AND o.reason = ANY(:reasons)
      AND o.topic = ANY(:topics)
      AND (CAST(:document_id AS uuid) IS NULL OR o.scope_document_id = :document_id)
      AND {reach}
    GROUP BY o.topic, o.scope_document_id, o.scope_page
    ORDER BY o.topic, n DESC, o.scope_document_id, o.scope_page NULLS FIRST
    """


def refusal_gaps(
    engine: Engine,
    settings: Settings,
    principal: Principal,
    *,
    since: datetime | None,
    reasons: list[str] | None,
    document_id: uuid.UUID | None,
    min_count: int,
    limit: int,
) -> dict:
    start, until = window(settings, since)
    args = {
        "since": start,
        "until": until,
        "reasons": list(reasons) if reasons else list(REASONS),
        "document_id": document_id,
    }
    with engine.connect() as conn:
        totals = conn.execute(TOTALS, args).one()
        topics = conn.execute(TOPICS, {**args, "min_count": min_count, "limit": limit}).all()
        keys = [t.topic for t in topics]
        by_reason: dict[str, list[dict]] = {}
        documents: dict[str, list[dict]] = {}
        if keys:
            for row in conn.execute(BY_REASON, {**args, "topics": keys}):
                by_reason.setdefault(row.topic, []).append({"reason": row.reason, "count": row.n})
            # A document is named only to a reader who reaches it (SEC-03, DOC-06).
            allowed = reach(principal, document="d.id", classification="d.classification")
            rows = conn.execute(
                text(DOCUMENTS.format(reach=allowed.sql)),
                {**args, "topics": keys, **allowed.params},
            )
            for row in rows:
                held = documents.setdefault(row.topic, [])
                if len(held) < MAX_DOCUMENTS:
                    held.append({"document_id": row.document_id, "page": row.page, "count": row.n})
    return {
        "since": start,
        "until": until,
        "total_answers": totals.answers,
        "total_refusals": totals.refusals,
        "topics": [
            {
                "topic": t.topic,
                "stems": t.topic.split(),
                "refusals": t.refusals,
                "by_reason": by_reason.get(t.topic, []),
                "not_helpful": t.not_helpful,
                "documents": documents.get(t.topic, []),
            }
            for t in topics
        ],
    }


EMPTY_TOTALS = text(
    """
    SELECT count(*) AS searches, count(*) FILTER (WHERE result_count = 0) AS empty
    FROM search_events WHERE at >= :since AND at < :until
    """
)
EMPTY_TERMS = text(
    """
    SELECT terms, count(*) AS n FROM search_events
    WHERE at >= :since AND at < :until AND result_count = 0
    GROUP BY terms HAVING count(*) >= :min_count
    ORDER BY n DESC, terms
    LIMIT :limit
    """
)


def empty_searches(
    engine: Engine, settings: Settings, *, since: datetime | None, min_count: int, limit: int
) -> dict:
    start, until = window(settings, since)
    args = {"since": start, "until": until}
    with engine.connect() as conn:
        totals = conn.execute(EMPTY_TOTALS, args).one()
        rows = conn.execute(EMPTY_TERMS, {**args, "min_count": min_count, "limit": limit}).all()
    return {
        "since": start,
        "until": until,
        "total_searches": totals.searches,
        "total_empty": totals.empty,
        "terms": [{"terms": list(r.terms), "searches": r.n} for r in rows],
    }


# --- Eval cases (#249, RAG-06) ---

# What a reader may see of an outcome: nothing that touched content above their clearance, and
# nothing scoped to a document above it. A scope whose document is gone reads as restricted.
_CLEARANCE = RANK.format(c="CAST(:clearance AS text)")
VISIBLE = f"""
      (o.retrieved_classification IS NULL
        OR {RANK.format(c="o.retrieved_classification")} <= {_CLEARANCE})
      AND (o.scope_document_id IS NULL
        OR {RANK.format(c="COALESCE(d.classification, 'restricted')")} <= {_CLEARANCE})
"""
OUTCOME_COLUMNS = """
    o.id, o.at, o.status, o.reason, o.mode, o.topic, o.stems, o.question, o.language,
    o.asker_role, o.scope_document_id, o.scope_page, o.rating, o.eval_case
"""
OUTCOMES = text(
    f"""
    SELECT {OUTCOME_COLUMNS}
    FROM answer_outcomes o LEFT JOIN documents d ON d.id = o.scope_document_id
    WHERE {VISIBLE}
      AND (o.at >= :since OR (:no_floor AND o.eval_case))
      AND (CAST(:eval_case AS boolean) IS NULL OR o.eval_case = :eval_case)
      AND (CAST(:topic AS text) IS NULL OR o.topic = :topic)
      AND (CAST(:kind AS text) IS NULL
           OR (:kind = 'refused' AND o.status = 'refused')
           OR (:kind = 'not_helpful' AND o.rating = 'not_helpful'))
      AND (o.status = 'refused' OR o.rating = 'not_helpful')
    ORDER BY o.at DESC, o.id
    LIMIT :limit
    """
)
ONE_OUTCOME = text(
    f"""
    SELECT {OUTCOME_COLUMNS}
    FROM answer_outcomes o LEFT JOIN documents d ON d.id = o.scope_document_id
    WHERE o.id = :id AND {VISIBLE}
    """
)
MARK = text("UPDATE answer_outcomes SET eval_case = :value WHERE id = :id")


def outcome_view(row: Any) -> dict:
    return {
        "id": row.id,
        "at": row.at,
        "status": row.status,
        "reason": row.reason,
        "mode": row.mode,
        "topic": row.topic,
        "stems": list(row.stems),
        "question": row.question,
        "language": row.language,
        "asker_role": row.asker_role,
        "scope": (
            None
            if row.scope_document_id is None
            else {"document_id": row.scope_document_id, "page": row.scope_page}
        ),
        "rating": row.rating,
        "eval_case": row.eval_case,
    }


def list_outcomes(
    engine: Engine,
    settings: Settings,
    principal: Principal,
    *,
    kind: str | None,
    eval_case: bool | None,
    topic: str | None,
    since: datetime | None,
    limit: int,
) -> list[dict]:
    """Refused and not-helpful outcomes, newest first, within the reader's clearance. Marked cases
    outlive retention, so a request for them with no `since` has no lower bound."""
    start, _ = window(settings, since)
    args = {
        "clearance": principal.clearance,
        "since": start,
        "no_floor": since is None and eval_case is True,
        "eval_case": eval_case,
        "topic": topic,
        "kind": kind,
        "limit": limit,
    }
    with engine.connect() as conn:
        return [outcome_view(r) for r in conn.execute(OUTCOMES, args)]


def set_eval_case(
    engine: Engine, principal: Principal, outcome_id: uuid.UUID, value: bool
) -> str | dict:
    """The outcome with its mark, or 'not_found' (also for one above the reader's clearance), or
    'question_not_stored'. Marking is idempotent."""
    args = {"id": outcome_id, "clearance": principal.clearance}
    with engine.begin() as conn:
        row = conn.execute(ONE_OUTCOME, args).first()
        if row is None:
            return "not_found"
        if value and row.question is None:
            return "question_not_stored"
        conn.execute(MARK, {"id": outcome_id, "value": value})
        row = conn.execute(ONE_OUTCOME, args).one()
    return outcome_view(row)


def marked_cases(engine: Engine, clearance: str, limit: int = 10_000) -> list[dict]:
    """Every marked outcome that holds a question text and sits within `clearance`, oldest
    first, for the export (#249)."""
    args = {
        "clearance": clearance,
        "since": datetime.min.replace(tzinfo=UTC),
        "no_floor": True,
        "eval_case": True,
        "topic": None,
        "kind": None,
        "limit": limit,
    }
    with engine.connect() as conn:
        found = [outcome_view(r) for r in conn.execute(OUTCOMES, args)]
    return sorted((o for o in found if o["question"]), key=lambda o: (o["at"], str(o["id"])))
