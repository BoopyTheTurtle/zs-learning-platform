"""AI drafts a module's summary and key terms from its pages (#243, AUT-03, CNT-03, ADR-0011).

A person with the instructor or content-owner role asks, and only the course's owner or a content
owner may (#305). Core reads the page text of the module's pages through the knowledge contract,
asks the gateway, drops every sentence and term that fails the validator (`summaries_service`),
and stores what survives as one `draft` summary with an open `module_summary` proposal. A content
owner decides. The AI never approves, publishes, or edits an approved summary.

Two short transactions, and none while the deck is read and the model works (#176). The call runs
to the end and is no job: it asks for at most eight sentences and twelve terms. A module whose
pages exceed the prompt's budget is asked page group by page group (as in question drafting), so
no page is cut; each group may return its share of the caps.
"""

import logging
import uuid
from collections import Counter
from math import ceil
from typing import Any

from sqlalchemy import Connection, Engine, Row, insert, select

from app import audit, courses_service
from app.config import Settings
from app.course_tables import proposals
from app.deck_client import DeckSource
from app.drafting_job_tables import drafting_jobs
from app.errors import DomainError
from app.gateway_client import Gateway, GatewayError
from app.identity import Principal
from app.proposals_service import proposal_view
from app.question_drafting import generation_info
from app.question_plan import groups as page_groups
from app.question_validator import MALFORMED, Rejected
from app.routes_audit import ai_enabled
from app.summaries_service import (
    AI_AUTHOR,
    MAX_SENTENCES,
    MAX_TERMS,
    check_item,
    context_of,
    drop_draft,
    file_proposal,
    from_model,
    read_deck,
    rejected_entry,
)
from app.summary_prompts import Share, known_version, messages, parse_summary
from app.summary_tables import module_summaries

log = logging.getLogger(__name__)


def _unavailable(detail: str) -> DomainError:
    return DomainError(503, "ai_unavailable", detail)


def _allowed(conn: Connection, principal: Principal, module_id: str) -> tuple[Row, Row]:
    """The module and course the caller may draft for, while the AI switch is on and no
    question-drafting job of the module runs."""
    module, course = courses_service.require_module(conn, principal, module_id)
    courses_service.require_owner(principal, course)
    if not ai_enabled(conn):
        raise DomainError(503, "ai_disabled", "the AI switch is off")
    active = conn.execute(
        select(drafting_jobs.c.id).where(
            drafting_jobs.c.module_id == module.id,
            drafting_jobs.c.status.in_(("queued", "running")),
        )
    ).first()
    if active is not None:
        raise DomainError(
            409, "drafting_in_progress", "a drafting job of this module is queued or running"
        )
    return module, course


def _ask(
    gateway: Gateway, settings: Settings, group, share: Share, quotes_only: bool
) -> tuple[list, list, Any]:
    chat = messages(
        settings.summary_prompt_version,
        group.deck,
        settings.question_draft_max_chars,
        share,
        quotes_only=quotes_only,
    )
    try:
        info = gateway.info()
        completion = gateway.chat(
            chat,
            group.deck.classification,
            max_tokens=settings.question_draft_max_tokens,
            reasoning_effort=settings.question_draft_reasoning_effort,
        )
    except GatewayError as exc:
        log.warning("summary drafting: %s", exc)
        raise _unavailable("the AI gateway did not give an answer") from None
    try:
        sentences, terms = parse_summary(completion.text)
    except ValueError:
        raise _unavailable("the AI gateway's answer was not a summary") from None
    return sentences, terms, info


