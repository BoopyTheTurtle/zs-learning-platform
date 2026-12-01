"""The owner of a course: the instructor who alone, besides content owners, changes it (#305).

Every course existing before this revision gets its creator (`created_by`) as owner. The
column is NOT NULL, and `created_by` is NOT NULL too, so every row gets an owner. A creator
with no user row still owns the course; a content owner can transfer it
(`PUT /v1/courses/{course_id}/owner`). No foreign key: `created_by` has none either, and a
course outlives the deactivation of its owner. The table grant of `core_app_grants` covers the
new column.

Revision ID: course_owner
Revises: merge_access_and_suggestions
Create Date: 2026-12-02 05:00
"""

import sqlalchemy as sa
from alembic import op

revision = "course_owner"
down_revision = "merge_access_and_suggestions"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column("learning_courses", sa.Column("owner_id", sa.Text, nullable=True), schema=SCHEMA)
    op.execute(f"UPDATE {SCHEMA}.learning_courses SET owner_id = created_by")
    op.alter_column("learning_courses", "owner_id", nullable=False, schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("learning_courses", "owner_id", schema=SCHEMA)
