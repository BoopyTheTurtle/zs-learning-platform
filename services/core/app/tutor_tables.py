"""Tables for tutor conversations (#229). Migration `tutor_conversations` creates them; keep the
two in step. A conversation belongs to one learner and only that learner reads its turns."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Table, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import SCHEMA, metadata

tutor_conversations = Table(
    "tutor_conversations",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "learner_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), nullable=False
    ),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

tutor_turns = Table(
    "tutor_turns",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "conversation_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.tutor_conversations.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("position", Integer, nullable=False),  # 1, 2, ... per conversation
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("question", Text, nullable=False),
    Column("context", JSONB),  # {answer_id} or {module_id, page}; null when asked across all
    # The module the turn counts for: the context's module, or the module of its answer.
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="SET NULL"),
    ),
    Column("answer", JSONB, nullable=False),  # knowledge's AnswerResponse, as returned
)
