"""Course content tables: course, module, topic, lesson, question, glossary term.

Each table keeps one row per item version (primary key id + version). `current` marks the
version the files describe now; at most one row per id has it. Approval fields are filled by
the content loader from the files (ADR-0010).

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-27 10:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SCHEMA = "core"


def _create(name: str, *columns: sa.Column) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("current", sa.Boolean, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("source", JSONB),
        sa.Column("approved_by", sa.Text),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.Column(
            "loaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        *columns,
        sa.PrimaryKeyConstraint("id", "version", name=f"pk_{name}"),
        sa.CheckConstraint("version >= 1", name=f"ck_{name}_version"),
        sa.CheckConstraint("status IN ('draft', 'approved')", name=f"ck_{name}_status"),
        # An approved row always says who approved it and when (CNT-02).
        sa.CheckConstraint(
            "status <> 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name=f"ck_{name}_approval",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        f"uq_{name}_current",
        name,
        ["id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("current"),
    )


def upgrade() -> None:
    _create(
        "glossary_terms",
        sa.Column("en", sa.Text, nullable=False),
        sa.Column("lv", sa.Text, nullable=False),
    )
    _create(
        "courses",
        sa.Column("title", JSONB, nullable=False),
        sa.Column("safety_critical", sa.Boolean, nullable=False),
    )
    _create(
        "modules",
        sa.Column("course_id", sa.Text, nullable=False),
        sa.Column("title", JSONB, nullable=False),
    )
    _create(
        "topics",
        sa.Column("module_id", sa.Text, nullable=False),
        sa.Column("title", JSONB, nullable=False),
    )
    _create(
        "lessons",
        sa.Column("module_id", sa.Text, nullable=False),
        sa.Column("topic_id", sa.Text, nullable=False),
        sa.Column("tier", sa.Text, nullable=False),
        sa.Column("title", JSONB, nullable=False),
        sa.Column("blocks", JSONB, nullable=False),
        sa.Column("terms", JSONB, nullable=False),
    )
    _create(
        "questions",
        sa.Column("lesson_id", sa.Text, nullable=False),
        sa.Column("objective", sa.Text, nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("critical", sa.Boolean, nullable=False),
        sa.Column("tier", sa.Text, nullable=False),
        sa.Column("image", sa.Text),
        sa.Column("text", JSONB, nullable=False),
        sa.Column("options", JSONB, nullable=False),
        sa.Column("answer", JSONB, nullable=False),
        sa.Column("explanation", JSONB, nullable=False),
        sa.Column("topics", JSONB, nullable=False),
        sa.Column("terms", JSONB, nullable=False),
    )


def downgrade() -> None:
    for name in ("questions", "lessons", "topics", "modules", "courses", "glossary_terms"):
        op.drop_table(name, schema=SCHEMA)
