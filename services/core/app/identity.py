"""Bearer-token verification behind a port (ADR-0006). Swap the body for OIDC/JWKS later."""

from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings


@dataclass(frozen=True)
class Principal:
    sub: str
    roles: frozenset[str]
    clearance: str = "public"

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
    if not isinstance(sub, str) or not sub:
        raise _invalid()
    if not isinstance(roles, list) or not all(isinstance(role, str) for role in roles):
        raise _invalid()
    if clearance not in CLEARANCES:
        raise _invalid()
    return Principal(sub=sub, roles=frozenset(roles), clearance=clearance)


def verified_claims(request: Request, settings: Settings) -> dict:
    """Verify the bearer token (signature, exp, iat, sub) and return its claims, or answer 401."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="invalid token") from exc


def get_principal(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Principal:
    return principal_from_claims(verified_claims(request, settings))


def bearer_token(request: Request) -> str:
    """The caller's raw token, for calls core makes to another service on the caller's behalf."""
    return request.headers.get("authorization", "").partition(" ")[2]


def require_roles(*allowed: str):
    def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.roles.intersection(allowed):
            raise HTTPException(status_code=403, detail="role not permitted")
        return principal

    return dependency
