"""Per-test settings and the final test (LRN-09, #109).

- `learning_modules` gains `test_pass_mark_percent` and `test_max_attempts`. Null means the
  module test keeps the default: the setting's pass mark and no attempt limit.
- `learning_final_tests`: at most one per course, with its pass mark, attempt limit (null is
  unlimited), and composition (`pick` or `random_per_module`).
- `learning_test_attempts`: an attempt belongs to a module test (`module_id`) or to a final test
  (`final_test_id`), never both. `test_id` names the test in both cases.

Revision ID: final_test
Revises: question_level
Create Date: 2026-11-12 15:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "final_test"
down_revision = "question_level"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column(
        "learning_modules", sa.Column("test_pass_mark_percent", sa.Integer), schema=SCHEMA
    )
    op.add_column("learning_modules", sa.Column("test_max_attempts", sa.Integer), schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_modules_test_settings",
        "learning_modules",
        "(test_pass_mark_percent IS NULL OR test_pass_mark_percent BETWEEN 1 AND 100)"
        " AND (test_max_attempts IS NULL OR test_max_attempts >= 1)",
        schema=SCHEMA,
    )

    op.create_table(
        "learning_final_tests",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "course_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pass_mark_percent", sa.Integer, nullable=False),
        sa.Column("max_attempts", sa.Integer),
        sa.Column("composition", JSONB, nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("course_id", name="uq_learning_final_tests_course"),
        sa.CheckConstraint(
            "pass_mark_percent BETWEEN 1 AND 100 AND (max_attempts IS NULL OR max_attempts >= 1)",
            name="ck_learning_final_tests_settings",
        ),
        schema=SCHEMA,
    )

    op.alter_column("learning_test_attempts", "module_id", nullable=True, schema=SCHEMA)
    op.add_column(
        "learning_test_attempts",
        sa.Column(
            "final_test_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_final_tests.id", ondelete="CASCADE"),
        ),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_learning_attempts_one_test",
        "learning_test_attempts",
        "(module_id IS NULL) <> (final_test_id IS NULL)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("ck_learning_attempts_one_test", "learning_test_attempts", schema=SCHEMA)
    # A final-test attempt has no module; it cannot survive the return of NOT NULL.
    op.execute(f"DELETE FROM {SCHEMA}.learning_test_attempts WHERE final_test_id IS NOT NULL")
    op.drop_column("learning_test_attempts", "final_test_id", schema=SCHEMA)
    op.alter_column("learning_test_attempts", "module_id", nullable=False, schema=SCHEMA)
    op.drop_table("learning_final_tests", schema=SCHEMA)
    op.drop_constraint("ck_learning_modules_test_settings", "learning_modules", schema=SCHEMA)
    op.drop_column("learning_modules", "test_max_attempts", schema=SCHEMA)
    op.drop_column("learning_modules", "test_pass_mark_percent", schema=SCHEMA)
