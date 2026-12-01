"""Suggestions of what to fix (#248, ANA-03, PRN-07). Content owners only; everyone else, the AI
service principal included, gets 403. Accepting or dismissing writes an audit event and changes
no content."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from app import suggestions_service
from app.deps import get_conn
from app.identity import Principal, require_roles

router = APIRouter(prefix="/v1", tags=["suggestions"])

Owner = Annotated[Principal, Depends(require_roles("content_owner"))]
Conn = Annotated[Connection, Depends(get_conn)]


class Dismissal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["not_a_problem", "already_fixed", "intended", "too_few_answers", "other"]
    note: str | None = Field(default=None, max_length=500)


@router.get("/suggestions")
def list_suggestions(
    _: Owner,
    conn: Conn,
    response: Response,
    status: Literal["open", "accepted", "dismissed"] = "open",
    kind: Literal["high_miss_rate", "ai_overridden", "dead_distractor", "unanswered_topic"]
    | None = None,
    course_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    response.headers["Cache-Control"] = "no-store"
    return suggestions_service.listing(conn, status, kind, course_id, limit)


@router.post("/suggestions/{suggestion_id}/accept")
def accept_suggestion(suggestion_id: UUID, principal: Owner, conn: Conn):
    return suggestions_service.accept(conn, suggestion_id, principal.sub)


@router.post("/suggestions/{suggestion_id}/dismiss")
def dismiss_suggestion(suggestion_id: UUID, body: Dismissal, principal: Owner, conn: Conn):
    return suggestions_service.dismiss(conn, suggestion_id, principal.sub, body.reason, body.note)
