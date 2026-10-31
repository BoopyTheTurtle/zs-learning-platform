"""Authentication for service principals that report audit events (SEC-25, PRN-11).

Same token rules as `identity.get_principal` (HS256, shared secret, `exp`, `iat`, and `sub`
required), with three more, because this door writes to the audit log:

- the `sub` must be on core's list of reporting services (`CORE_AUDIT_SERVICES`) and the token
  must carry the `service` role: every other caller, the AI principal included, gets 403;
- the token must name `aud: core.audit`, so a token minted for the gateway or for the AI status
  check cannot append events (and an audience-bearing token fails everywhere else in core);
- the token may live `service_token_max_ttl_s` at most, so a leaked one expires soon.
"""

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.identity import Principal, principal_from_claims

AUDIENCE = "core.audit"


def _invalid() -> HTTPException:
    return HTTPException(status_code=401, detail="invalid token")


def audit_service(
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
            options={"require": ["exp", "iat", "sub"], "verify_aud": False},
        )
    except jwt.PyJWTError as exc:
        raise _invalid() from exc
    principal = principal_from_claims(claims)
    # Who may call comes first, so a signed-in person gets 403 and not a hint about token shape.
    if (
        not principal.is_service
        or "service" not in principal.roles
        or principal.sub not in settings.audit_service_set()
    ):
        raise HTTPException(status_code=403, detail="only a reporting service may call this")
    lifetime = claims["exp"] - claims["iat"]
    if (
        claims.get("aud") != AUDIENCE
        or not isinstance(lifetime, int | float)
        or lifetime > settings.service_token_max_ttl_s
    ):
        raise _invalid()
    return principal
