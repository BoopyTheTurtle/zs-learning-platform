"""Course publication through proposals (ADR-0003, ADR-0015, CNT-02, PRN-07).

Publishing is one act with one actor: a content owner approves a `course_publication`
proposal. No instructor, administrator, or AI path sets a course to `published`. Approval,
rejection, and unpublish append an audit event in the same transaction. The question kind
arrives with #102; until then a proposal of that kind answers 501.
"""

import uuid
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Connection, Row, func, insert, select, update

from app import audit
from app.course_tables import learning_courses, proposals
from app.courses_service import modules_of, parse_uuid, require_course
from app.errors import DomainError
from app.identity import Principal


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


def publication_blocker(conn: Connection, course_id: UUID) -> str | None:
    """Why the course cannot be published now, or None.

    A course needs at least one module. The contract also asks for an approved question in
    every module; the question tables arrive with #102, which adds that check here.
    """
    if not modules_of(conn, course_id):
        return "the course has no modules"
    return None


def list_proposals(
    conn: Connection,
    kind: str | None,
    status: str,
    course_id: UUID | None,
    module_id: UUID | None,
) -> list[dict[str, Any]]:
    query = select(proposals).where(proposals.c.status == status)
    if kind is not None:
        query = query.where(proposals.c.kind == kind)
    if course_id is not None:
        query = query.where(proposals.c.course_id == course_id)
    if module_id is not None:
        query = query.where(proposals.c.module_id == module_id)
    rows = conn.execute(query.order_by(proposals.c.created_at.desc(), proposals.c.id))
    return [proposal_json(row) for row in rows]


def propose_publication(conn: Connection, principal: Principal, course_id: str) -> dict[str, Any]:
    course = require_course(conn, principal, course_id)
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
    if row.kind != "course_publication":
        raise HTTPException(status_code=501, detail="not implemented yet")
    return row


def _decide(
    conn: Connection, row: Row, principal: Principal, status: str, note: str | None
) -> dict:
    conn.execute(
        update(proposals)
        .where(proposals.c.id == row.id)
        .values(status=status, decided_by=principal.sub, decided_at=func.now(), decision_note=note)
    )
    return proposal_json(conn.execute(select(proposals).where(proposals.c.id == row.id)).one())


def approve(
    conn: Connection, principal: Principal, proposal_id: str, note: str | None
) -> dict[str, Any]:
    row = _locked_draft(conn, proposal_id)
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


def reject(
    conn: Connection, principal: Principal, proposal_id: str, note: str | None
) -> dict[str, Any]:
    row = _locked_draft(conn, proposal_id)
    audit.append(
        conn,
        principal.sub,
        "proposal.reject",
        f"proposal/{row.id}",
        {"kind": row.kind, "course": str(row.course_id)},
    )
    return _decide(conn, row, principal, "rejected", note)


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
