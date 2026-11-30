"""Database access for routes. Tests override `get_conn` and `get_db`."""

from collections.abc import Iterator

from sqlalchemy import Connection, Engine

from app.db import get_engine


def get_conn() -> Iterator[Connection]:
    """One transaction per request; commits when the route returns, rolls back on error."""
    with get_engine().begin() as conn:
        yield conn


def get_db() -> Engine:
    """The engine, for the few routes that call a model. Such a route opens short transactions
    itself and holds none while the model works, so it must not also depend on `get_conn`."""
    return get_engine()
