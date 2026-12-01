"""Course publication through proposals (ADR-0003, ADR-0015, CNT-02, PRN-07).

Publishing is one act with one actor: a content owner approves a `course_publication`
proposal. No instructor, administrator, or AI path sets a course to `published`. Approval,
rejection, and unpublish append an audit event in the same transaction. The question kind
is decided here too (#104): a content owner's approval sets the question `approved`. A person
files a question through `POST /v1/modules/{id}/questions`; the AI filing path arrives with #102.
In a safety-critical course an AI-drafted question needs a medical reviewer's approval as well
(#244, ADR-0011); `medical_review` holds the rule.
"""

import uuid
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Connection, Row, func, insert, select, update

from app import audit, medical_review, questions_service, summaries_service
from app.course_tables import learning_courses, proposals
from app.courses_service import modules_of, parse_uuid, require_course, require_owner
from app.deck_client import DeckSource
from app.errors import DomainError
from app.identity import Principal
from app.question_tables import learning_questions

# Roles that read the whole queue; a caller with neither is a medical reviewer (#244).
QUEUE_ROLES = frozenset({"instructor", "content_owner"})


def proposal_json(row: Row) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "status": row.status,
        "origin": row.origin,
        "proposed_by": row.proposed_by,
        "target_id": str(row.target_id),
        "course_id": str(row.course_id),
        "module_id": str(row.module_id) if row.module_id else None,
        "created_at": row.created_at.isoformat(),
        "decided_by": row.decided_by,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "decision_note": row.decision_note,
    }


def proposal_view(conn: Connection, row: Row) -> dict[str, Any]:
    """A proposal; a question proposal carries the question as it stands now."""
    body = proposal_json(row)
    if row.kind == "question":
        question = questions_service.question_of(conn, row)
        if question is not None:
            body["question"] = question
            if question.get("generation"):
                body["generation"] = question["generation"]
    elif row.kind == "module_summary":
        summary = summaries_service.summary_of(conn, row)
        if summary is not None:
            body["summary"] = summary
            if summary.get("generation"):
                body["generation"] = summary["generation"]
    body["medical_review"] = medical_review.review_of(conn, row)
    return body


def publication_blocker(conn: Connection, course_id: UUID) -> str | None:
    """Why the course cannot be published now, or None.

    A course needs at least one module, and every module needs an approved question.
    """
    modules = modules_of(conn, course_id)
    if not modules:
        return "the course has no modules"
    with_questions = {
        row.module_id
        for row in conn.execute(
            select(learning_questions.c.module_id).where(
                learning_questions.c.module_id.in_([m.id for m in modules]),
                learning_questions.c.status == "approved",
            )
        )
    }
    if any(m.id not in with_questions for m in modules):
        return "every module needs an approved question"
    return None


def list_proposals(
    conn: Connection,
    principal: Principal,
    kind: str | None,
    status: str,
    course_id: UUID | None,
    module_id: UUID | None,
    medical: str | None = None,
) -> list[dict[str, Any]]:
    """The queue. A caller who is only a medical reviewer gets the proposals that need a medical
    review and nothing else (#244)."""
    query = select(proposals).where(proposals.c.status == status)
    if kind is not None:
        query = query.where(proposals.c.kind == kind)
    if course_id is not None:
        query = query.where(proposals.c.course_id == course_id)
    if module_id is not None:
        query = query.where(proposals.c.module_id == module_id)
    reviewer_only = not principal.roles & QUEUE_ROLES
    if reviewer_only or medical is not None:
        query = query.where(proposals.c.kind == "question")
    rows = conn.execute(query.order_by(proposals.c.created_at.desc(), proposals.c.id))
    views = [proposal_view(conn, row) for row in rows]
    if reviewer_only:
        views = [v for v in views if v["medical_review"]["required"]]
    if medical is not None:
        views = [v for v in views if v["medical_review"]["state"] == medical]
    return views


