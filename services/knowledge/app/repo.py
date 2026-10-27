"""Queries for documents, versions, and chunks. Every function takes an open connection, so the
caller decides the transaction. Ingestion writes through the knowledge_rw engine only."""

import uuid

from sqlalchemy import Connection, Row, func, insert, select

from app.identity import CLEARANCES
from app.ingestion.pipeline import Ingested
from app.tables import chunks, documents, versions


def visible_classifications(clearance: str) -> list[str]:
    """Classifications a caller with this clearance may see: the levels at or below it."""
    return list(CLEARANCES[: CLEARANCES.index(clearance) + 1])


def get_document(
    conn: Connection, document_id: uuid.UUID, clearance: str, *, lock: bool = False
) -> Row | None:
    """The document, or None when it does not exist or sits above the caller's clearance.
    The two cases look the same on purpose: a document's existence is itself information."""
    query = select(documents).where(
        documents.c.id == document_id,
        documents.c.classification.in_(visible_classifications(clearance)),
    )
    return conn.execute(query.with_for_update() if lock else query).first()


def insert_document(
    conn: Connection, *, title: str, classification: str, language: str, created_by: str
) -> uuid.UUID:
    document_id = uuid.uuid4()
    conn.execute(
        insert(documents).values(
            id=document_id,
            title=title,
            classification=classification,
            language=language,
            created_by=created_by,
        )
    )
    return document_id


def has_version_with_hash(conn: Connection, document_id: uuid.UUID, sha256: str) -> bool:
    found = conn.execute(
        select(versions.c.id).where(
            versions.c.document_id == document_id, versions.c.sha256 == sha256
        )
    ).first()
    return found is not None


def insert_version(
    conn: Connection,
    *,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    blob_key: str,
    classification: str,
    ingested: Ingested,
    created_by: str,
) -> None:
    """Add version n+1 in status in_review, with its chunks. The caller holds the document's row
    lock, so two uploads cannot take the same number."""
    number = conn.execute(
        select(func.coalesce(func.max(versions.c.version_number), 0) + 1).where(
            versions.c.document_id == document_id
        )
    ).scalar_one()
    conn.execute(
        insert(versions).values(
            id=version_id,
            document_id=document_id,
            version_number=number,
            status="in_review",
            filename=ingested.filename,
            format=ingested.format.value,
            size_bytes=ingested.size_bytes,
            sha256=ingested.sha256,
            language=ingested.language,
            page_count=ingested.page_count,
            chunk_count=len(ingested.chunks),
            scanner=ingested.scan.scanner,
            blob_key=blob_key,
            stage_times=ingested.stage_times,
            created_by=created_by,
        )
    )
    conn.execute(
        insert(chunks),
        [
            {
                "id": uuid.uuid4(),
                "version_id": version_id,
                "document_id": document_id,
                "ordinal": draft.ordinal,
                "text": draft.text,
                "page_start": draft.page_start,
                "page_end": draft.page_end,
                "section_index": draft.section_index,
                "heading_path": list(draft.heading_path),
                "language": ingested.language,
                "classification": classification,
                "source_sha256": ingested.sha256,
                "token_estimate": draft.token_estimate,
            }
            for draft in ingested.chunks
        ],
    )


_VERSION_COLUMNS = [
    versions.c.id,
    versions.c.document_id,
    versions.c.version_number,
    versions.c.status,
    versions.c.filename,
    versions.c.format,
    versions.c.size_bytes,
    versions.c.sha256,
    versions.c.language,
    versions.c.page_count,
    versions.c.chunk_count,
    versions.c.scanner,
    versions.c.created_at,
    versions.c.created_by,
]


def list_versions(conn: Connection, document_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Row]]:
    """Versions grouped by document, newest first. The blob key stays inside the service."""
    grouped: dict[uuid.UUID, list[Row]] = {document_id: [] for document_id in document_ids}
    rows = conn.execute(
        select(*_VERSION_COLUMNS)
        .where(versions.c.document_id.in_(document_ids))
        .order_by(versions.c.version_number.desc())
    )
    for row in rows:
        grouped[row.document_id].append(row)
    return grouped


def list_documents(conn: Connection, clearance: str) -> list[tuple[Row, list[Row]]]:
    docs = conn.execute(
        select(documents)
        .where(documents.c.classification.in_(visible_classifications(clearance)))
        .order_by(documents.c.created_at.desc(), documents.c.id)
    ).all()
    grouped = list_versions(conn, [doc.id for doc in docs])
    return [(doc, grouped[doc.id]) for doc in docs]
