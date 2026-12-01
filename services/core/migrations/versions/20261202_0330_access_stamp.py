"""The access-changed stamp: when a user's clearance, roles, or groups last changed (SEC-19, #251).

Core sets `users.access_changed_at` on every change of what a token says about the user, and
refuses a token issued before it. Null means nothing changed since the user was created. The
table grant of `core_app_grants` covers the new column.

Revision ID: access_stamp
Revises: tutor_conversations
Create Date: 2026-12-02 03:30
"""

import sqlalchemy as sa
from alembic import op

revision = "access_stamp"
down_revision = "tutor_conversations"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("access_changed_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("users", "access_changed_at", schema=SCHEMA)
