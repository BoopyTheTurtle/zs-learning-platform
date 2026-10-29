"""AI grades of free-text answers, and the demo flag on users (PRN-08, LRN-14, SEC-23, #105).

- `learning_grades` gains the fields of an AI grade: the reason, the quote and the page it was
  checked against, the points the model judged, and the generation record (model, version,
  provider, prompt version, locality). A grade made by the AI always has all of them; a rule or
  human grade has none.
- `learning_answers.review_reason` says why a pending answer waits for a human: `grader_human`,
  `ai_off`, or `ai_unverified`.
- `users.demo` marks the fake learners of the showcase. Only their answers may reach the labeled
  hosted model (ADR-0014); everyone else's stay on the local one. It defaults to false, so a
  missing value fails safe.

Revision ID: ai_grades
Revises: 0008
Create Date: 2026-10-29 18:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "ai_grades"
down_revision = "0008"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_grades", sa.Column("reason", sa.Text), schema=SCHEMA)
    op.add_column("learning_grades", sa.Column("quote", sa.Text), schema=SCHEMA)
    op.add_column("learning_grades", sa.Column("source_page", sa.Integer), schema=SCHEMA)
    op.add_column("learning_grades", sa.Column("points", JSONB), schema=SCHEMA)
    op.add_column("learning_grades", sa.Column("generation", JSONB), schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_grades_ai_fields",
        "learning_grades",
        "evaluated_by <> 'ai' OR (reason IS NOT NULL AND quote IS NOT NULL "
        "AND source_page IS NOT NULL AND points IS NOT NULL AND generation IS NOT NULL)",
        schema=SCHEMA,
    )
    op.add_column("learning_answers", sa.Column("review_reason", sa.Text), schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_answers_review_reason",
        "learning_answers",
        "review_reason IS NULL OR review_reason IN ('grader_human', 'ai_off', 'ai_unverified')",
        schema=SCHEMA,
    )
    op.add_column(
        "users",
        sa.Column("demo", sa.Boolean, nullable=False, server_default=sa.false()),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("users", "demo", schema=SCHEMA)
    op.drop_constraint("ck_learning_answers_review_reason", "learning_answers", schema=SCHEMA)
    op.drop_column("learning_answers", "review_reason", schema=SCHEMA)
    op.drop_constraint("ck_learning_grades_ai_fields", "learning_grades", schema=SCHEMA)
    for column in ("generation", "points", "source_page", "quote", "reason"):
        op.drop_column("learning_grades", column, schema=SCHEMA)
