"""The outbox of xAPI statements (#263, spec #216).

One row is one statement core has to send to the operator's record store, or has sent. The
statement is built when the event happens, so it holds only a pseudonymous actor (ADR-0012):
no name, no e-mail, no answer text. `core_app` gets row rights, because no default privilege
grants them (SEC-25).

Revision ID: xapi_outbox
Revises: merge_roster_and_page_range
Create Date: 2026-12-02 07:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "xapi_outbox"
down_revision = "merge_roster_and_page_range"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"
TABLE = "xapi_outbox"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", UUID(as_uuid=True), primary_key=True),  # the statement's own id
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("statement", JSONB, nullable=False),
        sa.Column("state", sa.Text, nullable=False, server_default="pending"),
        sa.Column("tries", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "next_try_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("last_tried_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )
    op.create_index(f"ix_{TABLE}_due", TABLE, ["state", "next_try_at"], schema=SCHEMA)
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{TABLE} TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_table(TABLE, schema=SCHEMA)
