"""The table of suggestions (#248). Migration `question_suggestions` creates it; keep the two in
step. A suggestion holds numbers and ids, never a learner."""

from sqlalchemy import Column, DateTime, Table, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import metadata

learning_suggestions = Table(
    "learning_suggestions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("kind", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="open"),
    Column("target", JSONB, nullable=False),
    # kind and target as one key: one suggestion per kind and target, ever. A dismissed one is
    # not raised again; an edited question is a new version, hence a new key.
    Column("target_key", Text, nullable=False),
    Column("evidence", JSONB, nullable=False),
    Column("raised_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("decided_by", Text),
    Column("decided_at", DateTime(timezone=True)),
    Column("dismiss_reason", Text),
    Column("note", Text),
    UniqueConstraint("kind", "target_key", name="uq_learning_suggestions_target"),
)
