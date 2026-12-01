"""Tables for practice levels (#226). Migration `practice_levels` creates them; keep in step.

`learning_practice_levels` holds one row per learner and course once something set a level:
- `own_level`: the level the learner and the rule move; `own_source` says which moved it last
  (`default`, `rule`, or `learner`).
- `base_level`, `base_set_at`: where the rule starts reading answers from. The learner's own
  choice and the clearing of an instructor's value both set a new base.
- `instructor_level`, `instructor_set_by`: an instructor's value; it wins while it stands.

`learning_group_level_floors` holds a group's floor in a course; no row means no floor.
"""

from sqlalchemy import Column, DateTime, ForeignKey, SmallInteger, Table, Text
from sqlalchemy.dialects.postgresql import UUID

from app.db import SCHEMA, metadata

learning_practice_levels = Table(
    "learning_practice_levels",
    metadata,
    Column(
        "learner_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("own_level", SmallInteger, nullable=False, server_default="1"),
    Column("own_source", Text, nullable=False, server_default="default"),
    Column("base_level", SmallInteger, nullable=False, server_default="1"),
    Column("base_set_at", DateTime(timezone=True)),
    Column("instructor_level", SmallInteger),
    Column("instructor_set_by", Text),
    Column("updated_at", DateTime(timezone=True)),
)

learning_group_level_floors = Table(
    "learning_group_level_floors",
    metadata,
    Column(
        "group_id", Text, ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("level", SmallInteger, nullable=False),
    Column("set_by", Text, nullable=False),
    Column("set_at", DateTime(timezone=True), nullable=False),
)
