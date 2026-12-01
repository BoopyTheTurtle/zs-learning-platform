"""Tutor conversations: what a learner asked the assistant about an answer or a slide (#229).

`tutor_conversations` belongs to one learner; `tutor_turns` holds each question with its context
and knowledge's answer as returned. Only the learner reads the text (AST-03, SEC-19). An
instructor reads counts per module, which core computes from `tutor_turns.module_id`. Core deletes
a conversation that has not been asked in for `TUTOR_RETENTION_DAYS` days, and the learner's
deletion removes it too (cascade). `core_app` gets row rights on both tables, because no default
privilege grants them (SEC-25).

Revision ID: tutor_conversations
Revises: lti_grade_return
Create Date: 2026-12-02 03:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "tutor_conversations"
down_revision = "lti_grade_return"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"
TABLES = ("tutor_conversations", "tutor_turns")


def upgrade() -> None:
    op.create_table(
        "tutor_conversations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "learner_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_tutor_conversations_learner",
        "tutor_conversations",
        ["learner_id", "updated_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "tutor_turns",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "conversation_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.tutor_conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("context", JSONB),
        # The module the turn counts for; set null when the module goes, so a turn then counts
        # under no module.
        sa.Column(
            "module_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="SET NULL"),
        ),
        sa.Column("answer", JSONB, nullable=False),
        sa.UniqueConstraint("conversation_id", "position", name="uq_tutor_turns_position"),
        schema=SCHEMA,
    )
    op.create_index("ix_tutor_turns_module", "tutor_turns", ["module_id"], schema=SCHEMA)
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{table} TO {APP_ROLE}")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema=SCHEMA)
