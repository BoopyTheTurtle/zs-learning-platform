"""Documents, document versions, and chunks.

The read-only role gets SELECT on these tables through the default privileges the database
init script sets for tables that knowledge_rw creates.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-27 14:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA = "knowledge"
CLASSIFICATIONS = "'public', 'internal', 'restricted'"
STATUSES = (
    "'uploaded', 'scanned', 'extracted', 'in_review', "
    "'approved', 'superseded', 'revoked', 'deleted'"
)


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("classification", sa.Text, nullable=False),
        sa.Column("language", sa.Text, nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            f"classification IN ({CLASSIFICATIONS})", name="ck_documents_classification"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "document_versions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "document_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.documents.id"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("filename", sa.Text, nullable=False),
        sa.Column("format", sa.Text, nullable=False),
        sa.Column("size_bytes", sa.BigInteger, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False),
        sa.Column("language", sa.Text, nullable=False),
        sa.Column("page_count", sa.Integer),
        sa.Column("chunk_count", sa.Integer, nullable=False),
        sa.Column("scanner", sa.Text, nullable=False),
        sa.Column("blob_key", sa.Text, nullable=False),
        sa.Column("stage_times", JSONB, nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("document_id", "version_number", name="uq_versions_document_number"),
        sa.UniqueConstraint("document_id", "sha256", name="uq_versions_document_sha256"),
        sa.CheckConstraint("version_number >= 1", name="ck_versions_number"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_versions_status"),
        sa.CheckConstraint("format IN ('pdf', 'docx', 'txt', 'html')", name="ck_versions_format"),
        schema=SCHEMA,
    )
    op.create_table(
        "chunks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "version_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.document_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.documents.id"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("page_start", sa.Integer),
        sa.Column("page_end", sa.Integer),
        sa.Column("section_index", sa.Integer, nullable=False),
        sa.Column("heading_path", ARRAY(sa.Text), nullable=False),
        sa.Column("language", sa.Text, nullable=False),
        sa.Column("classification", sa.Text, nullable=False),
        sa.Column("source_sha256", sa.Text, nullable=False),
        sa.Column("token_estimate", sa.Integer, nullable=False),
        sa.UniqueConstraint("version_id", "ordinal", name="uq_chunks_version_ordinal"),
        sa.CheckConstraint(
            f"classification IN ({CLASSIFICATIONS})", name="ck_chunks_classification"
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_chunks_document", "chunks", ["document_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_table("chunks", schema=SCHEMA)
    op.drop_table("document_versions", schema=SCHEMA)
    op.drop_table("documents", schema=SCHEMA)
