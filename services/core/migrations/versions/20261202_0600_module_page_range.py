"""A module may cover a page range of its document (#241, CNT-01, LRN-09, ADR-0015).

`learning_modules` gains `first_page` and `last_page`. Both null (every module created before
this revision) means the module covers the whole document. Both set means the pages
`first_page` to `last_page`, counted from 1; the check keeps them together and in order.
The table grant of `core_app_grants` covers the new columns.

Revision ID: module_page_range
Revises: course_owner
Create Date: 2026-12-02 06:00
"""

import sqlalchemy as sa
from alembic import op

revision = "module_page_range"
down_revision = "course_owner"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_modules", sa.Column("first_page", sa.Integer), schema=SCHEMA)
    op.add_column("learning_modules", sa.Column("last_page", sa.Integer), schema=SCHEMA)
    op.create_check_constraint(
        "learning_modules_page_range",
        "learning_modules",
        "(first_page IS NULL AND last_page IS NULL)"
        " OR (first_page >= 1 AND last_page >= first_page)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("learning_modules_page_range", "learning_modules", schema=SCHEMA)
    op.drop_column("learning_modules", "last_page", schema=SCHEMA)
    op.drop_column("learning_modules", "first_page", schema=SCHEMA)
