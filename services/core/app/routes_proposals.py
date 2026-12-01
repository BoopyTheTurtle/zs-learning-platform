"""Proposals: what waits for a human decision (ADR-0003, ADR-0015, PRN-07, CNT-02).

Kind `course_publication` is built here. The AI service principal may file a draft question,
never decide on anything: it is absent from the roles that decide, on purpose. A question
proposal answers 501 until #102.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import Connection

from app import proposals_service
from app.course_schemas import Strict
from app.deck_client import DeckSource, get_deck_source
from app.deps import get_conn
from app.identity import Principal, bearer_token, require_roles

router = APIRouter(prefix="/v1", tags=["proposals"])

# Who may create, and who may decide on, proposals (PRN-07).
PROPOSERS = ("instructor", "content_owner", "ai_service")
DECIDERS = ("instructor", "content_owner")
APPROVERS = ("content_owner",)
# The medical reviewer reads and decides only what needs a medical review (#244, ADR-0011).
READERS = (*DECIDERS, "medical_reviewer")
REJECTERS = (*APPROVERS, "medical_reviewer")
MEDICAL_APPROVERS = ("medical_reviewer",)

Conn = Annotated[Connection, Depends(get_conn)]


class CourseProposalCreate(Strict):
    kind: Literal["course_publication"]
    course_id: str


class QuestionProposalCreate(Strict):
    kind: Literal["question"]
    module_id: UUID
    question: dict
    generation: dict


class ProposalDecision(Strict):
    note: str | None = Field(default=None, max_length=500)


@router.get("/proposals")
def list_proposals(
    principal: Annotated[Principal, Depends(require_roles(*READERS))],
    conn: Conn,
    kind: Literal["question", "course_publication", "module_summary"] | None = None,
    medical_review: Literal["pending", "approved"] | None = None,
    status: Literal["draft", "approved", "rejected"] = "draft",
    course_id: UUID | None = None,
    module_id: UUID | None = None,
):
    return proposals_service.list_proposals(
        conn, principal, kind, status, course_id, module_id, medical_review
    )


@router.post("/proposals", status_code=201)
def create_proposal(
    body: Annotated[CourseProposalCreate | QuestionProposalCreate, Field(discriminator="kind")],
    principal: Annotated[Principal, Depends(require_roles(*PROPOSERS))],
    conn: Conn,
):
    is_ai = "ai_service" in principal.roles
    if isinstance(body, QuestionProposalCreate):
        if not is_ai:
            raise HTTPException(status_code=403, detail="role not permitted")
        raise HTTPException(status_code=501, detail="not implemented yet")
    if is_ai:
        raise HTTPException(status_code=403, detail="role not permitted")
    return proposals_service.propose_publication(conn, principal, body.course_id)


@router.post("/proposals/{proposal_id}/approve")
def approve_proposal(
    proposal_id: str,
    principal: Annotated[Principal, Depends(require_roles(*APPROVERS))],
    conn: Conn,
    token: Annotated[str, Depends(bearer_token)],
    deck_source: Annotated[DeckSource, Depends(get_deck_source)],
    body: ProposalDecision | None = None,
):
    return proposals_service.approve(
        conn, principal, proposal_id, body.note if body else None, token, deck_source
    )


@router.post("/proposals/{proposal_id}/medical-approval")
def medical_approval(
    proposal_id: str,
    principal: Annotated[Principal, Depends(require_roles(*MEDICAL_APPROVERS))],
    conn: Conn,
    body: ProposalDecision | None = None,
):
    """The note is accepted, as the contract allows, and not stored: `MedicalReview` has no
    field for it."""
    return proposals_service.medical_approve(conn, principal, proposal_id)


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(
    proposal_id: str,
    principal: Annotated[Principal, Depends(require_roles(*REJECTERS))],
    conn: Conn,
    body: ProposalDecision | None = None,
):
    return proposals_service.reject(conn, principal, proposal_id, body.note if body else None)
