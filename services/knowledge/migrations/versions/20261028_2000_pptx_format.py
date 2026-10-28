"""PPTX: a version may be a slide deck.

Widens the format check to admit `pptx`. Nothing else changes: a deck's slides are the pages of
its version, and its chunks are stored like any other.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-28 20:00
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
OLD_FORMATS = "'pdf', 'docx', 'txt', 'html'"
NEW_FORMATS = "'pdf', 'docx', 'pptx', 'txt', 'html'"


def upgrade() -> None:
    op.drop_constraint("ck_versions_format", "document_versions", schema=SCHEMA)
    op.create_check_constraint(
        "ck_versions_format", "document_versions", f"format IN ({NEW_FORMATS})", schema=SCHEMA
    )


def downgrade() -> None:
    # Fails while a PPTX version exists: remove those versions first, on purpose.
    op.drop_constraint("ck_versions_format", "document_versions", schema=SCHEMA)
    op.create_check_constraint(
        "ck_versions_format", "document_versions", f"format IN ({OLD_FORMATS})", schema=SCHEMA
    )
