"""The outbox of xAPI statements (#263). The migration `xapi_outbox` creates it.

A row holds a finished statement with a pseudonymous actor and nothing else about the learner
(ADR-0012).
"""

from sqlalchemy import Column, DateTime, Integer, Table, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import metadata

xapi_outbox = Table(
    "xapi_outbox",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),  # the statement's own id
    Column("kind", Text, nullable=False),
    Column("statement", JSONB, nullable=False),
    Column("state", Text, nullable=False, server_default="pending"),  # pending, sent, failed
    Column("tries", Integer, nullable=False, server_default="0"),
    Column("next_try_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("last_tried_at", DateTime(timezone=True)),
    Column("last_error", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("sent_at", DateTime(timezone=True)),
)
