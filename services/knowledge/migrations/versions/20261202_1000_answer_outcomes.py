"""Answer outcomes, ratings, and search events (#247, ANA-03, SEC-23).

`answer_outcomes` keeps one row per answer or refusal: the question's stems and topic, the status,
the refusal reason, the mode, the scope, the asker's highest role, the highest classification of
what was retrieved, and the rating. It holds no user ID. `answer_id` is a random ID that only the
asker's response carries; holding it is what lets a caller rate. The question text is stored only
in a closed deployment or for a demo account, and the rows are deleted after the retention time.

`search_events` keeps one row per search: the result count and the normalized terms, with no user
ID and no raw query.

Only `knowledge_rw` reaches either table. The read-only AI role gets no grant, so the retrieval
path cannot read them.

Revision ID: answer_outcomes
Revises: unit_chunking
Create Date: 2026-12-02 10:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, UUID

revision = "answer_outcomes"
down_revision = "unit_chunking"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"


def upgrade() -> None:
    op.create_table(
        "answer_outcomes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("answer_id", UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("reason", sa.Text),
        sa.Column("mode", sa.Text, nullable=False),
        sa.Column("topic", sa.Text, nullable=False),
        sa.Column("stems", ARRAY(sa.Text), nullable=False),
        sa.Column("question", sa.Text),
        sa.Column("language", sa.Text, nullable=False),
        sa.Column("asker_role", sa.Text, nullable=False),
        sa.Column("scope_document_id", UUID(as_uuid=True)),
        sa.Column("scope_page", sa.Integer),
        # The highest classification among the passages the question retrieved, for the review
        # of eval cases: a reader never sees an outcome that touched content above their
        # clearance (#249). Null when nothing was retrieved.
        sa.Column("retrieved_classification", sa.Text),
        sa.Column("rating", sa.Text),
        sa.Column("rated_at", sa.DateTime(timezone=True)),
        sa.Column("eval_case", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.CheckConstraint("status IN ('answered', 'refused')", name="ck_outcomes_status"),
        sa.CheckConstraint("mode IN ('quotes', 'explanation')", name="ck_outcomes_mode"),
        sa.CheckConstraint("language IN ('lv', 'en')", name="ck_outcomes_language"),
        sa.CheckConstraint(
            "asker_role IN ('learner', 'instructor', 'content_owner', 'admin')",
            name="ck_outcomes_asker_role",
        ),
        sa.CheckConstraint(
            "retrieved_classification IS NULL "
            "OR retrieved_classification IN ('public', 'internal', 'restricted')",
            name="ck_outcomes_retrieved_classification",
        ),
        sa.CheckConstraint(
            "rating IS NULL OR rating IN ('helpful', 'not_helpful')", name="ck_outcomes_rating"
        ),
        sa.CheckConstraint("(rating IS NULL) = (rated_at IS NULL)", name="ck_outcomes_rated_at"),
        schema=SCHEMA,
    )
    op.create_index("ix_outcomes_at", "answer_outcomes", ["at"], schema=SCHEMA)
    op.create_table(
        "search_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("result_count", sa.Integer, nullable=False),
        sa.Column("terms", ARRAY(sa.Text), nullable=False),
        sa.CheckConstraint("result_count >= 0", name="ck_search_events_count"),
        schema=SCHEMA,
    )
    op.create_index("ix_search_events_at", "search_events", ["at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_table("search_events", schema=SCHEMA)
    op.drop_table("answer_outcomes", schema=SCHEMA)
