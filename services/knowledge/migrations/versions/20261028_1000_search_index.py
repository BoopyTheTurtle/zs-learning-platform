"""Search index: embeddings, a keyword column, approval columns, and the approved-chunks view.

The read-only AI role loses its grants on the base tables and gets SELECT on one view, the
chunks of approved, current versions (ticket 33, ADR-0003). A retrieval bug can then never serve
unreviewed text. Future tables stay closed to that role until a migration grants them.

Needs the pgvector extension and USAGE on schema public for the knowledge roles. The database
init script grants both on a new volume. On an older volume, run once as the superuser:
    GRANT USAGE ON SCHEMA public TO knowledge_rw, knowledge_ai_ro;

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-28 10:00
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
RANK = "CASE {c} WHEN 'restricted' THEN 3 WHEN 'internal' THEN 2 ELSE 1 END"

# The effective classification is the stricter of the chunk's and the document's, so raising a
# document's level hides its chunks at once, before any rewrite of the chunk rows (spec 5.1).
VIEW = f"""
CREATE VIEW {SCHEMA}.approved_chunks AS
SELECT c.id AS chunk_id,
       c.document_id,
       d.title AS document_title,
       c.version_id,
       v.version_number,
       c.ordinal,
       c.text,
       c.page_start,
       c.page_end,
       c.section_index,
       c.heading_path,
       c.language,
       CASE WHEN {RANK.format(c="c.classification")} >= {RANK.format(c="d.classification")}
            THEN c.classification ELSE d.classification END AS classification,
       c.tsv,
       e.model_id AS embedding_model,
       e.embedding
FROM {SCHEMA}.chunks c
JOIN {SCHEMA}.document_versions v ON v.id = c.version_id
JOIN {SCHEMA}.documents d ON d.id = c.document_id
LEFT JOIN {SCHEMA}.chunk_embeddings e ON e.chunk_id = c.id
WHERE v.status = 'approved'
"""


def _require_pgvector() -> None:
    ready = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT has_schema_privilege('public', 'USAGE')"
                " AND EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            )
        )
        .scalar()
    )
    if not ready:
        raise RuntimeError(
            "pgvector is missing or schema public is closed to this role. As the superuser run: "
            "CREATE EXTENSION IF NOT EXISTS vector; "
            "GRANT USAGE ON SCHEMA public TO knowledge_rw, knowledge_ai_ro;"
        )


def upgrade() -> None:
    _require_pgvector()

    for column in ("approved_at", "revoked_at"):
        op.add_column(
            "document_versions", sa.Column(column, sa.DateTime(timezone=True)), schema=SCHEMA
        )
    for column in ("approved_by", "revoked_by"):
        op.add_column("document_versions", sa.Column(column, sa.Text), schema=SCHEMA)
    # At most one approved version per document: approving a new one supersedes the old one.
    op.create_index(
        "uq_versions_one_approved",
        "document_versions",
        ["document_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'approved'"),
    )

    # Keyword search. The 'simple' configuration keeps Latvian word forms intact; the service
    # matches by prefix to cover inflection.
    op.execute(
        f"ALTER TABLE {SCHEMA}.chunks ADD COLUMN tsv tsvector "
        "GENERATED ALWAYS AS (to_tsvector('simple', text)) STORED"
    )
    op.create_index("ix_chunks_tsv", "chunks", ["tsv"], schema=SCHEMA, postgresql_using="gin")

    # Embeddings exist only for chunks of approved versions. Deleting a chunk deletes its
    # embedding, so revoke and supersede cannot leave one behind.
    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.chunk_embeddings (
            chunk_id uuid PRIMARY KEY REFERENCES {SCHEMA}.chunks (id) ON DELETE CASCADE,
            model_id text NOT NULL,
            dimensions integer NOT NULL,
            embedding public.vector NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.create_index("ix_chunk_embeddings_model", "chunk_embeddings", ["model_id"], schema=SCHEMA)

    op.execute(VIEW)

    op.execute(
        f"REVOKE ALL ON {SCHEMA}.documents, {SCHEMA}.document_versions, {SCHEMA}.chunks, "
        f"{SCHEMA}.chunk_embeddings, {SCHEMA}.alembic_version FROM knowledge_ai_ro"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE knowledge_rw IN SCHEMA {SCHEMA} "
        "REVOKE SELECT ON TABLES FROM knowledge_ai_ro"
    )
    op.execute(f"GRANT SELECT ON {SCHEMA}.approved_chunks TO knowledge_ai_ro")


def downgrade() -> None:
    op.execute(f"DROP VIEW {SCHEMA}.approved_chunks")
    op.drop_table("chunk_embeddings", schema=SCHEMA)
    op.drop_index("ix_chunks_tsv", table_name="chunks", schema=SCHEMA)
    op.drop_column("chunks", "tsv", schema=SCHEMA)
    op.drop_index("uq_versions_one_approved", table_name="document_versions", schema=SCHEMA)
    for column in ("approved_at", "approved_by", "revoked_at", "revoked_by"):
        op.drop_column("document_versions", column, schema=SCHEMA)
    # Back to the grants version 0002 relied on.
    op.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA {SCHEMA} TO knowledge_ai_ro")
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE knowledge_rw IN SCHEMA {SCHEMA} "
        "GRANT SELECT ON TABLES TO knowledge_ai_ro"
    )