def propose_publication(conn: Connection, principal: Principal, course_id: str) -> dict[str, Any]:
    course = require_course(conn, principal, course_id)
    require_owner(principal, course)  # only the owner or a content owner asks (#305)
    if course.status == "published":
        raise DomainError(409, "course_published", "the course is already published")
    blocker = publication_blocker(conn, course.id)
    if blocker is not None:
        raise HTTPException(status_code=422, detail=blocker)
    open_request = conn.execute(
        select(proposals.c.id).where(
            proposals.c.course_id == course.id,
            proposals.c.kind == "course_publication",
            proposals.c.status == "draft",
        )
    ).first()
    if open_request is not None:
        raise DomainError(409, "already_proposed", "the course already waits for a decision")
    proposal_id = uuid.uuid4()
    conn.execute(
        insert(proposals).values(
            id=proposal_id,
            kind="course_publication",
            origin="human",
            proposed_by=principal.sub,
            target_id=course.id,
            course_id=course.id,
        )
    )
    return proposal_json(conn.execute(select(proposals).where(proposals.c.id == proposal_id)).one())


def _locked_draft(conn: Connection, proposal_id: str) -> Row:
    uid = parse_uuid(proposal_id)
    row = (
        None
        if uid is None
        else conn.execute(select(proposals).where(proposals.c.id == uid).with_for_update()).first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="not found")
    if row.status != "draft":
        raise DomainError(409, "not_draft", "the proposal is no longer a draft")
    return row


def _decide(
    conn: Connection, row: Row, principal: Principal, status: str, note: str | None
) -> dict:
    conn.execute(
        update(proposals)
        .where(proposals.c.id == row.id)
        .values(status=status, decided_by=principal.sub, decided_at=func.now(), decision_note=note)
    )
    return proposal_view(
        conn, conn.execute(select(proposals).where(proposals.c.id == row.id)).one()
    )


def approve(
    conn: Connection,
    principal: Principal,
    proposal_id: str,
    note: str | None,
    token: str = "",
    deck_source: DeckSource | None = None,
) -> dict[str, Any]:
    row = _locked_draft(conn, proposal_id)
    if row.kind == "question" and medical_review.is_required(conn, row):
        return _approve_with_review(conn, principal, row, note)
    if row.kind == "question":
        questions_service.approve_question(conn, principal, row)
        return _decide(conn, row, principal, "approved", note)
    if row.kind == "module_summary":
        if deck_source is None:
            raise DomainError(503, "ai_unavailable", "no deck source to check the quotes")
        summaries_service.approve(conn, principal, row, token, deck_source)
        return _decide(conn, row, principal, "approved", note)
    blocker = publication_blocker(conn, row.course_id)
    if blocker is not None:
        raise HTTPException(status_code=422, detail=blocker)
    conn.execute(
        update(learning_courses)
        .where(learning_courses.c.id == row.course_id)
        .values(
            status="published",
            published_at=func.now(),
            published_by=principal.sub,
            updated_at=func.now(),
        )
    )
    audit.append(
        conn, principal.sub, "course.publish", f"course/{row.course_id}", {"proposal": str(row.id)}
    )
    return _decide(conn, row, principal, "approved", note)


def _view(conn: Connection, proposal_id: UUID) -> dict[str, Any]:
    return proposal_view(
        conn, conn.execute(select(proposals).where(proposals.c.id == proposal_id)).one()
    )


def _approve_with_review(
    conn: Connection, principal: Principal, row: Row, note: str | None
) -> dict[str, Any]:
    """The content owner's half of a question that needs the medical reviewer too (#244)."""
    if row.decided_by is not None:
        raise DomainError(409, "already_approved", "a content owner has approved this version")
    if row.medical_approved_by == principal.sub:
        raise DomainError(409, "same_approver", "you gave the medical approval of this proposal")
    question = conn.execute(
        select(learning_questions).where(learning_questions.c.id == row.target_id)
    ).first()
    if question is None:
        raise HTTPException(status_code=404, detail="not found")
    reviewed = medical_review.holds_approval(row, question)
    questions_service.approve_question(
        conn, principal, row, medical="approved" if reviewed else "pending"
    )
    if reviewed:
        return _decide(conn, row, principal, "approved", note)
    conn.execute(
        update(proposals)
        .where(proposals.c.id == row.id)
        .values(decided_by=principal.sub, decided_at=func.now(), decision_note=note)
    )
    return _view(conn, row.id)


