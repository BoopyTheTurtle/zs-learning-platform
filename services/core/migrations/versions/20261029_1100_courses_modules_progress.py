"""Courses, modules, publication proposals, and per-learner module progress (ADR-0015, #99).

The tables carry the prefix `learning_` because the file-based loader still owns `courses` and
`modules` (migration 0003). Those tables, and the loader that fills them, retire later; see
the pull request for what blocks it.

- `learning_courses`: a course starts `draft`; only an approved `course_publication` proposal
  sets `published` (CNT-02). `medical_review` is read-only (ADR-0011).
- `learning_course_groups`: the groups whose learners may see the course once published (SEC-19).
- `learning_modules`: ordered per course; links to a `knowledge` document and version by id,
  never by foreign key (core does not read knowledge's tables). `test_id` reserves the id of the
  module's test, which the test tables (#104) adopt.
- `learning_slide_views` and `learning_module_progress`: per learner and module. The progress
  row holds a placeholder for the module-test result until #104 writes attempts (LRN-09).
- `proposals`: something that waits for a content owner (ADR-0003). This ticket adds the kind
  `course_publication`; the question kind arrives with #102.

No column holds a name (ADR-0012).

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-29 11:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

SCHEMA = "core"


def _now() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade() -> None:
    op.create_table(
        "learning_courses",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("title", JSONB, nullable=False),
        sa.Column("description", JSONB),
        sa.Column("safety_critical", sa.Boolean, nullable=False),
        sa.Column("medical_review", sa.Text, nullable=False, server_default="not_performed"),
        sa.Column("status", sa.Text, nullable=False, server_default="draft"),
        sa.Column("created_by", sa.Text, nullable=False),
        _now(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("published_by", sa.Text),
        sa.CheckConstraint("status IN ('draft', 'published')", name="ck_learning_courses_status"),
        sa.CheckConstraint(
            "medical_review IN ('not_performed', 'approved')",
            name="ck_learning_courses_medical_review",
        ),
        # A published course always says who approved it and when (CNT-02).
        sa.CheckConstraint(
            "status <> 'published' OR (published_at IS NOT NULL AND published_by IS NOT NULL)",
            name="ck_learning_courses_publication",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "learning_course_groups",
        sa.Column(
            "course_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "group_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "learning_modules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "course_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("title", JSONB, nullable=False),
        sa.Column("document_id", UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", UUID(as_uuid=True), nullable=False),
        sa.Column("page_count", sa.Integer),
        sa.Column("test_id", UUID(as_uuid=True), nullable=False, unique=True),
        _now(),
        sa.CheckConstraint("position >= 1", name="ck_learning_modules_position"),
        # Deferred, so a reorder can rewrite every position in one transaction.
        sa.UniqueConstraint(
            "course_id",
            "position",
            name="uq_learning_modules_position",
            deferrable=True,
            initially="DEFERRED",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "learning_slide_views",
        sa.Column(
            "learner_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "module_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("page", sa.Integer, primary_key=True),
        sa.Column(
            "viewed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("page >= 1", name="ck_learning_slide_views_page"),
        schema=SCHEMA,
    )

    op.create_table(
        "learning_module_progress",
        sa.Column(
            "learner_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "module_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        # Placeholder for the module-test result until the test tables land (#104).
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("best_score_percent", sa.Integer),
        sa.Column("last_score_percent", sa.Integer),
        sa.Column("passed", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("awaiting_review", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_learning_module_progress_attempts"),
        schema=SCHEMA,
    )

    op.create_table(
        "proposals",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="draft"),
        sa.Column("origin", sa.Text, nullable=False, server_default="human"),
        sa.Column("proposed_by", sa.Text, nullable=False),
        sa.Column("target_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "course_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("module_id", UUID(as_uuid=True)),
        _now(),
        sa.Column("decided_by", sa.Text),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_note", sa.Text),
        sa.CheckConstraint("kind IN ('question', 'course_publication')", name="ck_proposals_kind"),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')", name="ck_proposals_status"
        ),
        sa.CheckConstraint("origin IN ('human', 'ai')", name="ck_proposals_origin"),
        # A decided proposal always says who decided and when (CNT-02).
        sa.CheckConstraint(
            "status = 'draft' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL)",
            name="ck_proposals_decision",
        ),
        schema=SCHEMA,
    )
    # One open publication request per course, whatever the callers do at the same time.
    op.create_index(
        "uq_proposals_open_publication",
        "proposals",
        ["course_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("kind = 'course_publication' AND status = 'draft'"),
    )


def downgrade() -> None:
    for name in (
        "proposals",
        "learning_module_progress",
        "learning_slide_views",
        "learning_modules",
        "learning_course_groups",
        "learning_courses",
    ):
        op.drop_table(name, schema=SCHEMA)
