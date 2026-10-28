"""Audit log, AI switch, and access changes. Stubs until the implementation PR (contract first)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.identity import Principal, get_principal, require_roles

router = APIRouter()


def not_implemented() -> HTTPException:
    return HTTPException(status_code=501, detail="not implemented yet")


@router.get("/v1/audit")
def read_audit(_: Annotated[Principal, Depends(require_roles("admin"))]):
    raise not_implemented()


@router.get("/v1/audit/verify")
def verify_audit(_: Annotated[Principal, Depends(require_roles("admin"))]):
    raise not_implemented()


@router.get("/v1/ai/status")
def ai_status(_: Annotated[Principal, Depends(get_principal)]):
    raise not_implemented()


@router.put("/v1/admin/ai")
def switch_ai(_: Annotated[Principal, Depends(require_roles("admin"))]):
    raise not_implemented()


@router.put("/v1/admin/users/{user_id}/access")
def change_access(user_id: str, _: Annotated[Principal, Depends(require_roles("admin"))]):
    raise not_implemented()
