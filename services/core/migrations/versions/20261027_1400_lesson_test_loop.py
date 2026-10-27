"""Lesson test loop: attempts, answers, progress, and the blocks a question tests.

`quiz_answers` names the question version and the lesson version it answered, with composite
foreign keys into the versioned content tables (CNT-05). No column holds a name (ADR-0012).
`questions.blocks` lists the lesson blocks a question tests; rule R2 shows them again after a
miss. It defaults to an empty list, so existing rows stay valid.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-27 14:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column("blocks", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        schema=SCHEMA,
    )

    op.create_table(
        "quiz_attempts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "learner_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("lesson_id", sa.Text, nullable=False),
        sa.Column("lesson_version", sa.Integer, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("correct_count", sa.Integer),
        sa.Column("total_count", sa.Integer),
        sa.Column("critical_missed", sa.Integer),
        sa.Column("passed", sa.Boolean),
        sa.Column("rules", JSONB, nullable=False),
        sa.Column("retry_of", UUID(as_uuid=True)),
        sa.ForeignKeyConstraint(
            ["lesson_id", "lesson_version"],
            [f"{SCHEMA}.lessons.id", f"{SCHEMA}.lessons.version"],
            name="fk_quiz_attempts_lesson",
        ),
        sa.CheckConstraint("kind IN ('first', 'retry')", name="ck_quiz_attempts_kind"),
        sa.CheckConstraint("number >= 1", name="ck_quiz_attempts_number"),
        sa.CheckConstraint(
            "(submitted_at IS NULL) = (passed IS NULL)", name="ck_quiz_attempts_submitted"
        ),
        sa.UniqueConstraint("learner_id", "lesson_id", "number", name="uq_quiz_attempts_number"),
        schema=SCHEMA,
    )
    # One open attempt per learner and lesson, whatever the callers do at the same time.
    op.create_index(
        "uq_quiz_attempts_open",
        "quiz_attempts",
        ["learner_id", "lesson_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("submitted_at IS NULL"),
    )

    op.create_table(
        "quiz_answers",
        sa.Column(
            "attempt_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.quiz_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("question_id", sa.Text, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("learner_id", sa.Text, nullable=False),
        sa.Column("lesson_id", sa.Text, nullable=False),
        sa.Column("lesson_version", sa.Integer, nullable=False),
        sa.Column("question_version", sa.Integer, nullable=False),
        sa.Column("submitted_answer", JSONB),
        sa.Column("is_correct", sa.Boolean),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("attempt_id", "question_id", name="pk_quiz_answers"),
        sa.ForeignKeyConstraint(
            ["question_id", "question_version"],
            [f"{SCHEMA}.questions.id", f"{SCHEMA}.questions.version"],
            name="fk_quiz_answers_question",
        ),
        sa.ForeignKeyConstraint(
            ["lesson_id", "lesson_version"],
            [f"{SCHEMA}.lessons.id", f"{SCHEMA}.lessons.version"],
            name="fk_quiz_answers_lesson",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_quiz_answers_learner_lesson", "quiz_answers", ["learner_id", "lesson_id"], schema=SCHEMA
    )

    op.create_table(
        "lesson_progress",
        sa.Column(
            "learner_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("lesson_id", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_score_percent", sa.Integer),
        sa.Column("passed_at", sa.DateTime(timezone=True)),
        sa.Column("passed_lesson_version", sa.Integer),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("learner_id", "lesson_id", name="pk_lesson_progress"),
        sa.CheckConstraint("status IN ('in_progress', 'passed')", name="ck_lesson_progress_status"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("lesson_progress", schema=SCHEMA)
    op.drop_index("ix_quiz_answers_learner_lesson", table_name="quiz_answers", schema=SCHEMA)
    op.drop_table("quiz_answers", schema=SCHEMA)
    op.drop_index("uq_quiz_attempts_open", table_name="quiz_attempts", schema=SCHEMA)
    op.drop_table("quiz_attempts", schema=SCHEMA)
    op.drop_column("questions", "blocks", schema=SCHEMA)
