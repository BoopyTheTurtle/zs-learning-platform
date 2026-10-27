"""Tables for course content loaded from `content/` (ADR-0010, CNT-03, CNT-05).

Every table keeps one row per item version: primary key (id, version). A changed file adds a
row with the next version and clears `current` on the old one, so a stored answer can keep
pointing at the version it answered. Learners read only rows that are `current` and
`approved`. The migration `0003` creates these tables; keep the two in step.
"""

from sqlalchemy import Boolean, Column, DateTime, Integer, Table, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata


def _common() -> list[Column]:
    return [
        Column("id", Text, nullable=False),
        Column("version", Integer, nullable=False),
        Column("current", Boolean, nullable=False),
        Column("status", Text, nullable=False),
        Column("source", JSONB),
        Column("approved_by", Text),
        Column("approved_at", DateTime(timezone=True)),
        Column("content_hash", Text, nullable=False),
        Column("loaded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ]


def _table(name: str, *columns: Column) -> Table:
    return Table(name, metadata, *_common(), *columns)


glossary_terms = _table(
    "glossary_terms", Column("en", Text, nullable=False), Column("lv", Text, nullable=False)
)
courses = _table(
    "courses",
    Column("title", JSONB, nullable=False),
    Column("safety_critical", Boolean, nullable=False),
)
modules = _table(
    "modules",
    Column("course_id", Text, nullable=False),
    Column("title", JSONB, nullable=False),
)
topics = _table(
    "topics",
    Column("module_id", Text, nullable=False),
    Column("title", JSONB, nullable=False),
)
lessons = _table(
    "lessons",
    Column("module_id", Text, nullable=False),
    Column("topic_id", Text, nullable=False),
    Column("tier", Text, nullable=False),
    Column("title", JSONB, nullable=False),
    Column("blocks", JSONB, nullable=False),
    Column("terms", JSONB, nullable=False),
)
questions = _table(
    "questions",
    Column("lesson_id", Text, nullable=False),
    Column("objective", Text, nullable=False),
    Column("type", Text, nullable=False),
    Column("critical", Boolean, nullable=False),
    Column("tier", Text, nullable=False),
    Column("image", Text),
    Column("text", JSONB, nullable=False),
    Column("options", JSONB, nullable=False),
    Column("answer", JSONB, nullable=False),
    Column("explanation", JSONB, nullable=False),
    Column("topics", JSONB, nullable=False),
    Column("terms", JSONB, nullable=False),
    # Lesson blocks the question tests; migration 0004 adds the column (rule R2, missed part).
    Column("blocks", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
)

# Parents before children, so a load can insert in this order.
ALL_TABLES = (glossary_terms, courses, modules, topics, lessons, questions)
