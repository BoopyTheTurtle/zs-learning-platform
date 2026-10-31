"""Table for problem reports on a question or a slide (LRN-15, SEC-19).

Migration `0008` creates it; keep the two in step. A report holds the reporter's role and
never the reporter: the owner reads no learner identity, and the audit entry keeps the
pseudonymous actor. `question_id` is not a foreign key: questions can be withdrawn or edited and a
report outlives a withdrawn question.
"""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Table, Text, func
from sqlalchemy.dialects.postgresql import UUID

from app.db import SCHEMA, metadata

problem_reports = Table(
    "problem_reports",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("target_type", Text, nullable=False),  # 'question' or 'module_page'
    Column("question_id", UUID(as_uuid=True)),
    Column("question_version", Integer),
    Column(
        "course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("page", Integer),
    Column("status", Text, nullable=False, server_default="open"),
    Column("reporter_role", Text, nullable=False),
    Column("note", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("closed_by", Text),
    Column("closed_at", DateTime(timezone=True)),
    Column("owner_note", Text),
)
