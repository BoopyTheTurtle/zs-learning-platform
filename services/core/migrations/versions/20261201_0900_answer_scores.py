"""Partial credit: an answer, a grade, and an attempt carry a score (LRN-14, PRN-08, #233).

- `learning_grades.score`: 0 to 1. Every grade stored before reads all or none: 1 when its
  verdict is `correct`, else 0. An old AI grade that covered some points stays 0, as the learner
  was told then.
- `learning_answers.score`: the score of the current grade; null while the answer awaits one.
  Back-filled from `correct`.
- `learning_test_attempts.score`: the sum of the answers' scores; null while the attempt awaits
  a review. Back-filled from `correct`, so `score_percent` and `passed` keep their values.

No table is new, so `core_app` needs no new grant.

Revision ID: answer_scores
Revises: drop_lesson_model
Create Date: 2026-12-01 09:00
"""

import sqlalchemy as sa
from alembic import op

revision = "answer_scores"
down_revision = "drop_lesson_model"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_grades", sa.Column("score", sa.Numeric(5, 4)), schema=SCHEMA)
    op.execute(
        f"UPDATE {SCHEMA}.learning_grades "
        "SET score = CASE WHEN verdict = 'correct' THEN 1 ELSE 0 END"
    )
    op.alter_column("learning_grades", "score", nullable=False, schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_grades_score",
        "learning_grades",
        "score >= 0 AND score <= 1 AND (verdict = 'correct') = (score = 1)",
        schema=SCHEMA,
    )

    op.add_column("learning_answers", sa.Column("score", sa.Numeric(5, 4)), schema=SCHEMA)
    op.execute(
        f"UPDATE {SCHEMA}.learning_answers SET score = CASE WHEN correct THEN 1 ELSE 0 END "
        "WHERE correct IS NOT NULL"
    )

    op.add_column("learning_test_attempts", sa.Column("score", sa.Numeric(9, 4)), schema=SCHEMA)
    op.execute(
        f"UPDATE {SCHEMA}.learning_test_attempts SET score = correct "
        "WHERE status = 'final' AND correct IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("learning_test_attempts", "score", schema=SCHEMA)
    op.drop_column("learning_answers", "score", schema=SCHEMA)
    op.drop_constraint("ck_learning_grades_score", "learning_grades", schema=SCHEMA)
    op.drop_column("learning_grades", "score", schema=SCHEMA)
