"""Dev identity provider: database-backed login and HS256 token issue (ADR-0006).

This is the issuer half of the identity port. `app.identity` is the verifier half. An OIDC
provider replaces both later; routes and visibility rules keep reading a `Principal`.
"""

import time

import jwt
from sqlalchemy import Connection, Row, select, update

from app import passwords
from app.config import Settings
from app.models import users


def authenticate(conn: Connection, username: str, password: str) -> Row | None:
    """Return the active user whose password matches, or None. Never says which part failed."""
    user = conn.execute(select(users).where(users.c.username == username)).first()
    if user is None or not user.active:
        passwords.burn_verification_time(password)
        return None
    if not passwords.verify_password(user.password_hash, password):
        return None
    if passwords.needs_rehash(user.password_hash):
        conn.execute(
            update(users)
            .where(users.c.id == user.id)
            .values(password_hash=passwords.hash_password(password))
        )
    return user


def issue_token(user: Row, settings: Settings) -> dict:
    """A bearer token whose `sub` is the pseudonymous ID. Roles and clearance ride in the claims."""
    now = int(time.time())
    claims = {
        "sub": user.id,
        "roles": sorted(user.roles),
        "clearance": user.clearance,
        "iat": now,
        "exp": now + settings.token_ttl_s,
    }
    return {
        "access_token": jwt.encode(claims, settings.jwt_secret, algorithm="HS256"),
        "token_type": "bearer",
        "expires_in": settings.token_ttl_s,
    }
