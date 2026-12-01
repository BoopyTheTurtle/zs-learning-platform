"""A module's summary and key terms: the validator, the learner view, edit, approval, and
withdrawal (#243, AUT-03, CNT-03, CNT-04, ADR-0011, PRN-07).

A summary is study material beyond the slides. Each sentence and each key term is tied to a verbatim
quote and a page of the module. The AI drafts it (`summary_drafting`); a content owner approves,
edits, or discards it. Only an `approved` summary reaches a learner. A module has at most one
approved row and at most one draft row: a new draft never touches the approved text, which stays
shown until the new one is approved.

In a safety-critical course (ADR-0011) the summary is the quotes themselves: `text` and
`definition` are null, so no model sentence reaches a learner. A summary is allowed there because
the model writes none of what a learner reads; it only chooses quotes and names terms, and a
content owner still approves them.
"""

import uuid
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, delete, func, insert, select, update

from app import audit, courses_service, questions_service
from app.course_tables import learning_courses, learning_modules, proposals
from app.deck_client import Deck, DeckForbidden, DeckSource
from app.errors import DomainError
from app.identity import Principal
from app.knowledge_client import KnowledgeUnavailable, UnknownDocument
from app.latvian import is_latvian
from app.question_validator import (
    MALFORMED,
    PAGE_OUT_OF_RANGE,
    QUOTE_NOT_FOUND,
    SOURCE_PAGE_MISSING,
    Rejected,
    normalize,
    quoted,
)
from app.summary_tables import module_summaries

MAX_SENTENCES = 8
MAX_TERMS = 12
MAX_QUOTE = 600
MAX_TEXT = 400
MAX_TERM = 80
MODEL_TEXT_NOT_ALLOWED = "model_text_not_allowed"
AI_AUTHOR = questions_service.AI_AUTHOR


# --- the validator -------------------------------------------------------------------------


@dataclass(frozen=True)
class Context:
    """What an item is checked against: the deck, the module's pages, and the course's kind."""

    deck: Deck
    last_page: int  # the last page of the module's linked version
    first: int  # the module's pages
    last: int
    safety_critical: bool


def context_of(module: Row, course: Row, deck: Deck) -> Context:
    pages = courses_service.module_pages(module)
    first, last = pages if pages is not None else (1, deck.last_page)
    last_page = module.page_count if module.page_count is not None else deck.last_page
    return Context(deck, last_page, first, last, bool(course.safety_critical))


def _bilingual_ok(value: Any, limit: int, *, latvian: bool = True) -> None:
    """A stored `BilingualText`: Latvian present and short, English short."""
    if not isinstance(value, dict):
        raise Rejected(MALFORMED)
    lv, en = value.get("lv"), value.get("en", "")
    if not isinstance(lv, str) or not lv.strip() or not isinstance(en, str):
        raise Rejected(MALFORMED)
    if len(lv.strip()) > limit or len(en.strip()) > limit:
        raise Rejected(MALFORMED)
    if latvian and not is_latvian(lv):
        raise Rejected(MALFORMED)


def check_item(kind: str, item: Any, ctx: Context) -> None:
    """Raise `Rejected` with the code of the first rule a stored sentence or term breaks."""
    if not isinstance(item, dict):
        raise Rejected(MALFORMED)
    quote, page = item.get("quote"), item.get("page")
    if not isinstance(quote, str) or not quote.strip() or len(quote.strip()) > MAX_QUOTE:
        raise Rejected(MALFORMED)
    if isinstance(page, bool) or not isinstance(page, int):
        raise Rejected(MALFORMED)
    if not 1 <= page <= ctx.last_page:
        raise Rejected(SOURCE_PAGE_MISSING)
    if not ctx.first <= page <= ctx.last:
        raise Rejected(PAGE_OUT_OF_RANGE)
    if not quoted(quote, ctx.deck.page_text(page)):
        raise Rejected(QUOTE_NOT_FOUND)
    spoken = "text" if kind == "sentence" else "definition"
    if ctx.safety_critical:
        if item.get(spoken) is not None:
            raise Rejected(MODEL_TEXT_NOT_ALLOWED)  # the quote is the sentence (ADR-0011)
        if kind == "term":
            _bilingual_ok(item.get("term"), MAX_TERM, latvian=False)
            if normalize(item["term"]["lv"]) not in normalize(quote):
                raise Rejected(MALFORMED)  # the term must itself stand in its quote
        return
    if kind == "term":
        _bilingual_ok(item.get("term"), MAX_TERM)
    if item.get(spoken) is not None:
        _bilingual_ok(item[spoken], MAX_TEXT)


