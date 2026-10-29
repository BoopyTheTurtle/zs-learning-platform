"""Problem reports on a question or a slide (LRN-15, SEC-19, #107).

One table. A report names the reporter's role, never the reporter. A closed report always
says who closed it and when. No AI reads or acts on these rows.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-29 15:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.create_table(
        "problem_reports",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("target_type", sa.Text, nullable=False),
        sa.Column("question_id", UUID(as_uuid=True)),
        sa.Column("question_version", sa.Integer),
        sa.Column(
            "course_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "module_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page", sa.Integer),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),
        sa.Column("reporter_role", sa.Text, nullable=False),
        sa.Column("note", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("closed_by", sa.Text),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("owner_note", sa.Text),
        sa.CheckConstraint(
            "(target_type = 'question' AND question_id IS NOT NULL AND page IS NULL)"
            " OR (target_type = 'module_page' AND question_id IS NULL AND page >= 1)",
            name="ck_problem_reports_target",
        ),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_problem_reports_status"),
        sa.CheckConstraint(
            "reporter_role IN ('learner', 'instructor')", name="ck_problem_reports_role"
        ),
        sa.CheckConstraint(
            "status = 'open' OR (closed_by IS NOT NULL AND closed_at IS NOT NULL"
            " AND owner_note IS NOT NULL)",
            name="ck_problem_reports_closed",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_problem_reports_open",
        "problem_reports",
        ["module_id", "created_at"],
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.drop_table("problem_reports", schema=SCHEMA)
