"""A review request carries the learner's note (LRN-14, SEC-19, #234).

`learning_answers.review_note` holds what the learner thinks is wrong with the correction, up to
500 characters, or null. The learner and the instructors of the learner's group read it.

No table is new, so `core_app` needs no new grant.

Revision ID: review_note
Revises: practice_attempts
Create Date: 2026-12-01 23:55
"""

import sqlalchemy as sa
from alembic import op

revision = "review_note"
down_revision = "practice_attempts"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_answers", sa.Column("review_note", sa.Text), schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_answers_review_note",
        "learning_answers",
        "review_note IS NULL OR (review_requested_at IS NOT NULL "
        "AND char_length(review_note) BETWEEN 1 AND 500)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("ck_learning_answers_review_note", "learning_answers", schema=SCHEMA)
    op.drop_column("learning_answers", "review_note", schema=SCHEMA)
