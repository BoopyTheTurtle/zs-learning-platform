"""Practice levels: a learner's level per course and a group's floor (LRN-01, LRN-05, #226).

- `learning_practice_levels`: one row per learner and course once something set a level: the
  own level with what moved it last, the base the rule reads answers from, and an instructor's
  value while one stands.
- `learning_group_level_floors`: a group's floor in a course; no row means no floor.

Both tables are new, so this revision grants `core_app` its row rights on them (SEC-25).

Revision ID: practice_levels
Revises: practice_attempts
Create Date: 2026-12-02 01:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "practice_levels"
down_revision = "practice_attempts"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"
TABLES = ("learning_practice_levels", "learning_group_level_floors")


def _course() -> sa.Column:
    return sa.Column(
        "course_id",
        UUID(as_uuid=True),
        sa.ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        primary_key=True,
    )


def upgrade() -> None:
    op.create_table(
        "learning_practice_levels",
        sa.Column(
            "learner_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        _course(),
        sa.Column("own_level", sa.SmallInteger, nullable=False, server_default="1"),
        sa.Column("own_source", sa.Text, nullable=False, server_default="default"),
        sa.Column("base_level", sa.SmallInteger, nullable=False, server_default="1"),
        sa.Column("base_set_at", sa.DateTime(timezone=True)),
        sa.Column("instructor_level", sa.SmallInteger),
        sa.Column("instructor_set_by", sa.Text),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "own_level BETWEEN 1 AND 3 AND base_level BETWEEN 1 AND 3"
            " AND (instructor_level IS NULL OR instructor_level BETWEEN 1 AND 3)"
            " AND (instructor_level IS NULL) = (instructor_set_by IS NULL)"
            " AND own_source IN ('default', 'rule', 'learner')",
            name="ck_learning_practice_levels",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "learning_group_level_floors",
        sa.Column(
            "group_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        _course(),
        sa.Column("level", sa.SmallInteger, nullable=False),
        sa.Column("set_by", sa.Text, nullable=False),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("level BETWEEN 1 AND 3", name="ck_learning_group_level_floors"),
        schema=SCHEMA,
    )
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{table} TO {APP_ROLE}")


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table, schema=SCHEMA)
