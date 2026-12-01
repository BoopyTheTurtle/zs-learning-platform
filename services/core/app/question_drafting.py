"""AI drafts questions for a module from its deck (#102, AUT-02, ADR-0003, ADR-0011).

A person with the instructor or content-owner role asks; nothing runs by itself and no learner
path reaches this module. Core reads the deck text through the knowledge contract, asks the
gateway for the configured number of questions, and stores each draft that passes the validator
as a `draft` question with an open `question` proposal. A content owner decides on each one.
The AI never approves, publishes, or edits an approved question: this module only inserts
drafts. The call appends one `question.draft` audit event with the counts and the model,
provider, and prompt version.
"""

import logging
from collections import Counter
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, Row, select

from app import audit, courses_service, questions_service
from app.config import Settings
from app.course_tables import proposals
from app.deck_client import Deck, DeckForbidden, DeckSource
from app.errors import DomainError
from app.gateway_client import Gateway, GatewayError, GatewayInfo
from app.identity import Principal
from app.knowledge_client import KnowledgeUnavailable, UnknownDocument
from app.proposals_service import proposal_view
from app.question_prompts import (
    known_version,
    messages,
    parse_questions,
    states_level,
    takes_outcomes,
)
from app.question_validator import MALFORMED, Rejected, normalize, validate
from app.routes_audit import ai_enabled

log = logging.getLogger(__name__)


def _unavailable(detail: str) -> DomainError:
    return DomainError(503, "ai_unavailable", detail)


def generation_info(info: GatewayInfo, settings: Settings) -> dict[str, Any]:
    """What produced the drafts, as the contract's `GenerationInfo`."""
    if info.showcase:
        locality = "hosted_showcase"
    elif info.locality == "local":
        locality = "local"
    else:
        raise _unavailable("the gateway runs on a provider core cannot label")
    return {
        "model": info.model,
        "model_version": None,
        "provider": info.provider,
        "prompt_version": settings.question_prompt_version,
        "locality": locality,
    }


def _read_deck(deck_source: DeckSource, token: str, module: Row) -> Deck:
    try:
        deck = deck_source.read(token, module.version_id)
    except UnknownDocument:
        raise DomainError(404, "deck_not_found", "the module's document version is gone") from None
    except DeckForbidden:
        raise DomainError(
            403, "deck_not_readable", "only the uploader or a curator may read the deck text"
        ) from None
    except KnowledgeUnavailable:
        raise _unavailable("the knowledge service did not answer") from None
    if not deck.chunks:
        raise DomainError(422, "deck_empty", "the module's document has no text to draft from")
    return deck


def _ask(
    gateway: Gateway, settings: Settings, deck: Deck, outcomes: str | None
) -> tuple[list, GatewayInfo, int]:
    """The model's drafts, the gateway's description, and the last deck page the prompt holds."""
    chat, last_page = messages(
        settings.question_prompt_version,
        deck,
        settings.question_draft_count,
        settings.question_draft_free_text,
        settings.question_draft_max_chars,
        outcomes,
    )
    try:
        info = gateway.info()
        completion = gateway.chat(
            chat,
            deck.classification,
            max_tokens=settings.question_draft_max_tokens,
            reasoning_effort=settings.question_draft_reasoning_effort,
        )
    except GatewayError as exc:
        log.warning("question drafting: %s", exc)
        raise _unavailable("the AI gateway did not give an answer") from None
    try:
        return parse_questions(completion.text), info, last_page
    except ValueError:
        raise _unavailable("the AI gateway's answer was not a list of questions") from None


def _allowed_module(conn: Connection, principal: Principal, module_id: str) -> Row:
    """The module the caller may draft for, while the AI switch is on. Drafting adds questions to
    the course, so only its owner or a content owner asks (#305)."""
    module, course = courses_service.require_module(conn, principal, module_id)
    courses_service.require_owner(principal, course)
    if not ai_enabled(conn):
        raise DomainError(503, "ai_disabled", "the AI switch is off")
    return module


