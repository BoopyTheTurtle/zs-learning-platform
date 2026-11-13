"""A module may state its learning outcomes (contracts/core.openapi.yaml, `ModuleOutcomes`).

`learning_modules` gains `outcomes`: what a learner can do after the module, in a few short
lines. The drafting prompt carries it. Null means none is stated, which is true of every module
created before this revision.

Revision ID: module_outcomes
Revises: question_level
Create Date: 2026-11-13 09:00
"""

import sqlalchemy as sa
from alembic import op

revision = "module_outcomes"
down_revision = "question_level"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_modules", sa.Column("outcomes", sa.Text), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("learning_modules", "outcomes", schema=SCHEMA)
