"""Users, groups, and memberships (SEC-03, SEC-18, SEC-19).

Users carry a pseudonymous ID, roles, a clearance, and an argon2 password hash. No column holds
a name. Groups are opaque IDs. A membership links a learner to a group, or assigns an instructor
to one.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-27 10:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("username", sa.Text, nullable=False, unique=True),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("roles", postgresql.ARRAY(sa.Text), nullable=False),
        sa.Column("clearance", sa.Text, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "roles <@ ARRAY['learner','instructor','content_owner','admin']::text[] "
            "AND cardinality(roles) > 0",
            name="users_roles_known",
        ),
        sa.CheckConstraint(
            "clearance IN ('public','internal','restricted')", name="users_clearance_known"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "groups",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "memberships",
        sa.Column(
            "group_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("member_role", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("group_id", "user_id", "member_role"),
        sa.CheckConstraint(
            "member_role IN ('learner','instructor')", name="memberships_role_known"
        ),
        schema=SCHEMA,
    )
    op.create_index("memberships_user_idx", "memberships", ["user_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("memberships_user_idx", table_name="memberships", schema=SCHEMA)
    op.drop_table("memberships", schema=SCHEMA)
    op.drop_table("groups", schema=SCHEMA)
    op.drop_table("users", schema=SCHEMA)
