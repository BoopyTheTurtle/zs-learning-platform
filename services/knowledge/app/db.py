"""Database access for knowledge: two engines with different powers (ADR-0003).

- The read-write engine connects as `knowledge_rw`. Ingestion, approval, revocation, and
  migrations use it.
- The read-only engine connects as `knowledge_ai_ro`, which holds SELECT only. Retrieval
  and every AI-facing read path use it, so a bug in that path cannot change the knowledge base.
"""

from functools import lru_cache

from sqlalchemy import Engine, MetaData, create_engine

from app.config import get_settings

SCHEMA = "knowledge"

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
def get_rw_engine() -> Engine:
    url = get_settings().database_url_rw
    if not url:
        raise RuntimeError("KNOWLEDGE_DATABASE_URL_RW is not set")
    return make_engine(url)


@lru_cache
def get_ai_ro_engine() -> Engine:
    url = get_settings().database_url_ai_ro
    if not url:
        raise RuntimeError("KNOWLEDGE_DATABASE_URL_AI_RO is not set")
    return make_engine(url)
