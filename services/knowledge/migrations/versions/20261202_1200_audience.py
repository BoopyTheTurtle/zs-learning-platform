"""A document's audience: the groups that need it (#252, DOC-06, SEC-03).

`documents.audience` holds group IDs as core issues them; empty, the default, means everyone with
the clearance. Every document stored before it gets the empty audience, so nothing changes for it.

The read-only AI role reaches the audience through the view `document_reach` (document ID,
audience, creator), not through the table, so it still holds no grant on a base table. The access
predicate (`app/access.py`) reads that view in every statement that returns document content.
The chunk view `published_chunks` stays as it is.

Revision ID: audience
Revises: answer_outcomes
Create Date: 2026-12-02 12:00
"""

from alembic import op

revision = "audience"
down_revision = "answer_outcomes"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"


def upgrade() -> None:
    op.execute(f"ALTER TABLE {SCHEMA}.documents ADD COLUMN audience text[] NOT NULL DEFAULT '{{}}'")
    op.execute(
        f"ALTER TABLE {SCHEMA}.documents ADD CONSTRAINT ck_documents_audience"
        " CHECK (cardinality(audience) <= 50 AND array_position(audience, NULL) IS NULL)"
    )
    op.execute(
        f"CREATE VIEW {SCHEMA}.document_reach AS"
        f" SELECT id AS document_id, audience, created_by FROM {SCHEMA}.documents"
    )
    op.execute(f"GRANT SELECT ON {SCHEMA}.document_reach TO knowledge_ai_ro")


def downgrade() -> None:
    op.execute(f"DROP VIEW {SCHEMA}.document_reach")
    op.execute(f"ALTER TABLE {SCHEMA}.documents DROP CONSTRAINT ck_documents_audience")
    op.execute(f"ALTER TABLE {SCHEMA}.documents DROP COLUMN audience")
