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


def get_principal(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Principal:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="invalid token") from exc
    return Principal(
        sub=claims["sub"],
        roles=frozenset(claims.get("roles", [])),
        clearance=claims.get("clearance", "public"),
    )


def require_roles(*allowed: str):
    def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.roles.intersection(allowed):
            raise HTTPException(status_code=403, detail="role not permitted")
        return principal

    return dependency
