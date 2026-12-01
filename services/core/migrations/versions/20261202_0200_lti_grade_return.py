"""Grade return to an LTI platform: the line items seen at launch and the outbox of scores (#260).

`lti_line_items` keeps, per resource link and test, the grade-service endpoint a launch named.
`lti_grade_posts` is the outbox: one row per score core has to post, with its tries. Neither
holds a name or an answer: a post carries a pseudonymous learner ID, a percent, and times
(ADR-0012). `core_app` gets row rights on both, because no default privilege grants them
(SEC-25).

Revision ID: lti_grade_return
Revises: merge_examples_and_levels
Create Date: 2026-12-02 01:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "lti_grade_return"
down_revision = "merge_examples_and_levels"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"
TABLES = ("lti_line_items", "lti_grade_posts")


def _timestamp(name: str, nullable: bool = False, default: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default else None,
    )


def _group() -> sa.Column:
    return sa.Column("group_id", sa.Text, sa.ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"))


def upgrade() -> None:
    op.create_table(
        "lti_line_items",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("registration_id", sa.Text, nullable=False),
        _group(),
        sa.Column("resource_link_id", sa.Text, nullable=False),
        sa.Column("test_id", UUID(as_uuid=True), nullable=False),
        sa.Column("lineitems_url", sa.Text),
        sa.Column("lineitem_url", sa.Text),
        sa.Column("scopes", JSONB, nullable=False),
        _timestamp("created_at", default=True),
        _timestamp("updated_at", default=True),
        sa.UniqueConstraint(
            "registration_id", "resource_link_id", "test_id", name="uq_lti_line_items_link_test"
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_lti_line_items_test", "lti_line_items", ["test_id"], schema=SCHEMA)
    op.create_table(
        "lti_grade_posts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "line_item_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.lti_line_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "attempt_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.learning_test_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("test_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "learner_id",
            sa.Text,
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        _group(),
        sa.Column("score_percent", sa.Integer),
        sa.Column("grading_progress", sa.Text, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False, server_default="0"),
        sa.Column("state", sa.Text, nullable=False, server_default="pending"),
        sa.Column("tries", sa.Integer, nullable=False, server_default="0"),
        _timestamp("next_try_at", default=True),
        _timestamp("last_tried_at", nullable=True),
        sa.Column("last_error", sa.Text),
        _timestamp("created_at", default=True),
        _timestamp("sent_at", nullable=True),
        sa.CheckConstraint(
            "state IN ('pending', 'sent', 'failed')", name="ck_lti_grade_posts_state"
        ),
        sa.CheckConstraint(
            "grading_progress IN ('Pending', 'FullyGraded')", name="ck_lti_grade_posts_progress"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_lti_grade_posts_due", "lti_grade_posts", ["state", "next_try_at"], schema=SCHEMA
    )
    op.create_index(
        "ix_lti_grade_posts_group", "lti_grade_posts", ["group_id", "created_at"], schema=SCHEMA
    )
    op.create_index("ix_lti_grade_posts_attempt", "lti_grade_posts", ["attempt_id"], schema=SCHEMA)
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{table} TO {APP_ROLE}")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema=SCHEMA)
