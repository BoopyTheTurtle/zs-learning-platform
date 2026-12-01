"""Questions of a module and their approval (ADR-0015, CNT-02, CNT-03, CNT-05, PRN-07).

A question starts as a `draft` with an open `question` proposal. Only a content owner's approval
sets it `approved`, and only approved questions reach a test. Editing an approved question
returns it to `draft` at the next version and opens a new proposal; withdrawing returns it to
`draft` at the same version. Approval, rejection, and withdrawal append an audit event in the
same transaction. Staff roles read every question (the route guards allow no other role).
"""

import uuid
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Connection, Row, delete, func, insert, select, update

from app import audit, grade_examples, medical_review
from app.course_tables import learning_modules, proposals
from app.courses_service import not_found, page_in_module, parse_uuid, require_module
from app.errors import DomainError
from app.identity import Principal
from app.question_tables import learning_answers, learning_questions
from app.scoring import point_weight

CHOICE = ("single", "multi")
AI_AUTHOR = "service:drafter"  # the author recorded on a draft the AI wrote


def unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


# --- rules ---------------------------------------------------------------------------------


def with_option_ids(options: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The server assigns an id to an option that has none."""
    return [{**o, "id": o.get("id") or uuid.uuid4().hex[:8]} for o in options]


def prepare(fields: dict[str, Any]) -> dict[str, Any]:
    """The fields with every option id set, so the rules and the columns see the same ids."""
    options = fields.get("options")
    return {**fields, "options": with_option_ids(options) if options else options}


def check_rules(fields: dict[str, Any]) -> None:
    """The type rules of the contract. Raises 422 when a question breaks one."""
    options, points = fields.get("options") or [], fields.get("expected_points") or []
    if not fields["text"]["lv"].strip():
        raise unprocessable("the Latvian question text is empty")
    if fields["type"] == "free_text":
        if options:
            raise unprocessable("a free-text question has no options")
        if not points:
            raise unprocessable("a free-text question needs at least one expected point")
        return
    if points:
        raise unprocessable("a choice question has no expected points")
    if len(options) < 2:
        raise unprocessable("a choice question needs at least two options")
    if len({o["id"] for o in options}) != len(options):
        raise unprocessable("option ids must be unique")
    correct = sum(1 for o in options if o["correct"])
    if fields["type"] == "single" and correct != 1:
        raise unprocessable("a single-choice question has exactly one correct option")
    if fields["type"] == "multi" and correct < 1:
        raise unprocessable("a multi-select question has at least one correct option")


def check_source(module: Row, source: dict[str, Any]) -> None:
    """The source names the module's linked version and a page that exists in it."""
    if (str(module.document_id), str(module.version_id)) != (
        str(source["document_id"]),
        str(source["version_id"]),
    ):
        raise unprocessable("the source must name the module's document and linked version")
    if not page_in_module(module, source["page"]):
        raise unprocessable("the source page is not one of the module's pages")


def with_weights(points: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Every expected point with its weight: one written before weights existed counts 1."""
    if points is None:
        return None
    return [{**point, "weight": point_weight(point)} for point in points]


def fields_of(row: Row) -> dict[str, Any]:
    """A stored question in the shape the write schemas use."""
    return {
        "type": row.type,
        "critical": row.critical,
        "tier": row.tier,
        "level": row.level,
        "text": row.text,
        "explanation": row.explanation,
        "options": row.options,
        "expected_points": with_weights(row.expected_points),
        "grader": row.grader,
        "source": {
            "document_id": str(row.source_document_id),
            "version_id": str(row.source_version_id),
            "page": row.source_page,
        },
        "topics": row.topics,
    }


def _columns(fields: dict[str, Any]) -> dict[str, Any]:
    """Validated fields as column values. Fields that do not fit the type are dropped."""
    choice = fields["type"] in CHOICE
    return {
        "type": fields["type"],
        "critical": fields["critical"],
        "tier": fields["tier"],
        "level": fields.get("level"),
        "text": fields["text"],
        "explanation": fields["explanation"],
        "options": fields["options"] if choice else None,
        "expected_points": None if choice else fields["expected_points"],
        "grader": fields["grader"],
        "source_document_id": UUID(str(fields["source"]["document_id"])),
        "source_version_id": UUID(str(fields["source"]["version_id"])),
        "source_page": fields["source"]["page"],
        "topics": fields["topics"],
    }


# --- shapes --------------------------------------------------------------------------------


def open_proposal(conn: Connection, question_id: UUID) -> Row | None:
    return conn.execute(
        select(proposals).where(
            proposals.c.kind == "question",
            proposals.c.target_id == question_id,
            proposals.c.status == "draft",
        )
    ).first()


def question_json(conn: Connection, row: Row) -> dict[str, Any]:
    proposal = open_proposal(conn, row.id)
    body = {
        "id": str(row.id),
        "module_id": str(row.module_id),
        "version": row.version,
        "status": row.status,
        "origin": row.origin,
        "proposal_id": str(proposal.id) if proposal else None,
        **fields_of(row),
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "approved_by": row.approved_by,
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
    }
    if row.options is not None:
        body["options"] = row.options
    else:
        del body["options"]
    if row.expected_points is None:
        del body["expected_points"]
    if row.generation is not None:
        body["generation"] = row.generation
    return body


def _load(conn: Connection, question_id: UUID, lock: bool = False) -> Row:
    query = select(learning_questions).where(learning_questions.c.id == question_id)
    row = conn.execute(query.with_for_update() if lock else query).first()
    if row is None:
        raise not_found()
    return row


def require_question(
    conn: Connection, principal: Principal, question_id: str, lock: bool = False
) -> tuple[Row, Row]:
    """The question and its module, under the module's visibility."""
    uid = parse_uuid(question_id)
    if uid is None:
        raise not_found()
    question = _load(conn, uid, lock)
    module, _ = require_module(conn, principal, str(question.module_id))
    return question, module


def list_questions(conn: Connection, module: Row, status: str | None) -> list[dict[str, Any]]:
    query = select(learning_questions).where(learning_questions.c.module_id == module.id)
    if status is not None:
        query = query.where(learning_questions.c.status == status)
    rows = conn.execute(query.order_by(learning_questions.c.created_at, learning_questions.c.id))
    return [question_json(conn, row) for row in rows]


# --- writes --------------------------------------------------------------------------------


def _file_proposal(conn: Connection, question: Row, module: Row, by: str, origin: str) -> None:
    conn.execute(
        insert(proposals).values(
            id=uuid.uuid4(),
            kind="question",
            origin=origin,
            proposed_by=by,
            target_id=question.id,
            course_id=module.course_id,
            module_id=module.id,
        )
    )


def create_question(
    conn: Connection,
    principal: Principal,
    module: Row,
    fields: dict[str, Any],
    *,
    ai_draft: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """File a draft with an open proposal. `ai_draft` is the generation record of a draft the
    AI wrote (#102): the question then has origin `ai` and the AI service as its author, and
    `principal` (who asked for the draft) is the audit actor, not the author."""
    fields = prepare(fields)
    check_rules(fields)
    check_source(module, fields["source"])
    question_id = uuid.uuid4()
    conn.execute(
        insert(learning_questions).values(
            id=question_id,
            module_id=module.id,
            origin="human" if ai_draft is None else "ai",
            created_by=principal.sub if ai_draft is None else AI_AUTHOR,
            generation=ai_draft,
            **_columns(fields),
        )
    )
    question = _load(conn, question_id)
    if ai_draft is None:
        _file_proposal(conn, question, module, principal.sub, "human")
    else:
        _file_proposal(conn, question, module, AI_AUTHOR, "ai")
    return question_json(conn, question)


def edit_question(
    conn: Connection, principal: Principal, question: Row, module: Row, changes: dict[str, Any]
) -> dict[str, Any]:
    """Apply the fields a PATCH set. An approved question returns to draft at the next version."""
    fields = {**fields_of(question), **changes}
    if "free_text" in (question.type, changes.get("type")) and changes.get("type") != question.type:
        # Moving to or from free text brings its own options or points; the old ones go.
        fields["options"] = changes.get("options")
        fields["expected_points"] = changes.get("expected_points")
    fields = prepare(fields)
    check_rules(fields)
    check_source(module, fields["source"])
    was_approved = question.status == "approved"
    conn.execute(
        update(learning_questions)
        .where(learning_questions.c.id == question.id)
        .values(
            **_columns(fields),
            status="draft",
            version=question.version + 1 if was_approved else question.version,
            approved_by=None,
            approved_at=None,
            updated_at=func.now(),
        )
    )
    # An example belongs to the expected points it judged (#235).
    grade_examples.drop_if_points_changed(
        conn,
        principal.sub,
        question.id,
        question.expected_points,
        _columns(fields)["expected_points"],
    )
    proposal = open_proposal(conn, question.id)
    if proposal is None:
        _file_proposal(conn, question, module, principal.sub, "human")
    else:
        medical_review.clear(conn, proposal.id)  # no changed text passes on an old approval (#244)
    return question_json(conn, _load(conn, question.id))


def discard_question(conn: Connection, principal: Principal, question: Row) -> None:
    """Remove a draft that was never approved and never answered; its proposal is rejected."""
    answered = conn.execute(
        select(learning_answers.c.id).where(learning_answers.c.question_id == question.id).limit(1)
    ).first()
    if question.ever_approved or answered is not None:
        raise DomainError(409, "question_in_use", "withdraw this question instead of deleting it")
    conn.execute(
        update(proposals)
        .where(
            proposals.c.kind == "question",
            proposals.c.target_id == question.id,
            proposals.c.status == "draft",
        )
        .values(
            status="rejected",
            decided_by=principal.sub,
            decided_at=func.now(),
            decision_note="discarded",
        )
    )
    conn.execute(delete(learning_questions).where(learning_questions.c.id == question.id))


def withdraw_question(conn: Connection, principal: Principal, question: Row) -> dict[str, Any]:
    """The owner's answer to a problem report: back to draft, same version, new proposal."""
    if question.status != "approved":
        raise DomainError(409, "not_approved", "the question is already a draft")
    module = conn.execute(
        select(learning_modules).where(learning_modules.c.id == question.module_id)
    ).one()
    conn.execute(
        update(learning_questions)
        .where(learning_questions.c.id == question.id)
        .values(status="draft", approved_by=None, approved_at=None, updated_at=func.now())
    )
    _file_proposal(conn, question, module, principal.sub, "human")
    audit.append(
        conn,
        principal.sub,
        "question.withdraw",
        f"question/{question.id}",
        {"question_id": str(question.id), "version": question.version},
    )
    return question_json(conn, _load(conn, question.id))


def approve_question(
    conn: Connection, principal: Principal, proposal: Row, *, medical: str = "not_required"
) -> None:
    """The content owner's approval of the proposal's question at its current version (CNT-02).

    `medical` is the state of the medical review (#244, ADR-0011). While it is `pending` the
    approval is audited and the question stays a draft until the medical reviewer approves."""
    question = _load(conn, proposal.target_id, lock=True)
    if medical != "pending":
        publish_question(conn, question, principal.sub)
    else:
        _check_stored(conn, question)
    audit.append(
        conn,
        principal.sub,
        "question.approve",
        f"question/{question.id}",
        {
            "question_id": str(question.id),
            "version": question.version,
            "approver": principal.sub,
            "proposal": str(proposal.id),
            "medical_review": medical,
        },
    )


def _check_stored(conn: Connection, question: Row) -> None:
    module = conn.execute(
        select(learning_modules).where(learning_modules.c.id == question.module_id)
    ).one()
    fields = fields_of(question)
    check_rules(fields)
    check_source(module, fields["source"])


def publish_question(conn: Connection, question: Row, approver: str) -> None:
    """Set the question `approved`, with the content owner who approved it (CNT-02)."""
    _check_stored(conn, question)
    conn.execute(
        update(learning_questions)
        .where(learning_questions.c.id == question.id)
        .values(
            status="approved",
            ever_approved=True,
            approved_by=approver,
            approved_at=func.now(),
            updated_at=func.now(),
        )
    )


def question_of(conn: Connection, proposal: Row) -> dict[str, Any] | None:
    """The question a proposal is about, as it stands now; None once it was discarded."""
    row = conn.execute(
        select(learning_questions).where(learning_questions.c.id == proposal.target_id)
    ).first()
    return question_json(conn, row) if row else None
