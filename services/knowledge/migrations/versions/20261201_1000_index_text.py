"""Index text: the document title and heading path join the text that search reads (#221).

A chunk keeps its `text` as extracted, so a quote still validates against it. Three new columns
hold what search and the embedding read:

- `index_text`: the document title, the heading path, then the chunk text. The embedding is
  computed from it.
- `tsv_index`: the keyword vector of the same three parts as written. The heading path carries
  weight A, the title B, and the body the default, so a heading or title match outranks a body
  match.
- `tsv_folded`: the same vector over text with diacritics removed and case folded, so `znaugs`
  finds `žņaugs` and the reverse. The service folds in Python (`app/indexing.py`), the query
  included; no Postgres extension is needed.

The service writes the columns when it publishes a version. This migration fills them for the
chunks that exist. It cannot embed: run `python -m app.tools.reindex` once afterwards, so the
embeddings of published versions come from the index text too.

The old generated column `tsv` stays; search no longer reads it. The view `published_chunks`
gains the two vectors at its end.

Revision ID: index_text
Revises: publish_lifecycle
Create Date: 2026-12-01 10:00
"""

import unicodedata

import sqlalchemy as sa
from alembic import op

revision = "index_text"
down_revision = "publish_lifecycle"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
RANK = "CASE {c} WHEN 'restricted' THEN 3 WHEN 'internal' THEN 2 ELSE 1 END"
BATCH = 500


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
           e.embedding{extra}
    FROM {SCHEMA}.chunks c
    JOIN {SCHEMA}.document_versions v ON v.id = c.version_id
    JOIN {SCHEMA}.documents d ON d.id = c.document_id
    LEFT JOIN {SCHEMA}.chunk_embeddings e ON e.chunk_id = c.id
    WHERE v.status = 'published'
    """


def _fold(text: str) -> str:
    """A copy of `app.scope.fold` as it stood when this migration was written."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _vector(prefix: str) -> str:
    return (
        f"setweight(to_tsvector('simple', :{prefix}title), 'B')"
        f" || setweight(to_tsvector('simple', :{prefix}headings), 'A')"
        f" || to_tsvector('simple', :{prefix}body)"
    )


FILL = sa.text(
    f"UPDATE {SCHEMA}.chunks SET index_text = :index_text,"
    f" tsv_index = {_vector('')}, tsv_folded = {_vector('f_')} WHERE id = :id"
)


def _fill_existing_chunks() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            f"SELECT c.id, d.title, c.heading_path, c.text FROM {SCHEMA}.chunks c"
            f" JOIN {SCHEMA}.documents d ON d.id = c.document_id ORDER BY c.id"
        )
    ).all()
    for start in range(0, len(rows), BATCH):
        batch = []
        for row in rows[start : start + BATCH]:
            title = " ".join(row.title.split())
            headings = [" ".join(h.split()) for h in row.heading_path if h.strip()]
            head = "\n".join(part for part in (title, " > ".join(headings)) if part)
            joined = " ".join(headings)
            batch.append(
                {
                    "id": row.id,
                    "index_text": f"{head}\n\n{row.text}" if head else row.text,
                    "title": title,
                    "headings": joined,
                    "body": row.text,
                    "f_title": _fold(title),
                    "f_headings": _fold(joined),
                    "f_body": _fold(row.text),
                }
            )
        bind.execute(FILL, batch)


def upgrade() -> None:
    op.add_column("chunks", sa.Column("index_text", sa.Text), schema=SCHEMA)
    for column in ("tsv_index", "tsv_folded"):
        op.execute(f"ALTER TABLE {SCHEMA}.chunks ADD COLUMN {column} tsvector")
    _fill_existing_chunks()
    for column in ("tsv_index", "tsv_folded"):
        op.create_index(
            f"ix_chunks_{column}", "chunks", [column], schema=SCHEMA, postgresql_using="gin"
        )
    # New columns go at the end, so the view is replaced in place and keeps its grant.
    op.execute(
        f"CREATE OR REPLACE VIEW {SCHEMA}.published_chunks AS"
        + _view(",\n           c.tsv_index,\n           c.tsv_folded")
    )


def downgrade() -> None:
    # A view cannot lose a column in place.
    op.execute(f"DROP VIEW {SCHEMA}.published_chunks")
    op.execute(f"CREATE VIEW {SCHEMA}.published_chunks AS" + _view(""))
    op.execute(f"GRANT SELECT ON {SCHEMA}.published_chunks TO knowledge_ai_ro")
    for column in ("tsv_folded", "tsv_index"):
        op.drop_index(f"ix_chunks_{column}", table_name="chunks", schema=SCHEMA)
        op.drop_column("chunks", column, schema=SCHEMA)
    op.drop_column("chunks", "index_text", schema=SCHEMA)
