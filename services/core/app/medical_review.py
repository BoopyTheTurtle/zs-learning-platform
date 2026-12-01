"""The medical reviewer's part in a question proposal (ADR-0011, CNT-03, PRN-07, #244).

In a safety-critical course an AI-drafted question reaches learners only when two different
people have approved the same version: a content owner and a user with the role
`medical_reviewer`, in either order. A hand-written question, and every question of a course
that is not safety-critical, keeps the one-approval rule. A module summary needs no medical
review: in a safety-critical course it carries the source's own quotes and no model sentence
(#243), so approved content decides by construction.

The reviewer's approval lives on the proposal: who, when, and the question version. The
content owner's first approval of a proposal that waits for the reviewer sets `decided_by` and
`decided_at` while the proposal stays a draft. An edit of the question clears both. A course's
`medical_review` is derived here, never stored by a caller.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, and_, exists, func, select, update

from app.course_tables import learning_courses, learning_modules, proposals
from app.question_tables import learning_questions

ROLE = "medical_reviewer"

NOT_REQUIRED = {
    "required": False,
    "state": "not_required",
    "approved_by": None,
    "approved_at": None,
    "question_version": None,
}


def _safety_critical(conn: Connection, course_id: UUID) -> bool:
    return bool(
        conn.execute(
            select(learning_courses.c.safety_critical).where(learning_courses.c.id == course_id)
        ).scalar_one_or_none()
    )


def _question(conn: Connection, proposal: Row) -> Row | None:
    return conn.execute(
        select(learning_questions).where(learning_questions.c.id == proposal.target_id)
    ).first()


def is_required(conn: Connection, proposal: Row, question: Row | None = None) -> bool:
    """An AI-drafted question in a safety-critical course. A discarded question counts by the
    proposal's origin."""
    if proposal.kind != "question":
        return False
    question = question if question is not None else _question(conn, proposal)
    origin = question.origin if question is not None else proposal.origin
    return origin == "ai" and _safety_critical(conn, proposal.course_id)


def holds_approval(proposal: Row, question: Row | None) -> bool:
    """The reviewer approved the question's current version on this proposal."""
    return (
        proposal.medical_approved_by is not None
        and question is not None
        and proposal.medical_question_version == question.version
    )


def review_of(conn: Connection, proposal: Row) -> dict[str, Any]:
    """The proposal's `medical_review` object of the contract."""
    question = _question(conn, proposal) if proposal.kind == "question" else None
    if not is_required(conn, proposal, question):
        return dict(NOT_REQUIRED)
    approved = holds_approval(proposal, question)
    return {
        "required": True,
        "state": "approved" if approved else "pending",
        "approved_by": proposal.medical_approved_by if approved else None,
        "approved_at": proposal.medical_approved_at.isoformat() if approved else None,
        "question_version": proposal.medical_question_version if approved else None,
    }


def clear(conn: Connection, proposal_id: UUID) -> None:
    """Drop both approvals of an open proposal: its question changed (#244)."""
    conn.execute(
        update(proposals)
        .where(proposals.c.id == proposal_id, proposals.c.status == "draft")
        .values(
            decided_by=None,
            decided_at=None,
            decision_note=None,
            medical_approved_by=None,
            medical_approved_at=None,
            medical_question_version=None,
        )
    )


def record(conn: Connection, proposal_id: UUID, reviewer: str, version: int) -> None:
    conn.execute(
        update(proposals)
        .where(proposals.c.id == proposal_id)
        .values(
            medical_approved_by=reviewer,
            medical_approved_at=func.now(),
            medical_question_version=version,
        )
    )


def course_state(conn: Connection, course: Row) -> str:
    """`approved` when the course is safety-critical, has an approved AI-drafted question, and
    every such question holds a medical approval of its current version; else `not_performed`."""
    if not course.safety_critical:
        return "not_performed"
    reviewed = exists().where(
        proposals.c.kind == "question",
        proposals.c.target_id == learning_questions.c.id,
        proposals.c.medical_approved_by.is_not(None),
        proposals.c.medical_question_version == learning_questions.c.version,
    )
    row = conn.execute(
        select(
            func.count().label("total"),
            func.count().filter(reviewed).label("reviewed"),
        )
        .select_from(learning_questions)
        .join(learning_modules, learning_modules.c.id == learning_questions.c.module_id)
        .where(
            and_(
                learning_modules.c.course_id == course.id,
                learning_questions.c.status == "approved",
                learning_questions.c.origin == "ai",
            )
        )
    ).one()
    return "approved" if row.total > 0 and row.total == row.reviewed else "not_performed"