def from_model(kind: str, raw: Any, safety_critical: bool) -> dict[str, Any]:
    """One entry of the model's answer in the stored shape. `Rejected` when it is not usable."""
    if not isinstance(raw, dict):
        raise Rejected(MALFORMED)
    spoken = "text" if kind == "sentence" else "definition"
    value = raw.get(spoken)
    if safety_critical:
        if isinstance(value, str) and value.strip():
            raise Rejected(MODEL_TEXT_NOT_ALLOWED)
        value = None
    else:
        if not isinstance(value, str) or not value.strip():
            raise Rejected(MALFORMED)
        value = {"lv": value.strip(), "en": ""}
    quote = raw.get("quote")
    item: dict[str, Any] = {
        spoken: value,
        "quote": quote.strip() if isinstance(quote, str) else quote,
        "page": raw.get("page"),
    }
    if kind == "term":
        term = raw.get("term")
        if not isinstance(term, str) or not term.strip():
            raise Rejected(MALFORMED)
        item["term"] = {"lv": term.strip(), "en": ""}
    return item


def rejected_entry(kind: str, code: str, raw: Any) -> dict[str, Any]:
    """One dropped sentence or term for the instructor: its page and the start of its text."""
    page = raw.get("page") if isinstance(raw, dict) else None
    label = None
    if isinstance(raw, dict):
        for key in ("text", "term", "quote"):
            value = raw.get(key)
            if isinstance(value, str) and value.strip():
                label = value.strip()[:300]
                break
    return {
        "item": kind,
        "code": code,
        "page": page if isinstance(page, int) and not isinstance(page, bool) else None,
        "text": label,
    }


# --- reading -------------------------------------------------------------------------------


def read_deck(deck_source: DeckSource, token: str, module: Row) -> Deck:
    try:
        deck = deck_source.read(token, module.version_id)
    except UnknownDocument:
        raise DomainError(404, "deck_not_found", "the module's document version is gone") from None
    except DeckForbidden:
        raise DomainError(
            403, "deck_not_readable", "only the uploader or a curator may read the deck text"
        ) from None
    except KnowledgeUnavailable:
        raise DomainError(503, "ai_unavailable", "the knowledge service did not answer") from None
    if not deck.chunks:
        raise DomainError(422, "deck_empty", "the module's document has no text to check against")
    return deck


def open_proposal(conn: Connection, summary_id: UUID) -> Row | None:
    return conn.execute(
        select(proposals).where(
            proposals.c.kind == "module_summary",
            proposals.c.target_id == summary_id,
            proposals.c.status == "draft",
        )
    ).first()


def summary_json(conn: Connection, row: Row) -> dict[str, Any]:
    """The staff view (`ModuleSummary`)."""
    proposal = open_proposal(conn, row.id) if row.status == "draft" else None
    body = {
        "id": str(row.id),
        "module_id": str(row.module_id),
        "version": row.version,
        "status": row.status,
        "origin": row.origin,
        "proposal_id": str(proposal.id) if proposal else None,
        "sentences": row.sentences,
        "terms": row.terms,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "approved_by": row.approved_by,
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
    }
    if row.generation is not None:
        body["generation"] = row.generation
    return body


