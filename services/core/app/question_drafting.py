"""AI drafts questions for a module from its deck (#102, AUT-02, ADR-0003, ADR-0011).

A person with the instructor or content-owner role asks; nothing runs by itself and no learner
path reaches this module. Core reads the deck text through the knowledge contract, asks the
gateway for the requested number of questions (#240: a count, levels, a page range, or a seed
question steer the run; a deck over the prompt budget is drafted range by range, so every page is
sent), and stores each draft that passes the validator as a `draft` question with an open
`question` proposal. A content owner decides on each one.
The AI never approves, publishes, or edits an approved question: this module only inserts
drafts. The call appends one `question.draft` audit event with the counts and the model,
provider, and prompt version.
"""

import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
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
from app.question_plan import LEVELS, Group, Slot, seed_target_level, share, slots
from app.question_plan import groups as page_groups
from app.question_prompts import (
    Seed,
    Steer,
    known_version,
    messages,
    parse_questions,
    states_level,
    steers,
    takes_outcomes,
)
from app.question_schemas import QuestionDraftRequest
from app.question_tables import learning_questions
from app.question_validator import DUPLICATE, Rejected, normalize, validate
from app.routes_audit import ai_enabled

log = logging.getLogger(__name__)

MAX_EXISTING_SENT = 200  # the newest question texts the prompt lists; the duplicate check sees all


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


def _existing_questions(conn: Connection, module: Row) -> list[str]:
    """The Latvian texts of every question of the module, draft and approved, oldest first."""
    rows = conn.execute(
        select(learning_questions.c.text)
        .where(learning_questions.c.module_id == module.id)
        .order_by(learning_questions.c.created_at, learning_questions.c.id)
    )
    return [" ".join(str(row.text.get("lv", "")).split()) for row in rows]


def _seed_of(conn: Connection, module: Row, request: QuestionDraftRequest) -> Seed | None:
    """The seed question as the prompt shows it. It must belong to this module (else 422)."""
    if request.seed is None:
        return None
    row = conn.execute(
        select(learning_questions).where(
            learning_questions.c.id == request.seed.question_id,
            learning_questions.c.module_id == module.id,
        )
    ).first()
    if row is None:
        raise DomainError(422, "seed_not_in_module", "the seed is no question of this module")
    if row.type == "free_text":
        detail = [p["lv"] for p in row.expected_points or []]
    else:
        detail = [
            o["text"]["lv"] + (" (correct)" if o.get("correct") else "") for o in row.options or []
        ]
    return Seed(
        type=row.type,
        level=row.level,
        text=row.text["lv"],
        topics=list(row.topics or []),
        direction=request.seed.direction,
        target_level=seed_target_level(row.level, request.seed.direction),
        detail=detail,
    )


def _count_and_free(request: QuestionDraftRequest, settings: Settings, seed: Seed | None):
    if seed is not None:
        count = request.count or 1
        return count, count if seed.type == "free_text" else 0
    count = request.count or settings.question_draft_count
    free = request.free_text_count
    if free is None:
        free = min(settings.question_draft_free_text, count)
    if free > count:
        raise DomainError(422, "free_text_exceeds_count", "free_text_count is above the count")
    return count, free


def _requested_pages(request: QuestionDraftRequest, module: Row, deck: Deck) -> tuple[int, int]:
    """The pages this run drafts from: the module's pages (its range, #241, else the whole
    document), narrowed by the request. A request outside the module's pages answers 422."""
    pages = courses_service.module_pages(module)
    first, last = pages if pages is not None else (1, deck.last_page)
    if request.pages is None:
        return first, last
    if request.pages.first < first or request.pages.last > last:
        raise DomainError(422, "pages_out_of_module", "the page range is outside the module")
    return request.pages.first, request.pages.last


