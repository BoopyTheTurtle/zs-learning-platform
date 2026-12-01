"""Safety-critical flag: a document is safety-critical until someone says otherwise (#222).

`documents.safety_critical` is true for every new document and for every document stored before
this migration (ADR-0011: the default fails safe). The answer route writes an explanation only
when every retrieved passage comes from a document with the flag off, and applies the medic-level
refusal only when a retrieved passage comes from a document with the flag on.

The view `published_chunks` gains the flag at its end, read from the document, so the read-only
role sees it with each passage and a change takes effect on the next answer. No re-index.

Revision ID: safety_critical
Revises: index_text
Create Date: 2026-12-01 15:00
"""

import sqlalchemy as sa
from alembic import op

revision = "safety_critical"
down_revision = "index_text"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
RANK = "CASE {c} WHEN 'restricted' THEN 3 WHEN 'internal' THEN 2 ELSE 1 END"


def _view(extra: str) -> str:
    """The view as `index_text` left it, plus `extra` at the end."""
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
           c.tsv_folded{extra}
    FROM {SCHEMA}.chunks c
    JOIN {SCHEMA}.document_versions v ON v.id = c.version_id
    JOIN {SCHEMA}.documents d ON d.id = c.document_id
    LEFT JOIN {SCHEMA}.chunk_embeddings e ON e.chunk_id = c.id
    WHERE v.status = 'published'
    """


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("safety_critical", sa.Boolean, nullable=False, server_default=sa.text("true")),
        schema=SCHEMA,
    )
    # A new column goes at the end, so the view is replaced in place and keeps its grant.
    op.execute(
        f"CREATE OR REPLACE VIEW {SCHEMA}.published_chunks AS"
        + _view(",\n           d.safety_critical")
    )


def downgrade() -> None:
    # A view cannot lose a column in place.
    op.execute(f"DROP VIEW {SCHEMA}.published_chunks")
    op.execute(f"CREATE VIEW {SCHEMA}.published_chunks AS" + _view(""))
    op.execute(f"GRANT SELECT ON {SCHEMA}.published_chunks TO knowledge_ai_ro")
    op.drop_column("documents", "safety_critical", schema=SCHEMA)
