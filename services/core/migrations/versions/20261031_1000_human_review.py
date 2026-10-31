"""Human review of grades (PRN-08, LRN-14, SEC-19, #106).

- `learning_grades` gains `graded_by` and `comment`. A human grade names the instructor who made
  it and may carry a comment; any other grade has neither.
- `learning_answers` gains `review_requested_at` (the learner asked a human to review an AI grade)
  and `review_resolved_at` (a human graded the answer). Together with `grade_state` and
  `review_reason` they place an answer in the instructors' review queue.

Revision ID: human_review
Revises: audit_event_id
Create Date: 2026-10-31 10:00
"""

import sqlalchemy as sa
from alembic import op

revision = "human_review"
down_revision = "audit_event_id"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_grades", sa.Column("graded_by", sa.Text), schema=SCHEMA)
    op.add_column("learning_grades", sa.Column("comment", sa.Text), schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_grades_human_fields",
        "learning_grades",
        "(evaluated_by = 'human') = (graded_by IS NOT NULL)",
        schema=SCHEMA,
    )
    op.add_column(
        "learning_answers",
        sa.Column("review_requested_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )
    op.add_column(
        "learning_answers",
        sa.Column("review_resolved_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("learning_answers", "review_resolved_at", schema=SCHEMA)
    op.drop_column("learning_answers", "review_requested_at", schema=SCHEMA)
    op.drop_constraint("ck_learning_grades_human_fields", "learning_grades", schema=SCHEMA)
    op.drop_column("learning_grades", "comment", schema=SCHEMA)
    op.drop_column("learning_grades", "graded_by", schema=SCHEMA)
