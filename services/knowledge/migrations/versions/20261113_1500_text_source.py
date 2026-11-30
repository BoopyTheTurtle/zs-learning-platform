"""OCR: a version records where its text came from.

Adds `text_source` (`file` or `ocr`) and `ocr_engine` to a version. An engine reads the page
images of a scanned PDF (DOC-03); the mark tells a reviewer to check that text against the
pages. Every version stored before this migration read its file's own text, so it gets `file`.

Revision ID: text_source
Revises: publish_lifecycle
Create Date: 2026-11-13 15:00
"""

import sqlalchemy as sa
from alembic import op

revision = "text_source"
down_revision = "publish_lifecycle"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"


def upgrade() -> None:
    op.add_column(
        "document_versions",
        sa.Column("text_source", sa.Text(), nullable=False, server_default="file"),
        schema=SCHEMA,
    )
    op.add_column("document_versions", sa.Column("ocr_engine", sa.Text()), schema=SCHEMA)
    op.create_check_constraint(
        "ck_versions_text_source",
        "document_versions",
        "text_source IN ('file', 'ocr')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_versions_ocr_engine",
        "document_versions",
        "(text_source = 'ocr') = (ocr_engine IS NOT NULL)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    # Drops the mark: after this, nothing says which versions an engine read.
    op.drop_constraint("ck_versions_ocr_engine", "document_versions", schema=SCHEMA)
    op.drop_constraint("ck_versions_text_source", "document_versions", schema=SCHEMA)
    op.drop_column("document_versions", "ocr_engine", schema=SCHEMA)
    op.drop_column("document_versions", "text_source", schema=SCHEMA)
