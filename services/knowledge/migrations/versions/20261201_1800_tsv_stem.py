"""Stemmed keyword vector: Latvian case forms meet, similar words do not (#267).

Keyword search cut every word to its first five letters, so `tiesa` and `tiesības` collided.
`chunks.tsv_stem` holds the stems of the folded words (`app/stemmer.py`: one case ending cut,
three letters kept at least); search matches the stemmed query against it. The view
`published_chunks` gains the column at its end, so it is replaced in place and keeps its grant.

The migration adds the column empty. The stemmer lives in the service, not here: run
`python -m app.tools.reindex` once after the deploy to fill it for published versions. Until
then keyword search finds nothing in them, and only the embedding ranker answers.

Revision ID: tsv_stem
Revises: safety_critical
Create Date: 2026-12-01 18:00
"""

from alembic import op

revision = "tsv_stem"
down_revision = "safety_critical"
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
           d.safety_critical{extra}
    FROM {SCHEMA}.chunks c
    JOIN {SCHEMA}.document_versions v ON v.id = c.version_id
    JOIN {SCHEMA}.documents d ON d.id = c.document_id
    LEFT JOIN {SCHEMA}.chunk_embeddings e ON e.chunk_id = c.id
    WHERE v.status = 'published'
    """


def upgrade() -> None:
    op.execute(f"ALTER TABLE {SCHEMA}.chunks ADD COLUMN tsv_stem tsvector")
    op.create_index(
        "ix_chunks_tsv_stem", "chunks", ["tsv_stem"], schema=SCHEMA, postgresql_using="gin"
    )
    op.execute(
        f"CREATE OR REPLACE VIEW {SCHEMA}.published_chunks AS" + _view(",\n           c.tsv_stem")
    )


def downgrade() -> None:
    # A view cannot lose a column in place.
    op.execute(f"DROP VIEW {SCHEMA}.published_chunks")
    op.execute(f"CREATE VIEW {SCHEMA}.published_chunks AS" + _view(""))
    op.execute(f"GRANT SELECT ON {SCHEMA}.published_chunks TO knowledge_ai_ro")
    op.drop_index("ix_chunks_tsv_stem", table_name="chunks", schema=SCHEMA)
    op.drop_column("chunks", "tsv_stem", schema=SCHEMA)
