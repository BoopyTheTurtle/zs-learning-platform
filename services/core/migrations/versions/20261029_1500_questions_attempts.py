"""Questions, module-test attempts, answers, and grades (ADR-0015, #104).

- `learning_questions`: a question starts `draft`; only an approved `question` proposal sets
  `approved` (CNT-02, CNT-03). `version` rises with every edit of an approved question (CNT-05).
  The source is a document, version, and page by id; core never joins to knowledge.
- `learning_test_attempts`: one row per attempt at a module test. The test itself is the id in
  `learning_modules.test_id`. At most one attempt per learner and test is open at a time.
- `learning_attempt_questions`: the questions an attempt drew, each as a snapshot, so a later
  edit never changes what an attempt shows or how it was graded (CNT-05).
- `learning_answers` and `learning_grades`: a free-text answer waits as `pending` until #105
  grades it; a choice answer gets a rule grade at submit.
- `proposals`: at most one open `question` proposal per question.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-29 15:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

SCHEMA = "core"


def _fk(column: str, ondelete: str = "CASCADE") -> sa.ForeignKey:
    return sa.ForeignKey(f"{SCHEMA}.{column}", ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "learning_questions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("module_id", UUID(as_uuid=True), _fk("learning_modules.id"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("status", sa.Text, nullable=False, server_default="draft"),
        sa.Column("origin", sa.Text, nullable=False, server_default="human"),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("critical", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("tier", sa.Text, nullable=False, server_default="CLS"),
        sa.Column("text", JSONB, nullable=False),
        sa.Column("explanation", JSONB, nullable=False),
        sa.Column("options", JSONB),
        sa.Column("expected_points", JSONB),
        sa.Column("grader", sa.Text, nullable=False, server_default="human"),
        sa.Column("source_document_id", UUID(as_uuid=True), nullable=False),
        sa.Column("source_version_id", UUID(as_uuid=True), nullable=False),
        sa.Column("source_page", sa.Integer, nullable=False),
        sa.Column("topics", JSONB, nullable=False, server_default="[]"),
        sa.Column("generation", JSONB),
        sa.Column("ever_approved", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("approved_by", sa.Text),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('draft', 'approved')", name="ck_learning_questions_status"),
        sa.CheckConstraint("origin IN ('human', 'ai')", name="ck_learning_questions_origin"),
        sa.CheckConstraint(
            "type IN ('single', 'multi', 'free_text')", name="ck_learning_questions_type"
        ),
        sa.CheckConstraint("tier IN ('CLS', 'medic')", name="ck_learning_questions_tier"),
        sa.CheckConstraint("grader IN ('ai', 'human')", name="ck_learning_questions_grader"),
        sa.CheckConstraint(
            "version >= 1 AND source_page >= 1", name="ck_learning_questions_counts"
        ),
        # An approved question always says who approved it and when (CNT-02).
        sa.CheckConstraint(
            "status <> 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name="ck_learning_questions_approval",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_learning_questions_module", "learning_questions", ["module_id"], schema=SCHEMA
    )

    op.create_table(
        "learning_test_attempts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("test_id", UUID(as_uuid=True), nullable=False),
        sa.Column("module_id", UUID(as_uuid=True), _fk("learning_modules.id"), nullable=False),
        sa.Column("learner_id", sa.Text, _fk("users.id"), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("state", sa.Text, nullable=False, server_default="open"),
        sa.Column("pass_mark_percent", sa.Integer, nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.Text),
        sa.Column("total", sa.Integer),
        sa.Column("correct", sa.Integer),
        sa.Column("score_percent", sa.Integer),
        sa.Column("passed", sa.Boolean),
        sa.CheckConstraint("state IN ('open', 'submitted')", name="ck_learning_attempts_state"),
        sa.CheckConstraint(
            "status IS NULL OR status IN ('final', 'awaiting_review')",
            name="ck_learning_attempts_status",
        ),
        sa.UniqueConstraint("learner_id", "test_id", "number", name="uq_learning_attempts_number"),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_learning_attempts_open",
        "learning_test_attempts",
        ["learner_id", "test_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("state = 'open'"),
    )

    op.create_table(
        "learning_attempt_questions",
        sa.Column(
            "attempt_id",
            UUID(as_uuid=True),
            _fk("learning_test_attempts.id"),
            primary_key=True,
        ),
        sa.Column("question_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("question_version", sa.Integer, nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "learning_answers",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attempt_id", UUID(as_uuid=True), _fk("learning_test_attempts.id"), nullable=False
        ),
        sa.Column("question_id", UUID(as_uuid=True), nullable=False),
        sa.Column("question_version", sa.Integer, nullable=False),
        sa.Column("option_ids", JSONB),
        sa.Column("answer_text", sa.Text),
        sa.Column("correct", sa.Boolean),
        sa.Column("grade_state", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "grade_state IN ('graded', 'pending')", name="ck_learning_answers_grade_state"
        ),
        sa.UniqueConstraint("attempt_id", "question_id", name="uq_learning_answers_question"),
        schema=SCHEMA,
    )

    op.create_table(
        "learning_grades",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("answer_id", UUID(as_uuid=True), _fk("learning_answers.id"), nullable=False),
        sa.Column("verdict", sa.Text, nullable=False),
        sa.Column("evaluated_by", sa.Text, nullable=False),
        sa.Column(
            "graded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("current", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("supersedes", UUID(as_uuid=True)),
        sa.CheckConstraint(
            "verdict IN ('correct', 'incorrect')", name="ck_learning_grades_verdict"
        ),
        sa.CheckConstraint(
            "evaluated_by IN ('rule', 'ai', 'human')", name="ck_learning_grades_evaluated_by"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_learning_grades_current",
        "learning_grades",
        ["answer_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("current"),
    )

    # One open question proposal per question, whatever the callers do at the same time.
    op.create_index(
        "uq_proposals_open_question",
        "proposals",
        ["target_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("kind = 'question' AND status = 'draft'"),
    )


def downgrade() -> None:
    op.drop_index("uq_proposals_open_question", table_name="proposals", schema=SCHEMA)
    for name in (
        "learning_grades",
        "learning_answers",
        "learning_attempt_questions",
        "learning_test_attempts",
        "learning_questions",
    ):
        op.drop_table(name, schema=SCHEMA)