def draft_summary(
    engine: Engine,
    principal: Principal,
    token: str,
    module_id: str,
    settings: Settings,
    deck_source: DeckSource,
    gateway: Gateway,
) -> dict[str, Any]:
    """Draft, validate, and store the summary of one module. Returns the contract's
    `SummaryDraftResult`."""
    if not known_version(settings.summary_prompt_version):
        raise _unavailable("CORE_SUMMARY_PROMPT_VERSION names no prompt")
    with engine.begin() as conn:
        module, course = _allowed(conn, principal, module_id)
    safety_critical = bool(course.safety_critical)
    deck = read_deck(deck_source, token, module)
    ctx = context_of(module, course, deck)
    parts, _ = page_groups(deck, ctx.first, ctx.last, settings.question_draft_max_chars)
    if not parts:
        raise DomainError(422, "deck_empty", "the module's pages have no text to draft from")
    share = Share(ceil(MAX_SENTENCES / len(parts)), ceil(MAX_TERMS / len(parts)))
    raw_sentences: list = []
    raw_terms: list = []
    info = None
    for group in parts:
        sentences, terms, info = _ask(gateway, settings, group, share, safety_critical)
        raw_sentences.extend(sentences)
        raw_terms.extend(terms)
    generation = generation_info(info, settings) | {
        "prompt_version": settings.summary_prompt_version
    }
    sent = [{"first": g.first, "last": g.last} for g in parts]
    with engine.begin() as conn:
        current, now_course = _allowed(conn, principal, module_id)
        if current.version_id != module.version_id or bool(now_course.safety_critical) != (
            safety_critical
        ):
            raise _unavailable("the module changed while the AI worked; ask again")
        return _store(conn, principal, current, ctx, raw_sentences, raw_terms, generation, sent)


def _screen(
    kind: str, raws: list, cap: int, ctx, safety_critical: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Counter]:
    """The items that pass the validator, in order and up to `cap`; the dropped ones; the codes."""
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    codes: Counter[str] = Counter()
    for raw in raws:
        try:
            if len(kept) >= cap:
                raise Rejected(MALFORMED)  # over the cap of the contract
            item = from_model(kind, raw, safety_critical)
            check_item(kind, item, ctx)
        except Rejected as exc:
            codes[exc.code] += 1
            dropped.append(rejected_entry(kind, exc.code, raw))
            continue
        kept.append(item)
    return kept, dropped, codes


def _store(
    conn: Connection,
    principal: Principal,
    module: Row,
    ctx,
    raw_sentences: list,
    raw_terms: list,
    generation: dict[str, Any],
    sent: list[dict[str, int]],
) -> dict[str, Any]:
    sentences, dropped_s, codes_s = _screen(
        "sentence", raw_sentences, MAX_SENTENCES, ctx, ctx.safety_critical
    )
    terms, dropped_t, codes_t = _screen("term", raw_terms, MAX_TERMS, ctx, ctx.safety_critical)
    codes = codes_s + codes_t
    rejected = dropped_s + dropped_t
    proposal = None
    replaced = None
    if sentences:  # a summary without a sentence is nothing to approve
        replaced = drop_draft(conn, principal, module.id, "replaced")
        summary_id = conn.execute(
            insert(module_summaries)
            .values(
                id=uuid.uuid4(),
                module_id=module.id,
                origin="ai",
                sentences=sentences,
                terms=terms,
                generation=generation,
                created_by=AI_AUTHOR,
            )
            .returning(module_summaries.c.id)
        ).scalar_one()
        proposal_id = file_proposal(conn, summary_id, module, AI_AUTHOR, "ai")
        proposal = _proposal_view(conn, proposal_id)
    audit.append(
        conn,
        principal.sub,
        "summary.draft",
        f"module/{module.id}",
        {
            "module_id": str(module.id),
            "sentences": len(sentences) if proposal else 0,
            "terms": len(terms) if proposal else 0,
            "rejected": dict(sorted(codes.items())),
            "pages_sent": sent,
            "quotes_only": ctx.safety_critical,
            "replaced": str(replaced) if replaced else None,
            "model": generation["model"],
            "provider": generation["provider"],
            "prompt_version": generation["prompt_version"],
            "locality": generation["locality"],
        },
    )
    return {
        "proposal": proposal,
        "rejected": rejected,
        "pages_sent": sent,
        "generation": generation,
    }


def _proposal_view(conn: Connection, proposal_id: uuid.UUID) -> dict[str, Any]:
    row = conn.execute(select(proposals).where(proposals.c.id == proposal_id)).one()
    return proposal_view(conn, row)
