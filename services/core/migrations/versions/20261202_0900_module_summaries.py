"""Module summaries and key terms (#243, AUT-03, CNT-03, ADR-0011).

`module_summaries` holds the summary and key terms of a module: at most one draft and at most
one approved row per module (two partial unique indexes). The check on `proposals.kind` gains
`module_summary`. `core_app` gets row rights, because no default privilege grants them.

Revision ID: module_summaries
Revises: merge_roster_and_drafting_jobs
Create Date: 2026-12-02 09:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "module_summaries"
down_revision = "merge_roster_and_drafting_jobs"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"


def upgrade() -> None:
    op.create_table(
        "module_summaries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "module_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("status", sa.Text, nullable=False, server_default="draft"),
        sa.Column("origin", sa.Text, nullable=False),
        sa.Column("sentences", JSONB, nullable=False),
        sa.Column("terms", JSONB, nullable=False),
        sa.Column("generation", JSONB),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("approved_by", sa.Text),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('draft', 'approved')", name="ck_module_summaries_status"),
        sa.CheckConstraint("origin IN ('ai', 'human')", name="ck_module_summaries_origin"),
        schema=SCHEMA,
    )
    for status in ("draft", "approved"):
        op.create_index(
            f"uq_module_summaries_{status}",
            "module_summaries",
            ["module_id"],
            unique=True,
            postgresql_where=sa.text(f"status = '{status}'"),
            schema=SCHEMA,
        )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.module_summaries TO {APP_ROLE}")
    op.drop_constraint("ck_proposals_kind", "proposals", schema=SCHEMA)
    op.create_check_constraint(
        "ck_proposals_kind",
        "proposals",
        "kind IN ('question', 'course_publication', 'module_summary')",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM {SCHEMA}.proposals WHERE kind = 'module_summary'")
    op.drop_constraint("ck_proposals_kind", "proposals", schema=SCHEMA)
    op.create_check_constraint(
        "ck_proposals_kind",
        "proposals",
        "kind IN ('question', 'course_publication')",
        schema=SCHEMA,
    )
    op.drop_table("module_summaries", schema=SCHEMA)
