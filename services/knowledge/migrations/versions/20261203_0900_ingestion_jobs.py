"""One row per upload that processes in the background (#254, DOC-01, DOC-04, NFR-01).

`version_ingestion` holds the state of a version's ingestion (queued, running, done, failed,
stopped), its four stages (scan, extract, render, index) with a status and an error each, whether
a retry can cure a failure, and how often the worker has claimed it. A version stored before this
revision has no row: it was processed inside its upload request. The worker claims a queued row
with `FOR UPDATE SKIP LOCKED` and stamps `locked_at`; a row that stays `running` past the lease
returns to the queue, or fails after the attempt limit, so no job stays stuck.

Revision ID: ingestion_jobs
Revises: vector_index
Create Date: 2026-12-03 09:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "ingestion_jobs"
down_revision = "vector_index"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"


def upgrade() -> None:
    op.create_table(
        "version_ingestion",
        sa.Column(
            "version_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.document_versions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("stages", JSONB, nullable=False),
        sa.Column("retryable", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("locked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "state IN ('queued', 'running', 'done', 'failed', 'stopped')",
            name="ck_version_ingestion_state",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_version_ingestion_open",
        "version_ingestion",
        ["state", "created_at"],
        schema=SCHEMA,
        postgresql_where=sa.text("state IN ('queued', 'running')"),
    )


def downgrade() -> None:
    op.drop_table("version_ingestion", schema=SCHEMA)
