"""Audit log, AI switch, and access changes (PRN-09, PRN-11, SEC-25, SCN-06)."""

import uuid
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app import access, audit, audit_ingest
from app.deps import get_conn
from app.identity import Principal, get_principal, require_roles
from app.models import CLEARANCES, ROLES, app_settings, users
from app.service_auth import audit_service

router = APIRouter()

Admin = Annotated[Principal, Depends(require_roles("admin"))]
Conn = Annotated[Connection, Depends(get_conn)]


class AiStatus(BaseModel):
    enabled: bool


ID = r"^[A-Za-z0-9_.:-]+$"


class ServiceAuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: uuid.UUID
    action: str = Field(max_length=64)
    actor: str = Field(min_length=1, max_length=64, pattern=ID)
    target: str = Field(min_length=1, max_length=64, pattern=ID)
    detail: dict[str, Any]


class ServiceAuditReceipt(BaseModel):
    seq: int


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
    if roles != sorted(old.roles) or body.clearance != old.clearance:
        access.stamp(conn, user_id)  # tokens issued before now are stale (SEC-19, #251)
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


@router.post("/v1/audit/events", status_code=201)
def append_service_event(
    body: ServiceAuditEvent,
    service: Annotated[Principal, Depends(audit_service)],
    conn: Conn,
    response: Response,
) -> ServiceAuditReceipt:
    """A service reports an event; core scrubs it and appends it to the chain (SEC-25, PRN-11)."""
    try:
        seq, created = audit_ingest.append_once(
            conn,
            event_id=body.event_id,
            reported_by=service.sub,
            actor=body.actor,
            action=body.action,
            target=body.target,
            detail=body.detail,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if not created:
        response.status_code = 200
    return ServiceAuditReceipt(seq=seq)
