"""The table of drafting jobs (#242). Migration `drafting_jobs` creates it; keep the two in
step."""

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Table, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import SCHEMA, metadata

drafting_jobs = Table(
    "drafting_jobs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("kind", Text, nullable=False, server_default="questions"),
    Column("status", Text, nullable=False, server_default="queued"),
    Column("request", JSONB),
    Column("requested_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("progress", JSONB),
    Column("result", JSONB),
    Column("error", JSONB),
    CheckConstraint("kind IN ('questions')", name="ck_drafting_jobs_kind"),
    CheckConstraint(
        "status IN ('queued', 'running', 'done', 'failed')", name="ck_drafting_jobs_status"
    ),
)
