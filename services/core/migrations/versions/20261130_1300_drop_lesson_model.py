"""The retired lesson model leaves: the file-loaded content tables and the lesson test tables.

ADR-0015 moved courses, modules, questions, and attempts into the `learning_*` tables. Nothing
reads the nine tables below any more (#171, #184). Their rows are synthetic (ADR-0008), so the
upgrade keeps none. The audit log is untouched: old `content.approve` entries stay and the
chain still verifies.

The downgrade recreates the tables empty, in the shape revisions 0003 and 0004 gave them. It
brings back no row. It runs after `core_app_grants`, which grants on these tables while they
still exist.

Revision ID: drop_lesson_model
Revises: core_app_grants
Create Date: 2026-11-30 10:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "drop_lesson_model"
down_revision = "core_app_grants"
branch_labels = None
depends_on = None

SCHEMA = "core"

# Children before parents: the lesson test tables point at lessons and questions.
RETIRED = (
    "lesson_progress",
    "quiz_answers",
    "quiz_attempts",
    "questions",
    "lessons",
    "topics",
    "modules",
    "courses",
    "glossary_terms",
)


def upgrade() -> None:
    for name in RETIRED:
        op.drop_table(name, schema=SCHEMA)


def _create_content(name: str, *columns: sa.Column) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("current", sa.Boolean, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("source", JSONB),
        sa.Column("approved_by", sa.Text),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.Column(
            "loaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        *columns,
        sa.PrimaryKeyConstraint("id", "version", name=f"pk_{name}"),
        sa.CheckConstraint("version >= 1", name=f"ck_{name}_version"),
        sa.CheckConstraint("status IN ('draft', 'approved')", name=f"ck_{name}_status"),
        sa.CheckConstraint(
            "status <> 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name=f"ck_{name}_approval",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        f"uq_{name}_current",
        name,
        ["id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("current"),
    )


def _create_content_tables() -> None:
    _create_content(
        "glossary_terms",
        sa.Column("en", sa.Text, nullable=False),
        sa.Column("lv", sa.Text, nullable=False),
    )
    _create_content(
        "courses",
        sa.Column("title", JSONB, nullable=False),
        sa.Column("safety_critical", sa.Boolean, nullable=False),
    )
    _create_content(
        "modules",
        sa.Column("course_id", sa.Text, nullable=False),
        sa.Column("title", JSONB, nullable=False),
    )
    _create_content(
        "topics",
        sa.Column("module_id", sa.Text, nullable=False),
        sa.Column("title", JSONB, nullable=False),
    )
    _create_content(
        "lessons",
        sa.Column("module_id", sa.Text, nullable=False),
        sa.Column("topic_id", sa.Text, nullable=False),
        sa.Column("tier", sa.Text, nullable=False),
        sa.Column("title", JSONB, nullable=False),
        sa.Column("blocks", JSONB, nullable=False),
        sa.Column("terms", JSONB, nullable=False),
    )
    _create_content(
        "questions",
        sa.Column("lesson_id", sa.Text, nullable=False),
        sa.Column("objective", sa.Text, nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("critical", sa.Boolean, nullable=False),
        sa.Column("tier", sa.Text, nullable=False),
        sa.Column("image", sa.Text),
        sa.Column("text", JSONB, nullable=False),
        sa.Column("options", JSONB, nullable=False),
        sa.Column("answer", JSONB, nullable=False),
        sa.Column("explanation", JSONB, nullable=False),
        sa.Column("topics", JSONB, nullable=False),
        sa.Column("terms", JSONB, nullable=False),
        sa.Column("blocks", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )


def _create_lesson_test_tables() -> None:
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
    _create_content_tables()
    _create_lesson_test_tables()
    # The owner role creates them, so `core_app` gets its row rights again (#189).
    for table in RETIRED:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{table} TO core_app")
