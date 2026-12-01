"""Drafting runs as a job with a status (#242, AUT-02, SEC-25).

`drafting_jobs` holds one row per run of question drafting: its request, status, progress, and
result. A partial unique index allows one queued or running job per module. `core_app` gets row
rights, because no default privilege grants them.

Revision ID: drafting_jobs
Revises: module_page_range
Create Date: 2026-12-02 07:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "drafting_jobs"
down_revision = "module_page_range"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"


def upgrade() -> None:
    op.create_table(
        "drafting_jobs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "module_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text, nullable=False, server_default="questions"),
        sa.Column("status", sa.Text, nullable=False, server_default="queued"),
        sa.Column("request", JSONB),
        sa.Column("requested_by", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("progress", JSONB),
        sa.Column("result", JSONB),
        sa.Column("error", JSONB),
        sa.CheckConstraint("kind IN ('questions')", name="ck_drafting_jobs_kind"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed')", name="ck_drafting_jobs_status"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_drafting_jobs_one_active",
        "drafting_jobs",
        ["module_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_drafting_jobs_module", "drafting_jobs", ["module_id", "created_at"], schema=SCHEMA
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.drafting_jobs TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_table("drafting_jobs", schema=SCHEMA)
