"""Bearer-token verification behind a port (ADR-0006). Swap the body for OIDC/JWKS later.

A token that verifies is also checked for freshness (SEC-03, SEC-19, #252): a person's token issued
before core's access-changed stamp for them answers 401 `token_stale`, and every token of a
deactivated user answers 401. Core is asked through `app/core_client.py`; when it cannot answer,
the request fails closed with 503 `access_check_unavailable`. Service principals have no stamp.
"""

from dataclasses import dataclass
from typing import Annotated, Protocol

import jwt
from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.core_client import access_stamps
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
    # The IDs of the caller's groups, from core's `groups` claim (#251). A document with an
    # audience needs one of them (`app/access.py`). Absent reads as none.
    groups: tuple[str, ...] = ()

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
    groups = claims.get("groups", [])
    if not isinstance(sub, str) or not sub:
        raise _invalid()
    if not isinstance(roles, list) or not all(isinstance(role, str) for role in roles):
        raise _invalid()
    if clearance not in CLEARANCES or not isinstance(demo, bool):
        raise _invalid()
    if not isinstance(groups, list) or not all(isinstance(g, str) and g for g in groups):
        raise _invalid()
    return Principal(
        sub=sub,
        roles=frozenset(roles),
        clearance=clearance,
        demo=demo,
        groups=tuple(sorted(set(groups))),
    )


class AccessStamps(Protocol):
    def refuse_stale(self, sub: str, issued_at: int | float) -> None:
        """Raise 401 for a stale token or an inactive user, 503 when core cannot say."""


def get_access_stamps(settings: Annotated[Settings, Depends(get_settings)]) -> AccessStamps:
    """Core's stamps, one reader per core address so the cache outlives a request. A test
    overrides this function to stand in for core."""
    return access_stamps(settings)


def _stamps(request: Request, settings: Settings) -> AccessStamps:
    """The stamp reader, honouring an override of `get_access_stamps`. `get_principal` is also
    called outside FastAPI's dependency resolution (the guarded upload route), so it looks the
    override up itself."""
    override = request.app.dependency_overrides.get(get_access_stamps)
    return override() if override is not None else access_stamps(settings)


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
    principal = principal_from_claims(claims)
    if not principal.is_service:
        _stamps(request, settings).refuse_stale(principal.sub, claims["iat"])
    return principal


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
