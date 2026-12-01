"""Suggestions of what to fix, raised from use (#248, ANA-03, PRN-07).

`learning_suggestions` holds one row per kind and target, with the numbers that raised it. A
suggestion never edits content; a content owner accepts or dismisses it. `core_app` gets row
rights, because no default privilege grants them (SEC-25).

Revision ID: question_suggestions
Revises: tutor_conversations
Create Date: 2026-12-02 04:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "question_suggestions"
down_revision = "tutor_conversations"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"


def upgrade() -> None:
    op.create_table(
        "learning_suggestions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),
        sa.Column("target", JSONB, nullable=False),
        sa.Column("target_key", sa.Text, nullable=False),
        sa.Column("evidence", JSONB, nullable=False),
        sa.Column(
            "raised_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("decided_by", sa.Text),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("dismiss_reason", sa.Text),
        sa.Column("note", sa.Text),
        sa.CheckConstraint(
            "kind IN ('high_miss_rate', 'ai_overridden', 'dead_distractor', 'unanswered_topic')",
            name="ck_learning_suggestions_kind",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'accepted', 'dismissed')", name="ck_learning_suggestions_status"
        ),
        sa.UniqueConstraint("kind", "target_key", name="uq_learning_suggestions_target"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_learning_suggestions_status",
        "learning_suggestions",
        ["status", "raised_at"],
        schema=SCHEMA,
    )
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.learning_suggestions TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.drop_table("learning_suggestions", schema=SCHEMA)
