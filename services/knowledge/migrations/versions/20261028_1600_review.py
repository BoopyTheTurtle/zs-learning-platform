"""Review: a version in review can be rejected.

Adds the status `rejected` and the columns that record who rejected a version, when, and why.
The reason is a code from a short list, never free text. The read-only AI role is unaffected: it
sees only the view of approved chunks, and a rejected version is not approved.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-28 16:00
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
OLD_STATUSES = (
    "'uploaded', 'scanned', 'extracted', 'in_review', "
    "'approved', 'superseded', 'revoked', 'deleted'"
)
NEW_STATUSES = (
    "'uploaded', 'scanned', 'extracted', 'in_review', "
    "'approved', 'superseded', 'revoked', 'rejected', 'deleted'"
)
REASONS = "'content_wrong', 'extraction_poor', 'outdated', 'duplicate', 'out_of_scope', 'other'"


def upgrade() -> None:
    op.add_column(
        "document_versions", sa.Column("rejected_at", sa.DateTime(timezone=True)), schema=SCHEMA
    )
    op.add_column("document_versions", sa.Column("rejected_by", sa.Text), schema=SCHEMA)
    op.add_column("document_versions", sa.Column("reject_reason", sa.Text), schema=SCHEMA)
    op.drop_constraint("ck_versions_status", "document_versions", schema=SCHEMA)
    op.create_check_constraint(
        "ck_versions_status", "document_versions", f"status IN ({NEW_STATUSES})", schema=SCHEMA
    )
    op.create_check_constraint(
        "ck_versions_reject_reason",
        "document_versions",
        f"reject_reason IS NULL OR reject_reason IN ({REASONS})",
        schema=SCHEMA,
    )
    # A rejected version carries who, when, and why; no other version does.
    op.create_check_constraint(
        "ck_versions_rejected_fields",
        "document_versions",
        "(status = 'rejected') = (rejected_at IS NOT NULL AND rejected_by IS NOT NULL"
        " AND reject_reason IS NOT NULL)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    # A rejected version has no place in the old lifecycle; it returns to review.
    op.drop_constraint("ck_versions_rejected_fields", "document_versions", schema=SCHEMA)
    op.drop_constraint("ck_versions_reject_reason", "document_versions", schema=SCHEMA)
    op.drop_constraint("ck_versions_status", "document_versions", schema=SCHEMA)
    op.execute(
        f"UPDATE {SCHEMA}.document_versions SET status = 'in_review' WHERE status = 'rejected'"
    )
    op.create_check_constraint(
        "ck_versions_status", "document_versions", f"status IN ({OLD_STATUSES})", schema=SCHEMA
    )
    for column in ("rejected_at", "rejected_by", "reject_reason"):
        op.drop_column("document_versions", column, schema=SCHEMA)
