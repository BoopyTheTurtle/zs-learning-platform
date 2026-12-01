"""Practice attempts: an attempt outside graded tests (LRN-01, LRN-04, #225).

- `learning_test_attempts.practice_course_id`: set for a practice attempt and for no other. A
  practice attempt belongs to no test, so `test_id` and `pass_mark_percent` become nullable; a
  module practice attempt keeps `module_id`, a course-wide one has none.
- The check `ck_learning_attempts_one_test` gives way to `ck_learning_attempts_kind`: a graded
  attempt names exactly one of module and final test, its test, and its pass mark, as before; a
  practice attempt names its course and no test.
- `learning_attempt_questions.reason`: why practice drew the question (`weak_topic`,
  `your_level`, `stretch`); null in a graded attempt.

No table is new, so `core_app` needs no new grant.

Revision ID: practice_attempts
Revises: drop_lesson_model
Create Date: 2026-12-01 09:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "practice_attempts"
down_revision = "drop_lesson_model"
branch_labels = None
depends_on = None

SCHEMA = "core"

GRADED = (
    "practice_course_id IS NULL AND test_id IS NOT NULL AND pass_mark_percent IS NOT NULL"
    " AND (module_id IS NULL) <> (final_test_id IS NULL)"
)
PRACTICE = "practice_course_id IS NOT NULL AND test_id IS NULL AND final_test_id IS NULL"


def upgrade() -> None:
    op.add_column(
        "learning_test_attempts",
        sa.Column(
            "practice_course_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        ),
        schema=SCHEMA,
    )
    op.alter_column("learning_test_attempts", "test_id", nullable=True, schema=SCHEMA)
    op.alter_column("learning_test_attempts", "pass_mark_percent", nullable=True, schema=SCHEMA)
    op.drop_constraint("ck_learning_attempts_one_test", "learning_test_attempts", schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_attempts_kind",
        "learning_test_attempts",
        f"({GRADED}) OR ({PRACTICE})",
        schema=SCHEMA,
    )
    op.add_column("learning_attempt_questions", sa.Column("reason", sa.Text), schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_attempt_questions_reason",
        "learning_attempt_questions",
        "reason IS NULL OR reason IN ('weak_topic', 'your_level', 'stretch')",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_learning_attempt_questions_reason", "learning_attempt_questions", schema=SCHEMA
    )
    op.drop_column("learning_attempt_questions", "reason", schema=SCHEMA)
    op.drop_constraint("ck_learning_attempts_kind", "learning_test_attempts", schema=SCHEMA)
    # A practice attempt has no test; it cannot survive the return of NOT NULL.
    op.execute(f"DELETE FROM {SCHEMA}.learning_test_attempts WHERE practice_course_id IS NOT NULL")
    op.alter_column("learning_test_attempts", "pass_mark_percent", nullable=False, schema=SCHEMA)
    op.alter_column("learning_test_attempts", "test_id", nullable=False, schema=SCHEMA)
    op.drop_column("learning_test_attempts", "practice_course_id", schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_attempts_one_test",
        "learning_test_attempts",
        "(module_id IS NULL) <> (final_test_id IS NULL)",
        schema=SCHEMA,
    )
