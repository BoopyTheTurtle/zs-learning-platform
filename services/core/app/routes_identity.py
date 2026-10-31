"""Login, groups, and learner records. Visibility rules live in `app.visibility`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Connection, select

from app import dev_idp
from app.config import Settings, get_settings
from app.deps import get_conn
from app.identity import Principal, get_principal
from app.models import groups, memberships
from app.visibility import (
    LearnerScope,
    instructed_group,
    is_admin,
    visible_learner,
)

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/v1/auth/login")
def login(
    body: LoginRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    conn: Annotated[Connection, Depends(get_conn)],
):
    user = dev_idp.authenticate(conn, body.username, body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="bad credentials")
    return dev_idp.issue_token(user, settings)


@router.post("/v1/auth/refresh")
def refresh(principal: Annotated[Principal, Depends(get_principal)]) -> dict:
    """Stub until the core refresh PR: it checks the token like the real route, then answers 501."""
    raise HTTPException(status_code=501, detail="not implemented")


@router.get("/v1/groups")
def list_my_groups(
    principal: Annotated[Principal, Depends(get_principal)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> list[dict]:
    """Groups the caller belongs to or instructs. Administrators see every group."""
    mine = conn.execute(
        select(memberships.c.group_id, memberships.c.member_role).where(
            memberships.c.user_id == principal.sub
        )
    )
    member_role: dict[str, str] = {}
    for row in mine:
        # A user who is both learner and instructor in one group shows as instructor.
        if member_role.get(row.group_id) != "instructor":
            member_role[row.group_id] = row.member_role
    query = select(groups.c.id, groups.c.label).order_by(groups.c.id)
    if not is_admin(principal):
        query = query.where(groups.c.id.in_(member_role))
    return [
        {"id": row.id, "label": row.label, "member_role": member_role.get(row.id)}
        for row in conn.execute(query)
    ]


@router.get("/v1/groups/{group_id}/learners")
def list_group_learners(
    group_id: Annotated[str, Depends(instructed_group)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> list[dict]:
    rows = conn.execute(
        select(memberships.c.user_id)
        .where(memberships.c.group_id == group_id, memberships.c.member_role == "learner")
        .order_by(memberships.c.user_id)
    )
    return [{"id": row.user_id} for row in rows]


@router.get("/v1/learners/{learner_id}")
def read_learner(
    scope: Annotated[LearnerScope, Depends(visible_learner)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> dict:
    """One learner's record, limited to the groups the caller may see."""
    query = (
        select(groups.c.id, groups.c.label)
        .join(memberships, memberships.c.group_id == groups.c.id)
        .where(memberships.c.user_id == scope.learner_id, memberships.c.member_role == "learner")
        .order_by(groups.c.id)
    )
    if scope.group_ids is not None:
        query = query.where(groups.c.id.in_(scope.group_ids))
    return {
        "id": scope.learner_id,
        "groups": [{"id": row.id, "label": row.label} for row in conn.execute(query)],
    }
