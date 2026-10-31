"""Audit log, AI switch, and access changes (PRN-09, PRN-11, SEC-25, SCN-06)."""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import Connection, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app import audit
from app.deps import get_conn
from app.identity import Principal, get_principal, require_roles
from app.models import CLEARANCES, ROLES, app_settings, users

router = APIRouter()

Admin = Annotated[Principal, Depends(require_roles("admin"))]
Conn = Annotated[Connection, Depends(get_conn)]


class AiStatus(BaseModel):
    enabled: bool


class AccessChange(BaseModel):
    roles: list[str]
    clearance: str


def ai_enabled(conn: Connection) -> bool:
    """The AI off switch (SCN-06). A missing row counts as off: fail safe."""
    value = conn.execute(
        select(app_settings.c.value).where(app_settings.c.key == "ai_enabled")
    ).scalar_one_or_none()
    return value is True


@router.get("/v1/audit")
def read_audit(
    _: Admin,
    conn: Conn,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return {"entries": audit.read(conn, after, limit)}


@router.get("/v1/audit/verify")
def verify_audit(_: Admin, conn: Conn):
    return asdict(audit.verify(conn))


@router.get("/v1/ai/status")
def ai_status(_: Annotated[Principal, Depends(get_principal)], conn: Conn) -> AiStatus:
    return AiStatus(enabled=ai_enabled(conn))


@router.put("/v1/admin/ai")
def switch_ai(body: AiStatus, admin: Admin, conn: Conn) -> AiStatus:
    conn.execute(
        insert(app_settings)
        .values(key="ai_enabled", value=body.enabled)
        .on_conflict_do_update(
            index_elements=["key"], set_={"value": body.enabled, "updated_at": func.now()}
        )
    )
    audit.append(conn, admin.sub, "ai.switch", "ai", {"enabled": body.enabled})
    return body


@router.put("/v1/admin/users/{user_id}/access")
def change_access(user_id: str, body: AccessChange, admin: Admin, conn: Conn) -> AccessChange:
    if user_id == admin.sub:
        # A second administrator makes the change, so no one raises or lowers their own access.
        raise HTTPException(status_code=403, detail="administrators cannot change their own access")
    if not body.roles or not set(body.roles) <= set(ROLES) or body.clearance not in CLEARANCES:
        raise HTTPException(status_code=422, detail="unknown role or clearance")
    old = conn.execute(
        select(users.c.roles, users.c.clearance).where(users.c.id == user_id).with_for_update()
    ).first()
    if old is None:
        raise HTTPException(status_code=404, detail="no such user")
    roles = sorted(set(body.roles))
    conn.execute(
        update(users).where(users.c.id == user_id).values(roles=roles, clearance=body.clearance)
    )
    audit.append(
        conn,
        admin.sub,
        "user.access",
        user_id,
        {
            "old_roles": sorted(old.roles),
            "new_roles": roles,
            "old_clearance": old.clearance,
            "new_clearance": body.clearance,
        },
    )
    return AccessChange(roles=roles, clearance=body.clearance)


@router.post("/v1/audit/events", status_code=501)
def append_service_event(_: Annotated[Principal, Depends(get_principal)]):
    """Stub until the implementation PR: a service reports an event (SEC-25, PRN-11)."""
    raise HTTPException(status_code=501, detail="not implemented yet")
