"""A question carries a cognitive level (contracts/core.openapi.yaml, `QuestionLevel`).

`learning_questions` gains `level`: 1 remember, 2 understand, 3 apply, after Bloom's taxonomy.
Null means nobody has set it, which is true of every question written before this revision.

Revision ID: question_level
Revises: human_review
Create Date: 2026-11-12 13:00
"""

import sqlalchemy as sa
from alembic import op

revision = "question_level"
down_revision = "human_review"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_questions", sa.Column("level", sa.SmallInteger), schema=SCHEMA)
    op.create_check_constraint(
        "ck_learning_questions_level",
        "learning_questions",
        "level IS NULL OR level IN (1, 2, 3)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("ck_learning_questions_level", "learning_questions", schema=SCHEMA)
    op.drop_column("learning_questions", "level", schema=SCHEMA)
