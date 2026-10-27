"""Request-scoped database connection for routes. Tests override `get_conn`."""

from collections.abc import Iterator

from sqlalchemy import Connection

from app.db import get_engine


def get_conn() -> Iterator[Connection]:
    """One transaction per request; commits when the route returns, rolls back on error."""
    with get_engine().begin() as conn:
        yield conn
