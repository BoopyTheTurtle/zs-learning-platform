"""Table definitions for documents, versions, and chunks. Migration 0002 creates them; queries
import from here.

A document is the stable identity; a version is one uploaded file. Chunks belong to a version
and carry the metadata retrieval filters on. A chunk gets an embedding only when its version is
published, and only a published version may ever be searched (spec 5.1, ADR-0016). The AI read
path sees the view `published_chunks`, never these tables (ticket 33).
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID

from app.db import SCHEMA, metadata

CLASSIFICATIONS = ("public", "internal", "restricted")
STATUSES = (
    "uploaded",
    "scanned",
    "processed",
    "published",
    "superseded",
    "withdrawn",
    "deleted",
)
REJECT_REASONS = (
    "content_wrong",
    "extraction_poor",
    "outdated",
    "duplicate",
    "out_of_scope",
    "other",
)
FORMATS = ("pdf", "docx", "pptx", "txt", "html")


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
    # True until the uploader or a curator says otherwise (ADR-0011). It belongs to the document:
    # every version, every search, and every course that uses the document reads this one value.
    Column("safety_critical", Boolean, nullable=False, server_default=true()),
    # The group IDs the document is for (#252, DOC-06). Empty means everyone with the clearance.
    # Every read applies it through `app/access.py`; the AI role sees it in `document_reach`.
    Column("audience", ARRAY(Text), nullable=False, server_default="{}"),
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
    Column("published_at", DateTime(timezone=True)),
    Column("published_by", Text),
    Column("withdrawn_at", DateTime(timezone=True)),
    Column("withdrawn_by", Text),
    Column("rejected_at", DateTime(timezone=True)),
    Column("rejected_by", Text),
    Column("reject_reason", Text),  # a code from REJECT_REASONS, never free text
    # What ingestion counted (DOC-10). Null on a version stored before the count existed.
    Column("sections", BigInteger),
    Column("chars_extracted", BigInteger),  # characters other than whitespace
    Column("chars_indexed", BigInteger),
    Column("empty_pages", ARRAY(Integer)),  # pages with no text
    UniqueConstraint("document_id", "version_number", name="uq_versions_document_number"),
    UniqueConstraint("document_id", "sha256", name="uq_versions_document_sha256"),
    CheckConstraint("version_number >= 1", name="ck_versions_number"),
    CheckConstraint(_in("status", STATUSES), name="ck_versions_status"),
    CheckConstraint(
        f"reject_reason IS NULL OR {_in('reject_reason', REJECT_REASONS)}",
        name="ck_versions_reject_reason",
    ),
    CheckConstraint(_in("format", FORMATS), name="ck_versions_format"),
)

# The background processing of a version (#254): its state, its four stages with a status and an
# error each, and the claim the worker holds. No row for a version stored before #254.
version_ingestion = Table(
    "version_ingestion",
    metadata,
    Column(
        "version_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.document_versions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("state", Text, nullable=False),  # queued, running, done, failed, stopped
    Column("stages", JSONB, nullable=False),
    Column("retryable", Boolean, nullable=False, server_default=false()),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("locked_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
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
    # Keyword index. The 'simple' configuration keeps Latvian word forms; search reads tsv_stem.
    Column("tsv", TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True)),
    # What search and the embedding read: title, heading path, then the text; and the keyword
    # vectors of those parts, as written and diacritic-folded. Written at publication
    # (app/indexing.py); `text` stays as extracted, for quotes.
    Column("index_text", Text),
    Column("tsv_index", TSVECTOR),
    Column("tsv_folded", TSVECTOR),
    Column("tsv_stem", TSVECTOR),  # stems of the folded words (app/stemmer.py); search matches it
    # The numbered unit the chunk belongs to; windows of one unit share it (#268). Null on a
    # chunk stored before unit chunking.
    Column("unit_id", Text),
    UniqueConstraint("version_id", "ordinal", name="uq_chunks_version_ordinal"),
    CheckConstraint(_in("classification", CLASSIFICATIONS), name="ck_chunks_classification"),
    Index("ix_chunks_document", "document_id"),
    Index("ix_chunks_tsv_index", "tsv_index", postgresql_using="gin"),
    Index("ix_chunks_tsv_folded", "tsv_folded", postgresql_using="gin"),
    Index("ix_chunks_tsv_stem", "tsv_stem", postgresql_using="gin"),
)

# The embedding configurations (#253): the model the gateway reported and the size of its
# vectors. Configuration `n` keeps one embedding per chunk in the table `embeddings_<n>`, created
# at run time with a `vector(<dimensions>)` column and an HNSW index; the view
# `active_embeddings` reads the active one (app/embedding_store.py).
embedding_configs = Table(
    "embedding_configs",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("model_id", Text, nullable=False),
    Column("dimensions", Integer, nullable=False),
    Column("status", Text, nullable=False),  # building, active, retired
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("activated_at", DateTime(timezone=True)),
    UniqueConstraint("model_id", "dimensions", name="uq_embedding_configs_model"),
)

# One row per answer or refusal, with no user ID (#247, ANA-03, SEC-23). `answer_id` is the random
# ID that only the asker's response carries. The question text is null unless the deployment is
# closed or the asker is a demo account. Only `knowledge_rw` reaches the table.
answer_outcomes = Table(
    "answer_outcomes",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("answer_id", UUID(as_uuid=True), nullable=False, unique=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("status", Text, nullable=False),
    Column("reason", Text),
    Column("mode", Text, nullable=False),
    Column("topic", Text, nullable=False),
    Column("stems", ARRAY(Text), nullable=False),
    Column("question", Text),
    Column("language", Text, nullable=False),
    Column("asker_role", Text, nullable=False),
    Column("scope_document_id", UUID(as_uuid=True)),
    Column("scope_page", Integer),
    Column("retrieved_classification", Text),
    Column("rating", Text),
    Column("rated_at", DateTime(timezone=True)),
    Column("eval_case", Boolean, nullable=False, server_default=false()),
)

# One row per search: the result count and the normalized terms. No user ID, no raw query.
search_events = Table(
    "search_events",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("result_count", Integer, nullable=False),
    Column("terms", ARRAY(Text), nullable=False),
)
