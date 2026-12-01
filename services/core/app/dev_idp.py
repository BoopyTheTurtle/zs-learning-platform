"""Dev identity provider: database-backed login and HS256 token issue (ADR-0006).

This is the issuer half of the identity port. `app.identity` is the verifier half. An OIDC
provider replaces both later; routes and visibility rules keep reading a `Principal`.
"""

import time

import jwt
from sqlalchemy import Connection, Row, select, update

from app import access, passwords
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


def issue_token(
    conn: Connection, user_id: str, settings: Settings, auth_time: int | None = None
) -> dict:
    """A bearer token whose `sub` is the pseudonymous ID. Roles, clearance, and groups ride in
    the claims. The caller has checked that the user exists and is active.

    The user row is read again under a share lock, so a change of access in flight commits
    first and the token carries its result; the token waits for the access stamp, so it is not
    stale at birth (`app.access`).

    `auth_time` is when the user typed the password; a refresh passes the original value on. The
    token never outlives `auth_time + session_max_s`, so renewal cannot extend a session forever.
    """
    user = conn.execute(
        select(users.c.roles, users.c.clearance, users.c.access_changed_at)
        .where(users.c.id == user_id)
        .with_for_update(read=True)
    ).one()
    groups = access.group_ids(conn, user_id)
    access.wait_for(user.access_changed_at)
    now = int(time.time())
    auth_time = now if auth_time is None else auth_time
    session_end = auth_time + settings.session_max_s
    exp = min(now + settings.token_ttl_s, session_end)
    claims = {
        "sub": user_id,
        "roles": sorted(user.roles),
        "clearance": user.clearance,
        "groups": groups,
        "iat": now,
        "auth_time": auth_time,
        "exp": exp,
    }
    return {
        "access_token": jwt.encode(claims, settings.jwt_secret, algorithm="HS256"),
        "token_type": "bearer",
        "expires_in": exp - now,
        "session_expires_in": session_end - now,
    }
