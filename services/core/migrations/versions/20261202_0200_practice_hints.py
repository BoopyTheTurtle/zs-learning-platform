"""Hints in practice: the steps a learner took on a question, and the nudge (AST-04, #227).

`learning_attempt_questions` gains two columns, used by practice attempts only:
- `hints_used`: the hint steps the learner asked for before answering, ascending; `[]` when none.
  Step 3 in it marks the answer as assisted.
- `hint_nudge`: what step 1 returned, so a repeated step returns the same hint: the matched
  learning outcome (approved content), or the model-written sentence with what produced it.

No table is new, so `core_app` needs no new grant.

Revision ID: practice_hints
Revises: merge_examples_and_levels
Create Date: 2026-12-02 02:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "practice_hints"
down_revision = "merge_examples_and_levels"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column(
        "learning_attempt_questions",
        sa.Column("hints_used", JSONB, nullable=False, server_default="[]"),
        schema=SCHEMA,
    )
    op.add_column("learning_attempt_questions", sa.Column("hint_nudge", JSONB), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("learning_attempt_questions", "hint_nudge", schema=SCHEMA)
    op.drop_column("learning_attempt_questions", "hints_used", schema=SCHEMA)
