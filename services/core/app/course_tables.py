"""Tables for database courses, modules, publication proposals, and module progress (ADR-0015).

Migration `0006` creates these tables, and `course_owner` adds the owner; keep them in step.
The prefix `learning_` dates from the file-based `courses` and `modules` tables, which the
migration `drop_lesson_model` dropped.
A module names its `knowledge` document and version by id only: core never joins to knowledge.
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Table,
    Text,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import SCHEMA, metadata

learning_courses = Table(
    "learning_courses",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("title", JSONB, nullable=False),
    Column("description", JSONB),
    Column("safety_critical", Boolean, nullable=False),
    Column("medical_review", Text, nullable=False, server_default="not_performed"),
    Column("status", Text, nullable=False, server_default="draft"),  # 'draft' or 'published'
    Column("created_by", Text, nullable=False),
    # The instructor who alone, besides content owners, changes the course (#305): the creator
    # until a transfer. Migration `course_owner` set it to `created_by` for older courses.
    Column("owner_id", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("published_at", DateTime(timezone=True)),
    Column("published_by", Text),
)

learning_course_groups = Table(
    "learning_course_groups",
    metadata,
    Column(
        "course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "group_id", Text, ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"), primary_key=True
    ),
)

learning_modules = Table(
    "learning_modules",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("position", Integer, nullable=False),  # 1, 2, ... per course
    Column("title", JSONB, nullable=False),
    Column("outcomes", Text),  # what a learner can do after the module; null when unset
    Column("document_id", UUID(as_uuid=True), nullable=False),  # a document in knowledge
    Column("version_id", UUID(as_uuid=True), nullable=False),
    Column("page_count", Integer),
    # The pages the module covers (#241); both null means the whole document.
    Column("first_page", Integer),
    Column("last_page", Integer),
    Column("test_id", UUID(as_uuid=True), nullable=False, unique=True),  # reserved for #104
    # The module test's own settings (#109). Null keeps the default: the setting's pass mark
    # and no attempt limit.
    Column("test_pass_mark_percent", Integer),
    Column("test_max_attempts", Integer),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

learning_slide_views = Table(
    "learning_slide_views",
    metadata,
    Column(
        "learner_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("page", Integer, primary_key=True),
    Column("viewed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

learning_module_progress = Table(
    "learning_module_progress",
    metadata,
    Column(
        "learner_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    # The module-test result. A placeholder until #104 writes attempts and calls
    # `course_progress.refresh_completion`.
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("best_score_percent", Integer),
    Column("last_score_percent", Integer),
    Column("passed", Boolean, nullable=False, server_default=false()),
    Column("awaiting_review", Boolean, nullable=False, server_default=false()),
    Column("completed_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

proposals = Table(
    "proposals",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("kind", Text, nullable=False),  # 'course_publication' now; 'question' with #102
    Column("status", Text, nullable=False, server_default="draft"),
    Column("origin", Text, nullable=False, server_default="human"),
    Column("proposed_by", Text, nullable=False),
    Column("target_id", UUID(as_uuid=True), nullable=False),  # the course (or, later, question)
    Column(
        "course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("module_id", UUID(as_uuid=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("decided_by", Text),
    Column("decided_at", DateTime(timezone=True)),
    Column("decision_note", Text),
    # The medical reviewer's approval of a question proposal (#244, ADR-0011); null until given.
    # While the proposal is a draft, `decided_by` holds the content owner who approved first.
    Column("medical_approved_by", Text),
    Column("medical_approved_at", DateTime(timezone=True)),
    Column("medical_question_version", Integer),
)
