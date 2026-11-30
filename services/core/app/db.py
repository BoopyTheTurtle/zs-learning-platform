"""Database access for core: one engine on the `core_app` role, scoped to the `core` schema.

`core_app` serves and owns nothing. `core_owner` owns the schema and runs the migrations.
"""

from functools import lru_cache

from sqlalchemy import Engine, MetaData, create_engine

from app.config import get_settings

SCHEMA = "core"

# Models declare their tables on this metadata so migrations and queries share one schema.
metadata = MetaData(schema=SCHEMA)


def to_sqlalchemy_url(url: str) -> str:
    """Accept a plain postgresql:// URL (as compose passes it) and select the psycopg driver."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def make_engine(url: str) -> Engine:
    return create_engine(
        to_sqlalchemy_url(url),
        connect_args={"options": f"-c search_path={SCHEMA}"},
        pool_pre_ping=True,
    )


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    if not url:
        raise RuntimeError("CORE_DATABASE_URL is not set")
    return make_engine(url)