def draft_questions(
    engine: Engine,
    principal: Principal,
    token: str,
    module_id: str,
    settings: Settings,
    deck_source: DeckSource,
    gateway: Gateway,
) -> dict[str, Any]:
    """Draft, validate, and store the questions of one module. Returns the contract's result.

    Two short transactions, and none while the deck is read and the model works (#176): a slow
    model holds no database connection and no lock. The second transaction checks again what
    the first one checked, because minutes may have passed.
    """
    with engine.begin() as conn:
        module = _allowed_module(conn, principal, module_id)
    if not known_version(settings.question_prompt_version):
        raise _unavailable("CORE_QUESTION_PROMPT_VERSION names no prompt")
    deck = _read_deck(deck_source, token, module)
    raw_questions, info, pages_sent = _ask(gateway, settings, deck, module.outcomes)
    generation = generation_info(info, settings)
    with engine.begin() as conn:
        current = _allowed_module(conn, principal, module_id)
        if current.version_id != module.version_id:
            raise _unavailable("the module's document changed while the AI worked; ask again")
        return _store(
            conn, principal, current, settings, deck, raw_questions, pages_sent, generation
        )


def _store(
    conn: Connection,
    principal: Principal,
    module: Row,
    settings: Settings,
    deck: Deck,
    raw_questions: list,
    pages_sent: int,
    generation: dict[str, Any],
) -> dict[str, Any]:
    """Store the drafts that pass the validator, their proposals, and one audit event."""
    outcomes_sent = bool(module.outcomes) and takes_outcomes(settings.question_prompt_version)
    choice_left = settings.question_draft_count - settings.question_draft_free_text
    free_left = settings.question_draft_free_text
    rejected: Counter[str] = Counter()
    seen: set[str] = set()
    filed: list[dict[str, Any]] = []
    with_level = states_level(settings.question_prompt_version)
    for raw in raw_questions:
        kind = raw.get("type") if isinstance(raw, dict) else None
        if (kind == "free_text" and free_left <= 0) or (
            kind in ("single", "multi") and choice_left <= 0
        ):
            continue  # more of this kind than the setting asks for, neither stored nor counted
        try:
            draft = validate(raw, deck, module.page_count, require_level=with_level)
            key = normalize(draft.fields["text"]["lv"])
            if key in seen:
                raise Rejected(MALFORMED)  # the same question twice
        except Rejected as exc:
            rejected[exc.code] += 1
            continue
        seen.add(key)
        if draft.fields["type"] == "free_text":
            free_left -= 1
        else:
            choice_left -= 1
        fields = {
            "critical": False,
            "tier": "CLS",
            "topics": [],
            **draft.fields,
            "source": {
                "document_id": str(module.document_id),
                "version_id": str(module.version_id),
                "page": draft.page,
            },
        }
        question = questions_service.create_question(
            conn,
            principal,
            module,
            fields,
            ai_draft={**generation, "source_quote": draft.quote},
        )
        filed.append(question)

    rejected_list = [{"code": code, "count": n} for code, n in sorted(rejected.items())]
    audit.append(
        conn,
        principal.sub,
        "question.draft",
        f"module/{module.id}",
        {
            "module_id": str(module.id),
            "requested": settings.question_draft_count,
            "drafted": len(filed),
            "rejected": dict(sorted(rejected.items())),
            "pages_sent": pages_sent,
            "outcomes_sent": outcomes_sent,
            "model": generation["model"],
            "provider": generation["provider"],
            "prompt_version": generation["prompt_version"],
            "locality": generation["locality"],
        },
    )
    return {
        "proposals": [_proposal_of(conn, q) for q in filed],
        "rejected": rejected_list,
        "generation": generation,
    }


def _proposal_of(conn: Connection, question: dict[str, Any]) -> dict[str, Any]:
    proposal_id = UUID(question["proposal_id"])
    row = conn.execute(select(proposals).where(proposals.c.id == proposal_id)).one()
    return proposal_view(conn, row)
