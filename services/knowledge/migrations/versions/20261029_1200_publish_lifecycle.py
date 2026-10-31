"""Upload is approval (ADR-0016): a version is published, then superseded or withdrawn.

Renames the statuses `approved` to `published` and `revoked` to `withdrawn`, and the columns
that record who and when. A version that waited in review (`in_review`, `extracted`) becomes
`processed`: it stays unsearchable until a curator publishes it through the deprecated approve
call. A rejected version becomes `withdrawn`, with its rejection kept. The AI role's view of
approved chunks is replaced by `published_chunks`, the chunks of the one published version of
each document.

Revision ID: publish_lifecycle
Revises: 0005
Create Date: 2026-10-29 12:00
"""

import sqlalchemy as sa
from alembic import op

revision = "publish_lifecycle"
down_revision = "0005"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
OLD_STATUSES = (
    "'uploaded', 'scanned', 'extracted', 'in_review', "
    "'approved', 'superseded', 'revoked', 'rejected', 'deleted'"
)
NEW_STATUSES = (
    "'uploaded', 'scanned', 'processed', 'published', 'superseded', 'withdrawn', 'deleted'"
)
RANK = "CASE {c} WHEN 'restricted' THEN 3 WHEN 'internal' THEN 2 ELSE 1 END"


def _view(name: str, status: str) -> str:
    # The effective classification is the stricter of the chunk's and the document's, so raising
    # a document's level hides its chunks at once, before any rewrite of the chunk rows.
    return f"""
    CREATE VIEW {SCHEMA}.{name} AS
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
    WHERE v.status = '{status}'
    """


def _rename(table_columns: dict[str, str]) -> None:
    for old, new in table_columns.items():
        op.alter_column("document_versions", old, new_column_name=new, schema=SCHEMA)


def upgrade() -> None:
    op.execute(f"DROP VIEW {SCHEMA}.approved_chunks")
    op.drop_index("uq_versions_one_approved", table_name="document_versions", schema=SCHEMA)
    op.drop_constraint("ck_versions_status", "document_versions", schema=SCHEMA)
    op.drop_constraint("ck_versions_rejected_fields", "document_versions", schema=SCHEMA)

    _rename(
        {
            "approved_at": "published_at",
            "approved_by": "published_by",
            "revoked_at": "withdrawn_at",
            "revoked_by": "withdrawn_by",
        }
    )
    t = f"{SCHEMA}.document_versions"
    op.execute(
        f"UPDATE {t} SET withdrawn_at = rejected_at, withdrawn_by = rejected_by,"
        " status = 'withdrawn' WHERE status = 'rejected'"
    )
    op.execute(f"UPDATE {t} SET status = 'published' WHERE status = 'approved'")
    op.execute(f"UPDATE {t} SET status = 'withdrawn' WHERE status = 'revoked'")
    op.execute(f"UPDATE {t} SET status = 'processed' WHERE status IN ('extracted', 'in_review')")

    op.create_check_constraint(
        "ck_versions_status", "document_versions", f"status IN ({NEW_STATUSES})", schema=SCHEMA
    )
    # At most one published version per document: publishing a new one supersedes the old one.
    op.create_index(
        "uq_versions_one_published",
        "document_versions",
        ["document_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'published'"),
    )
    op.execute(_view("published_chunks", "published"))
    op.execute(f"GRANT SELECT ON {SCHEMA}.published_chunks TO knowledge_ai_ro")


def downgrade() -> None:
    op.execute(f"DROP VIEW {SCHEMA}.published_chunks")
    op.drop_index("uq_versions_one_published", table_name="document_versions", schema=SCHEMA)
    op.drop_constraint("ck_versions_status", "document_versions", schema=SCHEMA)

    t = f"{SCHEMA}.document_versions"
    op.execute(f"UPDATE {t} SET status = 'in_review' WHERE status = 'processed'")
    # A rejected version kept its reason; the other withdrawn versions were revoked.
    op.execute(
        f"UPDATE {t} SET status = 'rejected'"
        " WHERE status = 'withdrawn' AND reject_reason IS NOT NULL"
    )
    op.execute(f"UPDATE {t} SET status = 'revoked' WHERE status = 'withdrawn'")
    op.execute(f"UPDATE {t} SET status = 'approved' WHERE status = 'published'")
    _rename(
        {
            "published_at": "approved_at",
            "published_by": "approved_by",
            "withdrawn_at": "revoked_at",
            "withdrawn_by": "revoked_by",
        }
    )
    op.create_check_constraint(
        "ck_versions_status", "document_versions", f"status IN ({OLD_STATUSES})", schema=SCHEMA
    )
    op.create_check_constraint(
        "ck_versions_rejected_fields",
        "document_versions",
        "(status = 'rejected') = (rejected_at IS NOT NULL AND rejected_by IS NOT NULL"
        " AND reject_reason IS NOT NULL)",
        schema=SCHEMA,
    )
    op.create_index(
        "uq_versions_one_approved",
        "document_versions",
        ["document_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'approved'"),
    )
    op.execute(_view("approved_chunks", "approved"))
    op.execute(f"GRANT SELECT ON {SCHEMA}.approved_chunks TO knowledge_ai_ro")
