"""Index the idempotency key of events that other services report.

A service retries until core acknowledges, so `POST /v1/audit/events` looks up `event_id` in
the detail before it appends. The partial index keeps that lookup cheap as the log grows. The
log itself does not change.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-28 21:00
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

SCHEMA = "core"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE INDEX ix_audit_log_event_id ON {SCHEMA}.audit_log ((detail ->> 'event_id'))
        WHERE detail ->> 'event_id' IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute(f"DROP INDEX {SCHEMA}.ix_audit_log_event_id")
