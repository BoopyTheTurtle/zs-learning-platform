"""What a token says about its user, and when that stopped being true (SEC-03, SEC-19, #251).

A token carries the user's roles, clearance, and group IDs for its whole life. When one of them
changes, core stamps the user (`users.access_changed_at`), and a token whose `iat` is earlier
than the stamp is stale: core refuses it on every route but the refresh, and knowledge refuses
it after reading the stamp (`GET /v1/users/{user_id}/access-stamp`).

`iat` counts whole seconds, so the stamp is the start of the second after the change. A token
issued in the second of the change, before or after it, is stale; `wait_for` makes a new token
for a stamped user wait until that second has begun, so the new token is fresh. The wait lasts
under a second and happens only when a user signs in or refreshes in the second their access
changed.
"""

import datetime as dt
import time

from fastapi import HTTPException
from sqlalchemy import Connection, Engine, func, select, update

from app.errors import DomainError
from app.models import memberships, users


def stamp(conn: Connection, user_id: str) -> None:
    """Mark the user's access as changed now. The stamp never moves back."""
    at = dt.datetime.fromtimestamp(int(time.time()) + 1, dt.UTC)
    conn.execute(
        update(users)
        .where(users.c.id == user_id)
        .values(access_changed_at=func.greatest(users.c.access_changed_at, at))
    )


def group_ids(conn: Connection, user_id: str) -> list[str]:
    """The IDs of the groups the user is a member of, as learner or instructor."""
    rows = conn.execute(
        select(memberships.c.group_id)
        .where(memberships.c.user_id == user_id)
        .distinct()
        .order_by(memberships.c.group_id)
    )
    return [row.group_id for row in rows]


def wait_for(stamped: dt.datetime | None) -> None:
    """Return once a token issued now has an `iat` at or after the stamp."""
    if stamped is None:
        return
    while (delay := stamped.timestamp() - time.time()) > 0:
        time.sleep(delay)


def is_stale(iat: int | float, stamped: dt.datetime | None) -> bool:
    return stamped is not None and iat < stamped.timestamp()


def refuse_stale(engine: Engine, sub: str, iat: object) -> None:
    """Answer 401 for a token issued before its user's stamp, or for a deactivated user.

    A `sub` with no user row has no stamp: core issues tokens only to users, so such a token
    comes from a service or a test, and its claims are all it has.
    """
    if isinstance(iat, bool) or not isinstance(iat, int | float):
        raise HTTPException(status_code=401, detail="invalid token")
    with engine.connect() as conn:
        user = conn.execute(
            select(users.c.active, users.c.access_changed_at).where(users.c.id == sub)
        ).first()
    if user is None:
        return
    if not user.active:
        raise HTTPException(status_code=401, detail="invalid token")
    if is_stale(iat, user.access_changed_at):
        raise DomainError(401, "token_stale", "the token predates a change of the user's access")