def _newest_of_question(conn: Connection, row: Row) -> bool:
    newest = conn.execute(
        select(proposals.c.id)
        .where(proposals.c.kind == "question", proposals.c.target_id == row.target_id)
        .order_by(proposals.c.created_at.desc(), proposals.c.id.desc())
        .limit(1)
    ).scalar_one()
    return newest == row.id


def medical_approve(conn: Connection, principal: Principal, proposal_id: str) -> dict[str, Any]:
    """The medical reviewer's approval of an AI-drafted question in a safety-critical course
    (#244, ADR-0011). It publishes the question when a content owner has approved already."""
    uid = parse_uuid(proposal_id)
    row = (
        None
        if uid is None
        else conn.execute(select(proposals).where(proposals.c.id == uid).with_for_update()).first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="not found")
    if row.status == "rejected":
        raise DomainError(409, "not_draft", "the proposal was rejected")
    question = conn.execute(
        select(learning_questions).where(learning_questions.c.id == row.target_id).with_for_update()
    ).first()
    if question is None or not medical_review.is_required(conn, row, question):
        raise DomainError(
            409, "medical_review_not_required", "this proposal follows the one-approval rule"
        )
    if row.status == "approved" and (
        question.status != "approved" or not _newest_of_question(conn, row)
    ):
        # An approval from before the rule counts only while it is the question's latest.
        raise DomainError(409, "not_draft", "the question has a newer proposal")
    if row.decided_by == principal.sub:
        raise DomainError(409, "same_approver", "you gave the content owner's approval")
    if medical_review.holds_approval(row, question):
        raise DomainError(409, "already_approved", "a medical reviewer has approved this version")
    medical_review.record(conn, row.id, principal.sub, question.version)
    audit.append(
        conn,
        principal.sub,
        "question.medical_approve",
        f"question/{question.id}",
        {
            "question_id": str(question.id),
            "version": question.version,
            "reviewer": principal.sub,
            "proposal": str(row.id),
        },
    )
    if row.status == "draft" and row.decided_by is not None:
        questions_service.publish_question(conn, question, row.decided_by)
        conn.execute(update(proposals).where(proposals.c.id == row.id).values(status="approved"))
    return _view(conn, row.id)


def reject(
    conn: Connection, principal: Principal, proposal_id: str, note: str | None
) -> dict[str, Any]:
    row = _locked_draft(conn, proposal_id)
    if "content_owner" not in principal.roles and not medical_review.is_required(conn, row):
        # A medical reviewer rejects only what waits for a medical review (#244).
        raise HTTPException(status_code=403, detail="role not permitted")
    audit.append(
        conn,
        principal.sub,
        "proposal.reject",
        f"proposal/{row.id}",
        {"kind": row.kind, "course": str(row.course_id)},
    )
    if row.kind == "question":
        medical_review.clear(conn, row.id)  # a rejection clears the approvals given so far
    decided = _decide(conn, row, principal, "rejected", note)
    if row.kind == "module_summary":
        summaries_service.discard(conn, row)  # the owner discarded it: the draft goes too
        decided.pop("summary", None)
    return decided


def unpublish(conn: Connection, principal: Principal, course_id: str) -> Row:
    course = require_course(conn, principal, course_id)
    if course.status != "published":
        raise DomainError(409, "not_published", "the course is already a draft")
    conn.execute(
        update(learning_courses)
        .where(learning_courses.c.id == course.id)
        .values(status="draft", published_at=None, published_by=None, updated_at=func.now())
    )
    audit.append(conn, principal.sub, "course.unpublish", f"course/{course.id}", {})
    return conn.execute(select(learning_courses).where(learning_courses.c.id == course.id)).one()