def _ask(
    gateway: Gateway,
    settings: Settings,
    group: Group,
    mine: list[Slot],
    seed: Seed | None,
    existing: list[str],
    outcomes: str | None,
) -> tuple[list, GatewayInfo]:
    """The model's drafts for one page group, and the gateway's description."""
    free = sum(1 for slot in mine if slot.free_text)
    levels = Counter(slot.level for slot in mine)
    chat, _ = messages(
        settings.question_prompt_version,
        group.deck,
        len(mine),
        free,
        settings.question_draft_max_chars,
        outcomes,
        Steer(levels=dict(levels), seed=seed, existing=existing),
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
        log.warning("question drafting: %s", exc)
        raise _unavailable("the AI gateway did not give an answer") from None
    try:
        return parse_questions(completion.text), info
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


@dataclass(frozen=True)
class Outcome:
    """What the run asked for and sent, for the validator and the response."""

    plan: list[Slot]
    sent: list[dict[str, int]]
    not_sent: list[int]
    requested: tuple[int, int]
    seeded: bool


def precheck(
    engine: Engine,
    principal: Principal,
    module_id: str,
    settings: Settings,
    request: QuestionDraftRequest | None,
) -> None:
    """The checks that need no model and no deck: the prompt, the roles, the AI switch, the
    seed, the counts. A job runs them before it is created, so a bad request answers at once
    (#242)."""
    request = request or QuestionDraftRequest()
    _check_prompt(settings, request)
    with engine.begin() as conn:
        module = _allowed_module(conn, principal, module_id)
        seed = _seed_of(conn, module, request)
        _check_pages(request, module)
    _count_and_free(request, settings, seed)


def _check_pages(request: QuestionDraftRequest, module: Row) -> None:
    """A requested range outside the module's pages answers 422 before a job is filed."""
    if request.pages is None:
        return
    pages = courses_service.module_pages(module)
    first, last = pages if pages is not None else (1, module.page_count)
    if request.pages.first < first or request.pages.last > last:
        raise DomainError(422, "pages_out_of_module", "the page range is outside the module")


def _check_prompt(settings: Settings, request: QuestionDraftRequest) -> None:
    version = settings.question_prompt_version
    if not known_version(version):
        raise _unavailable("CORE_QUESTION_PROMPT_VERSION names no prompt")
    if (request.levels or request.seed) and not steers(version):
        raise DomainError(
            422, "prompt_cannot_steer", f"prompt version {version} takes no levels or seed"
        )


def draft_questions(
    engine: Engine,
    principal: Principal,
    token: str,
    module_id: str,
    settings: Settings,
    deck_source: DeckSource,
    gateway: Gateway,
    request: QuestionDraftRequest | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Draft, validate, and store the questions of one module. Returns the contract's result.

    Two short transactions, and none while the deck is read and the model works (#176): a slow
    model holds no database connection and no lock. The second transaction checks again what
    the first one checked, because minutes may have passed. `progress(total, done)` reports the
    page groups asked so far (#242).
    """
    request = request or QuestionDraftRequest()
    _check_prompt(settings, request)
    with engine.begin() as conn:
        module = _allowed_module(conn, principal, module_id)
        seed = _seed_of(conn, module, request)
        existing = _existing_questions(conn, module)
    deck = _read_deck(deck_source, token, module)
    count, free_text = _count_and_free(request, settings, seed)
    first, last = _requested_pages(request, module, deck)
    parts, not_sent = page_groups(deck, first, last, settings.question_draft_max_chars)
    if not parts:
        raise DomainError(422, "deck_empty", "the requested pages have no text to draft from")
    # Every group gets at least one question, so no page goes unread: a long deck can raise the
    # count above what was asked.
    plan = slots(
        max(count, len(parts)),
        free_text,
        [seed.target_level] if seed else sorted(request.levels or LEVELS),
        free=(seed.type == "free_text") if seed else None,
    )
    raw_questions: list = []
    info = None
    if progress:
        progress(len(parts), 0)
    for index, group in enumerate(parts):
        raw, info = _ask(
            gateway,
            settings,
            group,
            share(plan, index, len(parts)),
            seed,
            existing[-MAX_EXISTING_SENT:],
            module.outcomes,
        )
        raw_questions.extend(raw)
        if progress:
            progress(len(parts), index + 1)
    generation = generation_info(info, settings)
    outcome = Outcome(
        plan=plan,
        sent=[{"first": g.first, "last": g.last} for g in parts],
        not_sent=not_sent,
        requested=(first, last),
        seeded=seed is not None,
    )
    with engine.begin() as conn:
        current = _allowed_module(conn, principal, module_id)
        if current.version_id != module.version_id:
            raise _unavailable("the module's document changed while the AI worked; ask again")
        return _store(conn, principal, current, settings, deck, raw_questions, outcome, generation)


def _rejected_entry(code: str, raw: Any) -> dict[str, Any]:
    """One dropped draft for the instructor: the page it cited and the start of its text."""
    source = raw.get("source") if isinstance(raw, dict) else None
    page = source.get("page") if isinstance(source, dict) else None
    text = raw.get("text") if isinstance(raw, dict) else None
    return {
        "code": code,
        "page": page if isinstance(page, int) and not isinstance(page, bool) else None,
        "text": text.strip()[:300] if isinstance(text, str) and text.strip() else None,
    }


def _store(
    conn: Connection,
    principal: Principal,
    module: Row,
    settings: Settings,
    deck: Deck,
    raw_questions: list,
    outcome: Outcome,
    generation: dict[str, Any],
) -> dict[str, Any]:
    """Store the drafts that pass the validator, their proposals, and one audit event."""
    version = settings.question_prompt_version
    outcomes_sent = bool(module.outcomes) and takes_outcomes(version)
    asked = len(outcome.plan)
    free_left = sum(1 for slot in outcome.plan if slot.free_text)
    choice_left = asked - free_left
    rejected: Counter[str] = Counter()
    rejected_drafts: list[dict[str, Any]] = []
    # Drafts and approved questions alike: a fresh read, because minutes may have passed.
    seen = {normalize(text) for text in _existing_questions(conn, module)}
    filed: list[dict[str, Any]] = []
    for raw in raw_questions:
        kind = raw.get("type") if isinstance(raw, dict) else None
        if (kind == "free_text" and free_left <= 0) or (
            kind in ("single", "multi") and choice_left <= 0
        ):
            continue  # more of this kind than the run asks for, neither stored nor counted
        try:
            draft = validate(
                raw,
                deck,
                module.page_count,
                require_level=states_level(version),
                require_topics=steers(version),
                pages=outcome.requested,
            )
            key = normalize(draft.fields["text"]["lv"])
            if key in seen:
                raise Rejected(DUPLICATE)  # a question the module has, or one this run made
        except Rejected as exc:
            rejected[exc.code] += 1
            rejected_drafts.append(_rejected_entry(exc.code, raw))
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
        # The one place a draft enters the queue. In a safety-critical course its proposal needs
        # a medical reviewer too (#244, ADR-0011): `medical_review` reads that from the question's
        # origin and the course, so nothing is stored for it here.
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
            "requested": asked,
            "drafted": len(filed),
            "rejected": dict(sorted(rejected.items())),
            "pages_sent": outcome.sent,
            "pages_not_sent": outcome.not_sent,
            "seeded": outcome.seeded,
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
        "rejected_drafts": rejected_drafts,
        "pages_sent": outcome.sent,
        "pages_not_sent": outcome.not_sent,
        "generation": generation,
    }


def _proposal_of(conn: Connection, question: dict[str, Any]) -> dict[str, Any]:
    proposal_id = UUID(question["proposal_id"])
    row = conn.execute(select(proposals).where(proposals.c.id == proposal_id)).one()
    return proposal_view(conn, row)
