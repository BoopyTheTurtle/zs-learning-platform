"""Roster sync: where a platform course's members are read, and when they were (#261).

`lti_contexts` gains four columns. `memberships_url` is the roster service a launch named for
the course (Names and Role Provisioning Services 2.0); `sync_requested` marks the course due
after an instructor's launch; `sync_tried_at` and `synced_at` time the last try and the last
success. None holds a name. The table grant of `lti_launch` covers the new columns.

Revision ID: lti_roster_sync
Revises: course_owner
Create Date: 2026-12-02 05:30
"""

import sqlalchemy as sa
from alembic import op

revision = "lti_roster_sync"
down_revision = "course_owner"
branch_labels = None
depends_on = None

SCHEMA = "core"
TABLE = "lti_contexts"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("memberships_url", sa.Text), schema=SCHEMA)
    op.add_column(
        TABLE,
        sa.Column("sync_requested", sa.Boolean, nullable=False, server_default=sa.false()),
        schema=SCHEMA,
    )
    op.add_column(TABLE, sa.Column("sync_tried_at", sa.DateTime(timezone=True)), schema=SCHEMA)
    op.add_column(TABLE, sa.Column("synced_at", sa.DateTime(timezone=True)), schema=SCHEMA)


def downgrade() -> None:
    for column in ("synced_at", "sync_tried_at", "sync_requested", "memberships_url"):
        op.drop_column(TABLE, column, schema=SCHEMA)
