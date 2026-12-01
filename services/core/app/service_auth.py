"""Authentication for service principals at core's service doors (SEC-25, PRN-11, SEC-19).

Same token rules as `identity.get_principal` (HS256, shared secret, `exp`, `iat`, and `sub`
required), with three more, because these doors write to the audit log or tell another service
whose tokens to refuse:

- the `sub` must be on core's list for the door and the token must carry the `service` role:
  every other caller, the AI principal included, gets 403;
- the token must name the door's audience (`core.audit` to report audit events, `core.access`
  to read access stamps), so a token minted for one door or for the gateway opens no other
  (and an audience-bearing token fails everywhere else in core);
- the token may live `service_token_max_ttl_s` at most, so a leaked one expires soon.
"""

from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.identity import Principal, principal_from_claims

AUDIENCE = "core.audit"
ACCESS_AUDIENCE = "core.access"


def _invalid() -> HTTPException:
    return HTTPException(status_code=401, detail="invalid token")


def _service(
    request: Request, settings: Settings, audience: str, allowed: frozenset[str]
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
    if not principal.is_service or "service" not in principal.roles or principal.sub not in allowed:
        raise HTTPException(status_code=403, detail="only a configured service may call this")
    lifetime = claims["exp"] - claims["iat"]
    if (
        claims.get("aud") != audience
        or not isinstance(lifetime, int | float)
        or lifetime > settings.service_token_max_ttl_s
    ):
        raise _invalid()
    return principal


def _door(audience: str, allowed: Callable[[Settings], frozenset[str]]):
    def dependency(
        request: Request, settings: Annotated[Settings, Depends(get_settings)]
    ) -> Principal:
        return _service(request, settings, audience, allowed(settings))

    return dependency


audit_service = _door(AUDIENCE, Settings.audit_service_set)
access_service = _door(ACCESS_AUDIENCE, Settings.access_stamp_service_set)
