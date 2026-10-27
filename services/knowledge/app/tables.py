"""Table definitions for documents, versions, and chunks. Migration 0002 creates them; queries
import from here.

A document is the stable identity; a version is one uploaded file. Chunks belong to a version
and carry the metadata retrieval filters on. Chunks hold no embeddings yet, and only an
approved version may ever be searched (spec 5.1).
"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

from app.db import SCHEMA, metadata

CLASSIFICATIONS = ("public", "internal", "restricted")
STATUSES = (
    "uploaded",
    "scanned",
    "extracted",
    "in_review",
    "approved",
    "superseded",
    "revoked",
    "deleted",
)
FORMATS = ("pdf", "docx", "txt", "html")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


documents = Table(
    "documents",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("title", Text, nullable=False),
    Column("classification", Text, nullable=False),
    Column("language", Text, nullable=False),
    Column("created_by", Text, nullable=False),  # pseudonymous ID of the uploader
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(_in("classification", CLASSIFICATIONS), name="ck_documents_classification"),
)

versions = Table(
    "document_versions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("document_id", UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.documents.id"), nullable=False),
    Column("version_number", Integer, nullable=False),
    Column("status", Text, nullable=False),
    Column("filename", Text, nullable=False),
    Column("format", Text, nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("sha256", Text, nullable=False),  # of the original file, hex
    Column("language", Text, nullable=False),
    Column("page_count", Integer),
    Column("chunk_count", Integer, nullable=False),
    Column("scanner", Text, nullable=False),
    Column("blob_key", Text, nullable=False),  # where the original lives in the blob store
    Column("stage_times", JSONB, nullable=False),  # when each lifecycle stage finished
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("document_id", "version_number", name="uq_versions_document_number"),
    UniqueConstraint("document_id", "sha256", name="uq_versions_document_sha256"),
    CheckConstraint("version_number >= 1", name="ck_versions_number"),
    CheckConstraint(_in("status", STATUSES), name="ck_versions_status"),
    CheckConstraint(_in("format", FORMATS), name="ck_versions_format"),
)

chunks = Table(
    "chunks",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "version_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.document_versions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("document_id", UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.documents.id"), nullable=False),
    Column("ordinal", Integer, nullable=False),  # position in the version, from 0
    Column("text", Text, nullable=False),
    Column("page_start", Integer),
    Column("page_end", Integer),
    Column("section_index", Integer, nullable=False),  # 1-based
    Column("heading_path", ARRAY(Text), nullable=False),
    Column("language", Text, nullable=False),
    # Copied from the document so retrieval filters one table. A change of the document's
    # classification must update these rows before the next query (spec 5.1).
    Column("classification", Text, nullable=False),
    Column("source_sha256", Text, nullable=False),  # of the original file
    Column("token_estimate", Integer, nullable=False),
    UniqueConstraint("version_id", "ordinal", name="uq_chunks_version_ordinal"),
    CheckConstraint(_in("classification", CLASSIFICATIONS), name="ck_chunks_classification"),
    Index("ix_chunks_document", "document_id"),
)