def summary_of(conn: Connection, proposal: Row) -> dict[str, Any] | None:
    """The summary a proposal is about, as it stands now."""
    row = conn.execute(
        select(module_summaries).where(module_summaries.c.id == proposal.target_id)
    ).first()
    return summary_json(conn, row) if row else None


def _say(value: dict[str, Any] | None, lang: str) -> str | None:
    return None if value is None else value.get(lang) or value["lv"]


def view_of(module: Row, row: Row, lang: str) -> dict[str, Any]:
    """The approved summary as a learner reads it (`ModuleSummaryView`)."""

    def source(page: int) -> dict[str, Any]:
        return {
            "document_id": str(module.document_id),
            "version_id": str(module.version_id),
            "page": page,
        }

    return {
        "module_id": str(row.module_id),
        "version": row.version,
        "approved_at": row.approved_at.isoformat(),
        "sentences": [
            {"text": _say(s["text"], lang), "quote": s["quote"], "source": source(s["page"])}
            for s in row.sentences
        ],
        "terms": [
            {
                "term": _say(t["term"], lang),
                "definition": _say(t["definition"], lang),
                "quote": t["quote"],
                "source": source(t["page"]),
            }
            for t in row.terms
        ],
    }


def approved_view(
    conn: Connection, principal: Principal, module_id: str, lang: str
) -> dict[str, Any]:
    """The module's approved summary; 404 when it has none (a draft never shows, CNT-03)."""
    module, _ = courses_service.require_module(conn, principal, module_id)
    row = conn.execute(
        select(module_summaries).where(
            module_summaries.c.module_id == module.id, module_summaries.c.status == "approved"
        )
    ).first()
    if row is None:
        raise courses_service.not_found()
    return view_of(module, row, lang)


# --- writes --------------------------------------------------------------------------------


def _load(conn: Connection, summary_id: str, *, lock: bool = False) -> Row:
    uid = courses_service.parse_uuid(summary_id)
    query = select(module_summaries).where(module_summaries.c.id == uid)
    row = None if uid is None else conn.execute(query.with_for_update() if lock else query).first()
    if row is None:
        raise courses_service.not_found()
    return row


def _module_of(conn: Connection, module_id: UUID) -> Row:
    return conn.execute(select(learning_modules).where(learning_modules.c.id == module_id)).one()


def _course_of(conn: Connection, module: Row) -> Row:
    return conn.execute(
        select(learning_courses).where(learning_courses.c.id == module.course_id)
    ).one()


def file_proposal(
    conn: Connection, summary_id: UUID, module: Row, by: str, origin: str
) -> uuid.UUID:
    proposal_id = uuid.uuid4()
    conn.execute(
        insert(proposals).values(
            id=proposal_id,
            kind="module_summary",
            origin=origin,
            proposed_by=by,
            target_id=summary_id,
            course_id=module.course_id,
            module_id=module.id,
        )
    )
    return proposal_id


def drop_draft(conn: Connection, principal: Principal, module_id: UUID, note: str) -> UUID | None:
    """Remove the module's draft summary and reject its open proposal with `note`. Returns the
    id of the proposal it rejected."""
    row = conn.execute(
        select(module_summaries)
        .where(module_summaries.c.module_id == module_id, module_summaries.c.status == "draft")
        .with_for_update()
    ).first()
    if row is None:
        return None
    open_one = open_proposal(conn, row.id)
    if open_one is not None:
        conn.execute(
            update(proposals)
            .where(proposals.c.id == open_one.id)
            .values(
                status="rejected",
                decided_by=principal.sub,
                decided_at=func.now(),
                decision_note=note,
            )
        )
    conn.execute(delete(module_summaries).where(module_summaries.c.id == row.id))
    return open_one.id if open_one is not None else None


