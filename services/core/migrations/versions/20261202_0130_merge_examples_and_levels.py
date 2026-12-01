"""Join the two heads that `grade_examples` (#235) and `practice_levels` (#226) left.

Both revisions follow `review_note`: their pull requests merged minutes apart, each tested
against a `main` that lacked the other. `alembic upgrade head` refuses two heads, so core would
not start. This revision follows both and changes nothing in the database; a database at either
head, or at `review_note`, upgrades through it.

Revision ID: merge_examples_and_levels
Revises: grade_examples, practice_levels
Create Date: 2026-12-02 01:30
"""

revision = "merge_examples_and_levels"
down_revision = ("grade_examples", "practice_levels")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
