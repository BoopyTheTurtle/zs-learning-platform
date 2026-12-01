"""Confirmed examples: an instructor's decision kept for the AI grader (PRN-08, SEC-23, #235).

- `learning_grade_examples`: one row per remembered decision on a written answer. It holds the
  answer text, the expected points it judged, the judgement per point, the class of the text
  (`public` from a demo account, `restricted` from a real learner), and the instructor. It
  holds no learner id; the row goes with its answer and with its question.
- `learning_grades.reuse`: on a human grade, false says "do not reuse". Grades stored before
  read as true.

`core_app` gets row rights on the new table here: no default privilege grants them (SEC-25).

Revision ID: grade_examples
Revises: review_note
Create Date: 2026-12-02 00:10
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "grade_examples"
down_revision = "review_note"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"
TABLE = "learning_grade_examples"


def upgrade() -> None:
    op.add_column("learning_grades", sa.Column("reuse", sa.Boolean), schema=SCHEMA)
    op.create_table(
        TABLE,
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "question_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("question_version", sa.Integer, nullable=False),
        sa.Column(
            "answer_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_answers.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("answer_text", sa.Text, nullable=False),
        sa.Column("expected_points", JSONB, nullable=False),
        sa.Column("points", JSONB, nullable=False),
        sa.Column("score", sa.Numeric(5, 4), nullable=False),
        sa.Column("verdict", sa.Text, nullable=False),
        sa.Column("classification", sa.Text, nullable=False),
        sa.Column("graded_by", sa.Text, nullable=False),
        sa.Column("grade_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
        sa.CheckConstraint(
            "classification IN ('public', 'restricted')",
            name="ck_learning_grade_examples_classification",
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 1 AND (verdict = 'correct') = (score = 1)",
            name="ck_learning_grade_examples_score",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_learning_grade_examples_question",
        TABLE,
        ["question_id", "created_at"],
        schema=SCHEMA,
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{TABLE} TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_table(TABLE, schema=SCHEMA)
    op.drop_column("learning_grades", "reuse", schema=SCHEMA)