def edit(
    conn: Connection,
    principal: Principal,
    token: str,
    deck_source: DeckSource,
    summary_id: str,
    changes: dict[str, Any],
) -> dict[str, Any]:
    """Replace the sentences, the terms, or both. The validator checks every item of the request.

    A draft keeps its open proposal. An approved summary returns to `draft`, its version rises,
    and a new proposal opens; it leaves the module page until it is approved again.
    """
    row = _load(conn, summary_id, lock=True)
    module, course = courses_service.require_module(conn, principal, str(row.module_id))
    courses_service.require_owner(principal, course)
    ctx = context_of(module, course, read_deck(deck_source, token, module))
    for kind, key in (("sentence", "sentences"), ("term", "terms")):
        for index, item in enumerate(changes.get(key) or []):
            try:
                check_item(kind, item, ctx)
            except Rejected as exc:
                raise questions_service.unprocessable(f"{key}[{index}]: {exc.code}") from None
    values: dict[str, Any] = {k: v for k, v in changes.items() if v is not None}
    if row.status == "draft":
        conn.execute(
            update(module_summaries)
            .where(module_summaries.c.id == row.id)
            .values(**values, updated_at=func.now())
        )
    else:
        drop_draft(conn, principal, row.module_id, "replaced")
        conn.execute(
            update(module_summaries)
            .where(module_summaries.c.id == row.id)
            .values(
                **values,
                status="draft",
                version=row.version + 1,
                approved_by=None,
                approved_at=None,
                updated_at=func.now(),
            )
        )
        file_proposal(conn, row.id, module, principal.sub, "human")
    return summary_json(conn, _load(conn, summary_id))


def approve(
    conn: Connection,
    principal: Principal,
    proposal: Row,
    token: str,
    deck_source: DeckSource,
) -> None:
    """Show the summary on the module page (CNT-03). Every quote must still be on its page."""
    row = _load(conn, str(proposal.target_id), lock=True)
    module = _module_of(conn, row.module_id)
    course = _course_of(conn, module)
    ctx = context_of(module, course, read_deck(deck_source, token, module))
    for kind, items in (("sentence", row.sentences), ("term", row.terms)):
        for index, item in enumerate(items):
            try:
                check_item(kind, item, ctx)
            except Rejected as exc:
                raise questions_service.unprocessable(
                    f"{kind} {index + 1}: {exc.code}; edit or discard the summary"
                ) from None
    conn.execute(
        delete(module_summaries).where(
            module_summaries.c.module_id == row.module_id,
            module_summaries.c.status == "approved",
            module_summaries.c.id != row.id,
        )
    )
    conn.execute(
        update(module_summaries)
        .where(module_summaries.c.id == row.id)
        .values(
            status="approved",
            approved_by=principal.sub,
            approved_at=func.now(),
            updated_at=func.now(),
        )
    )
    audit.append(
        conn,
        principal.sub,
        "summary.approve",
        f"summary/{row.id}",
        {
            "summary_id": str(row.id),
            "module_id": str(row.module_id),
            "version": row.version,
            "approver": principal.sub,
            "proposal": str(proposal.id),
        },
    )


def discard(conn: Connection, proposal: Row) -> None:
    """The content owner rejected the proposal: the draft goes with it."""
    conn.execute(delete(module_summaries).where(module_summaries.c.id == proposal.target_id))


def withdraw(conn: Connection, principal: Principal, summary_id: str) -> dict[str, Any]:
    """Pull an approved summary back to a draft, unchanged, with a new proposal."""
    row = _load(conn, summary_id, lock=True)
    module, _ = courses_service.require_module(conn, principal, str(row.module_id))
    if row.status != "approved":
        raise DomainError(409, "not_approved", "the summary is already a draft")
    drop_draft(conn, principal, row.module_id, "replaced")
    conn.execute(
        update(module_summaries)
        .where(module_summaries.c.id == row.id)
        .values(status="draft", approved_by=None, approved_at=None, updated_at=func.now())
    )
    file_proposal(conn, row.id, module, principal.sub, "human")
    audit.append(
        conn,
        principal.sub,
        "summary.withdraw",
        f"summary/{row.id}",
        {"summary_id": str(row.id), "module_id": str(row.module_id), "version": row.version},
    )
    return summary_json(conn, _load(conn, summary_id))
