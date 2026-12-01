"""Where embeddings live: one table per embedding configuration, with a fixed dimension and an
approximate index (#253, RAG-07, NFR-01).

An embedding configuration is the model the gateway reports and the size of its vectors
(`KNOWLEDGE_EMBEDDING_DIMENSIONS`). The registry `embedding_configs` lists them; configuration
`n` keeps its vectors in `embeddings_<n>`, a `vector(<dimensions>)` column with an HNSW index on
cosine distance. Its status is `building`, `active`, or `retired`; one is active at most.

The view `active_embeddings` is the alias: it selects from the active configuration's table.
Search reads only the alias, through the read-only role. Switching to another configuration
points the alias at its table, retires the old configuration, and drops the old table, in one
transaction. Swapping the embedding model therefore needs no code change (principle 3):
`python -m app.tools.embeddings` builds the new table and switches to it.

Writes go to the configuration of the model and size the vectors came with, when it is active
or building. The first write to an empty registry creates that configuration and makes it
active. A write for any other configuration is refused (`EmbeddingTableError`), so a swapped
model never mixes its vectors into another model's table.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, text

SCHEMA = "knowledge"
ALIAS = "active_embeddings"
# The registry and every switch take this lock, so two first writes cannot both create a table.
LOCK_KEY = 253_000_253
STATUSES = ("building", "active", "retired")


class EmbeddingTableError(Exception):
    """No table takes vectors of this model and size."""


@dataclass(frozen=True)
class EmbeddingConfig:
    id: int
    model_id: str
    dimensions: int
    status: str

    @property
    def table(self) -> str:
        return f"embeddings_{self.id}"


def _config(row) -> EmbeddingConfig:
    return EmbeddingConfig(row.id, row.model_id, row.dimensions, row.status)


def active_config(conn: Connection) -> EmbeddingConfig | None:
    """The configuration the alias points at. The read-only role may call it."""
    row = conn.execute(
        text(
            "SELECT id, model_id, dimensions, status FROM embedding_configs WHERE status = 'active'"
        )
    ).first()
    return _config(row) if row else None


def find_config(conn: Connection, model_id: str, dimensions: int) -> EmbeddingConfig | None:
    row = conn.execute(
        text(
            "SELECT id, model_id, dimensions, status FROM embedding_configs"
            " WHERE model_id = :m AND dimensions = :d"
        ),
        {"m": model_id, "d": dimensions},
    ).first()
    return _config(row) if row else None


def _lock(conn: Connection) -> None:
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_KEY})


def _create_table(conn: Connection, config: EmbeddingConfig) -> None:
    """The table and its index. Both names hold integers only. A deleted chunk takes its
    embedding with it (ON DELETE CASCADE), so withdraw and supersede leave none behind."""
    conn.execute(
        text(
            f"CREATE TABLE {SCHEMA}.{config.table} ("
            f" chunk_id uuid PRIMARY KEY REFERENCES {SCHEMA}.chunks (id) ON DELETE CASCADE,"
            f" embedding public.vector({int(config.dimensions)}) NOT NULL,"
            " created_at timestamptz NOT NULL DEFAULT now())"
        )
    )
    conn.execute(
        text(
            f"CREATE INDEX ix_{config.table}_hnsw ON {SCHEMA}.{config.table}"
            " USING hnsw (embedding public.vector_cosine_ops)"
        )
    )


def building_config(conn: Connection, model_id: str, dimensions: int) -> EmbeddingConfig:
    """The configuration of this model and size, with its table: the existing one when it is
    active or building, otherwise a new or retired one set to `building` with an empty table."""
    _lock(conn)
    found = find_config(conn, model_id, dimensions)
    if found is not None and found.status in ("active", "building"):
        return found
    if found is None:
        row = conn.execute(
            text(
                "INSERT INTO embedding_configs (model_id, dimensions, status)"
                " VALUES (:m, :d, 'building') RETURNING id, model_id, dimensions, status"
            ),
            {"m": model_id, "d": dimensions},
        ).one()
        config = _config(row)
    else:
        conn.execute(
            text("UPDATE embedding_configs SET status = 'building' WHERE id = :id"),
            {"id": found.id},
        )
        config = EmbeddingConfig(found.id, model_id, dimensions, "building")
    _create_table(conn, config)
    return config


def switch_to(conn: Connection, config: EmbeddingConfig) -> EmbeddingConfig | None:
    """Point the alias at the configuration's table, retire the configuration that was active,
    and drop its table. Returns the retired one. Runs in the caller's transaction, so search
    sees either the old table or the new one."""
    _lock(conn)
    previous = active_config(conn)
    if previous is not None and previous.id == config.id:
        return None
    conn.execute(text(f"DROP VIEW IF EXISTS {SCHEMA}.{ALIAS}"))
    conn.execute(
        text(
            f"CREATE VIEW {SCHEMA}.{ALIAS} AS SELECT chunk_id, embedding"
            f" FROM {SCHEMA}.{config.table}"
        )
    )
    conn.execute(text(f"GRANT SELECT ON {SCHEMA}.{ALIAS} TO knowledge_ai_ro"))
    if previous is not None:
        conn.execute(
            text("UPDATE embedding_configs SET status = 'retired' WHERE id = :id"),
            {"id": previous.id},
        )
        conn.execute(text(f"DROP TABLE IF EXISTS {SCHEMA}.{previous.table}"))
    conn.execute(
        text("UPDATE embedding_configs SET status = 'active', activated_at = now() WHERE id = :id"),
        {"id": config.id},
    )
    return previous


def write_target(conn: Connection, model_id: str, dimensions: int) -> EmbeddingConfig:
    """The configuration that takes vectors of this model and size. The first write to an
    empty registry creates it and makes it active."""
    found = find_config(conn, model_id, dimensions)
    if found is not None and found.status in ("active", "building"):
        return found
    _lock(conn)
    active = active_config(conn)
    if active is None:
        config = building_config(conn, model_id, dimensions)
        switch_to(conn, config)
        return EmbeddingConfig(config.id, model_id, dimensions, "active")
    found = find_config(conn, model_id, dimensions)
    if found is not None and found.status in ("active", "building"):
        return found
    raise EmbeddingTableError(
        f"the embedding model {model_id!r} ({dimensions} dimensions) has no table; the active"
        f" one is {active.model_id!r} ({active.dimensions} dimensions). Build its table and"
        " switch to it: python -m app.tools.embeddings"
    )


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8g}" for value in values) + "]"


def store(
    conn: Connection, chunk_ids: list[uuid.UUID], vectors: list[list[float]], model_id: str
) -> EmbeddingConfig | None:
    """One embedding per chunk, in the caller's transaction; a chunk's earlier embedding in the
    same table is replaced. The vector travels as pgvector's text form and is cast to the
    table's fixed size, so a vector of another length fails the statement instead of being cut.
    """
    if not chunk_ids:
        return None
    if len(chunk_ids) != len(vectors):
        raise ValueError("one vector per chunk")
    config = write_target(conn, model_id, len(vectors[0]))
    conn.execute(
        text(
            f"INSERT INTO {config.table} (chunk_id, embedding) VALUES"
            f" (:chunk_id, CAST(:embedding AS public.vector({int(config.dimensions)})))"
            " ON CONFLICT (chunk_id) DO UPDATE SET embedding = EXCLUDED.embedding,"
            " created_at = now()"
        ),
        [
            {"chunk_id": chunk_id, "embedding": vector_literal(vector)}
            for chunk_id, vector in zip(chunk_ids, vectors, strict=True)
        ],
    )
    return config
