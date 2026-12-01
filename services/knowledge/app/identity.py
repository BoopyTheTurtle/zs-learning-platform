"""Bearer-token verification behind a port (ADR-0006). Swap the body for OIDC/JWKS later."""

from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.errors import error


@dataclass(frozen=True)
class Principal:
    sub: str
    roles: frozenset[str]
    clearance: str = "public"
    # A demo account holds a fake learner (SEC-23). Core sets the claim; a missing one means a
    # real person, so the answer outcome never keeps a real learner's question text outside a
    # closed deployment.
    demo: bool = False

    @property
    def is_service(self) -> bool:
        return self.sub.startswith("service:")


CLEARANCES = ("public", "internal", "restricted")


def _invalid() -> HTTPException:
    return HTTPException(status_code=401, detail="invalid token")


def principal_from_claims(claims: dict) -> Principal:
    """Check claim shapes. A malformed claim is a bad token (401), never a server error."""
    sub = claims.get("sub")
    roles = claims.get("roles", [])
    clearance = claims.get("clearance", "public")
    demo = claims.get("demo", False)
    if not isinstance(sub, str) or not sub:
        raise _invalid()
    if not isinstance(roles, list) or not all(isinstance(role, str) for role in roles):
        raise _invalid()
    if clearance not in CLEARANCES or not isinstance(demo, bool):
        raise _invalid()
    return Principal(sub=sub, roles=frozenset(roles), clearance=clearance, demo=demo)


def get_principal(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Principal:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="invalid token") from exc
    return principal_from_claims(claims)


def require_roles(*allowed: str):
    def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.roles.intersection(allowed):
            raise HTTPException(status_code=403, detail="role not permitted")
        return principal

    return dependency


GAPS_AUDIENCE = "knowledge.gaps"
GAPS_SERVICE = "service:core"
GAP_READERS = ("content_owner", "admin")


def _bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    return token


def get_gap_reader(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Principal:
    """Who reads the gap counts: a human content owner or administrator. Instructors, learners,
    and every service principal get 403."""
    principal = get_principal(request, settings)
    if principal.is_service or not principal.roles.intersection(GAP_READERS):
        raise error(
            403, "role_not_permitted", "Only a content owner or an administrator reads gaps."
        )
    return principal


def get_refusal_reader(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Principal:
    """A gap reader, or core's service principal with a short-lived token whose audience is
    `knowledge.gaps`. Core reads at `internal`. A token with an audience works nowhere else."""
    token = _bearer(request)
    try:
        audience = jwt.decode(token, options={"verify_signature": False}).get("aud")
    except jwt.PyJWTError as exc:
        raise _invalid() from exc
    if audience is None:
        return get_gap_reader(request, settings)
    if audience != GAPS_AUDIENCE:
        raise _invalid()
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            audience=GAPS_AUDIENCE,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise _invalid() from exc
    principal = principal_from_claims(claims)
    if principal.sub != GAPS_SERVICE:
        raise error(403, "role_not_permitted", "Only core reads gaps with this token.")
    return Principal(sub=principal.sub, roles=principal.roles, clearance="internal")


def get_eval_reviewer(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Principal:
    """Who reviews outcomes as eval cases (#249): a human content owner. Administrators, other
    roles, and every service principal get 403."""
    principal = get_principal(request, settings)
    if principal.is_service or "content_owner" not in principal.roles:
        raise error(403, "role_not_permitted", "Only a content owner reviews eval cases.")
    return principal
