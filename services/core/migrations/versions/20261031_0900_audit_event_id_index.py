"""Index the idempotency key of events that other services report.

A service retries until core acknowledges, so `POST /v1/audit/events` looks up `event_id` in
the detail before it appends. The partial index keeps that lookup cheap as the log grows. The
log itself does not change.

Revision ID: audit_event_id
Revises: ai_grades
Create Date: 2026-10-31 09:00
"""

from alembic import op

revision = "audit_event_id"
down_revision = "ai_grades"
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
