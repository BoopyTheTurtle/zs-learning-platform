"""Unit chunking and coverage (#268, DOC-03, DOC-10).

`chunks.unit_id` names the numbered unit a chunk belongs to (an article, a point, a decimal
section, an annex). All windows of one long unit share it, and search returns one result per
unit. Chunks stored before this migration have none: each is its own unit until its document is
uploaded again.

`document_versions` records what ingestion counted: sections, characters extracted, characters
in chunks, and the pages with no text. Versions stored before this migration have none.

The view `published_chunks` gains `unit_id` at its end.

Revision ID: unit_chunking
Revises: tsv_stem
Create Date: 2026-12-01 18:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "unit_chunking"
down_revision = "tsv_stem"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
RANK = "CASE {c} WHEN 'restricted' THEN 3 WHEN 'internal' THEN 2 ELSE 1 END"


def _view(extra: str) -> str:
    return f"""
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
           e.embedding,
           c.tsv_index,
           c.tsv_folded,
           d.safety_critical,
           c.tsv_stem{extra}
    FROM {SCHEMA}.chunks c
    JOIN {SCHEMA}.document_versions v ON v.id = c.version_id
    JOIN {SCHEMA}.documents d ON d.id = c.document_id
    LEFT JOIN {SCHEMA}.chunk_embeddings e ON e.chunk_id = c.id
    WHERE v.status = 'published'
    """


def upgrade() -> None:
    op.add_column("chunks", sa.Column("unit_id", sa.Text), schema=SCHEMA)
    for name in ("sections", "chars_extracted", "chars_indexed"):
        op.add_column("document_versions", sa.Column(name, sa.BigInteger), schema=SCHEMA)
    op.add_column("document_versions", sa.Column("empty_pages", ARRAY(sa.Integer)), schema=SCHEMA)
    op.execute(
        f"CREATE OR REPLACE VIEW {SCHEMA}.published_chunks AS" + _view(",\n           c.unit_id")
    )


def downgrade() -> None:
    op.execute(f"DROP VIEW {SCHEMA}.published_chunks")
    op.execute(f"CREATE VIEW {SCHEMA}.published_chunks AS" + _view(""))
    op.execute(f"GRANT SELECT ON {SCHEMA}.published_chunks TO knowledge_ai_ro")
    for name in ("empty_pages", "chars_indexed", "chars_extracted", "sections"):
        op.drop_column("document_versions", name, schema=SCHEMA)
    op.drop_column("chunks", "unit_id", schema=SCHEMA)
