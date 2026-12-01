"""Tables of the LTI 1.3 tool: states, identities, contexts, codes, deep-link requests (#257).

A launch maps the platform's issuer and subject to a pseudonymous user and the platform's course
to a group. No column holds a name or an e-mail address (ADR-0012). `core_app` gets row rights on
each table here, because no default privilege grants them (SEC-25).

Revision ID: lti_launch
Revises: drop_lesson_model
Create Date: 2026-12-01 23:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "lti_launch"
down_revision = "drop_lesson_model"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"
TABLES = (
    "lti_states",
    "lti_identities",
    "lti_contexts",
    "lti_launch_codes",
    "lti_deep_link_requests",
)


def _timestamp(name: str, nullable: bool = False, default: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default else None,
    )


def _user() -> sa.Column:
    return sa.Column(
        "user_id", sa.Text, sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "lti_states",
        sa.Column("state_hash", sa.Text, primary_key=True),
        sa.Column("nonce", sa.Text, nullable=False),
        sa.Column("registration_id", sa.Text, nullable=False),
        _timestamp("created_at", default=True),
        _timestamp("expires_at"),
        _timestamp("used_at", nullable=True),
        schema=SCHEMA,
    )
    op.create_table(
        "lti_identities",
        sa.Column(
            "user_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("registration_id", sa.Text, nullable=False),
        sa.Column("issuer", sa.Text, nullable=False),
        sa.Column("subject", sa.Text, nullable=False),
        _timestamp("created_at", default=True),
        sa.UniqueConstraint("issuer", "subject", name="uq_lti_identities_issuer_subject"),
        schema=SCHEMA,
    )
    op.create_table(
        "lti_contexts",
        sa.Column(
            "group_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("registration_id", sa.Text, nullable=False),
        sa.Column("context_id", sa.Text, nullable=False),
        _timestamp("created_at", default=True),
        sa.UniqueConstraint(
            "registration_id", "context_id", name="uq_lti_contexts_registration_context"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "lti_launch_codes",
        sa.Column("code_hash", sa.Text, primary_key=True),
        _user(),
        sa.Column("launch", JSONB, nullable=False),
        _timestamp("created_at", default=True),
        _timestamp("expires_at"),
        _timestamp("used_at", nullable=True),
        schema=SCHEMA,
    )
    op.create_table(
        "lti_deep_link_requests",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        _user(),
        sa.Column("registration_id", sa.Text, nullable=False),
        sa.Column("deployment_id", sa.Text, nullable=False),
        sa.Column("return_url", sa.Text, nullable=False),
        sa.Column("data", sa.Text),
        sa.Column("accept_multiple", sa.Boolean, nullable=False),
        _timestamp("created_at", default=True),
        _timestamp("used_at", nullable=True),
        schema=SCHEMA,
    )
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{table} TO {APP_ROLE}")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema=SCHEMA)
