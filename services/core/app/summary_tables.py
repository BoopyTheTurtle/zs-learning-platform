"""The table of module summaries (#243). Migration `module_summaries` creates it; keep the two in
step."""

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, Table, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import SCHEMA, metadata

module_summaries = Table(
    "module_summaries",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("version", Integer, nullable=False, server_default="1"),
    Column("status", Text, nullable=False, server_default="draft"),
    Column("origin", Text, nullable=False),
    Column("sentences", JSONB, nullable=False),
    Column("terms", JSONB, nullable=False),
    Column("generation", JSONB),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("approved_by", Text),
    Column("approved_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('draft', 'approved')", name="ck_module_summaries_status"),
    CheckConstraint("origin IN ('ai', 'human')", name="ck_module_summaries_origin"),
)
