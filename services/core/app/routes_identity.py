"""Login, groups, and learner records. Visibility rules live in `app.visibility`."""

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import Connection, select

from app import dev_idp
from app.config import Settings, get_settings
from app.deps import get_conn
from app.identity import Principal, get_principal, verified_claims
from app.models import groups, memberships, users
from app.service_auth import access_service
from app.visibility import (
    LearnerScope,
    instructed_group,
    is_admin,
    visible_learner,
)

router = APIRouter()

CLOCK_SKEW_S = 60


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
    return dev_idp.issue_token(conn, user.id, settings)


@router.post("/v1/auth/refresh")
def refresh(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> dict:
    """Renew a session: a still-valid token for a new one, never past the maximum session length.

    The presented token is verified like on every call, so an expired or forged token fails. The
    user is read again, so a deactivated account or a changed role takes effect here. The session
    clock (`auth_time`) is the one set at password sign-in; this route never resets it.

    This is the one route that accepts a stale token (#251): it exists to replace one with a
    token that carries the access as it stands now.
    """
    claims = verified_claims(request, settings)
    now = int(time.time())
    auth_time = claims.get("auth_time", claims["iat"])
    if isinstance(auth_time, bool) or not isinstance(auth_time, int):
        raise HTTPException(status_code=401, detail="invalid token")
    if auth_time > now + CLOCK_SKEW_S or now >= auth_time + settings.session_max_s:
        raise HTTPException(status_code=401, detail="session too long")
    user = conn.execute(select(users).where(users.c.id == claims["sub"])).first()
    if user is None or not user.active:
        raise HTTPException(status_code=401, detail="invalid token")
    return dev_idp.issue_token(conn, user.id, settings, auth_time=auth_time)


@router.get("/v1/users/{user_id}/access-stamp")
def read_access_stamp(
    user_id: str,
    _service: Annotated[Principal, Depends(access_service)],
    conn: Annotated[Connection, Depends(get_conn)],
    response: Response,
) -> dict:
    """When a user's access last changed, for a service that refuses stale tokens (SEC-19).

    The answer holds no role, clearance, or group: the caller learns only whether a token is
    fresh and whether the user is active.
    """
    no_store = {"Cache-Control": "no-store"}
    user = conn.execute(
        select(users.c.active, users.c.access_changed_at).where(users.c.id == user_id)
    ).first()
    if user is None:
        raise HTTPException(status_code=404, detail="no such user", headers=no_store)
    response.headers.update(no_store)
    return {
        "user_id": user_id,
        "access_changed_at": user.access_changed_at,
        "active": user.active,
    }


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
