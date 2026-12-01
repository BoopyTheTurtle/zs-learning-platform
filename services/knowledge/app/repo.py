"""Queries for documents, versions, and chunks. Every function takes an open connection, so the
caller decides the transaction. Ingestion writes through the knowledge_rw engine only."""

import uuid

from sqlalchemy import Connection, Row, func, insert, select, text, update

from app import indexing
from app.access import Reach, reach
from app.identity import Principal
from app.ingestion.pipeline import Ingested
from app.tables import chunks, documents, versions


def _where(found: Reach):
    """The access predicate as a clause of a SQLAlchemy statement."""
    return text(found.sql).bindparams(**found.params)


def _document_reach(principal: Principal):
    return _where(
        reach(principal, document="documents.id", classification="documents.classification")
    )


def get_document(
    conn: Connection, document_id: uuid.UUID, principal: Principal, *, lock: bool = False
) -> Row | None:
    """The document, or None when it does not exist or the caller may not reach it (clearance and
    audience, `app/access.py`). The cases look the same on purpose: a document's existence is
    itself information."""
    query = select(documents).where(documents.c.id == document_id, _document_reach(principal))
    return conn.execute(query.with_for_update(of=documents) if lock else query).first()


def set_audience(conn: Connection, document_id: uuid.UUID, group_ids: list[str]) -> None:
    """The audience belongs to the document: every version, search, and page reads this value."""
    conn.execute(update(documents).where(documents.c.id == document_id).values(audience=group_ids))


def insert_document(
    conn: Connection,
    *,
    title: str,
    classification: str,
    language: str,
    created_by: str,
    audience: list[str] | None = None,
) -> uuid.UUID:
    document_id = uuid.uuid4()
    conn.execute(
        insert(documents).values(
            id=document_id,
            title=title,
            classification=classification,
            language=language,
            created_by=created_by,
            audience=list(audience or []),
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


def _coverage_columns(ingested: Ingested) -> dict:
    coverage = ingested.coverage
    if coverage is None:
        return {}
    return {
        "sections": coverage.sections,
        "chars_extracted": coverage.chars_extracted,
        "chars_indexed": coverage.chars_indexed,
        "empty_pages": list(coverage.empty_pages),
    }


def chunk_rows(
    drafts,
    *,
    version_id: uuid.UUID,
    document_id: uuid.UUID,
    language: str,
    classification: str,
    sha256: str,
) -> list[dict]:
    """The rows of a version's chunks, each with a new id. The classification is the
    document's, copied so retrieval filters one table."""
    return [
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
            "language": language,
            "classification": classification,
            "source_sha256": sha256,
            "token_estimate": draft.token_estimate,
            "unit_id": draft.unit_id,
        }
        for draft in drafts
    ]


def insert_version(
    conn: Connection,
    *,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    blob_key: str,
    classification: str,
    ingested: Ingested,
    created_by: str,
    title: str,
) -> list[tuple[uuid.UUID, str]]:
    """Add version n+1 in status published, with its chunks and their index, and return
    (chunk id, index text) in ordinal order for the embeddings. `title` is the document's title,
    which the index text starts with. The caller holds the document's row lock, so two uploads
    cannot take the same number, and supersedes the previous published version first."""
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
            status="published",
            filename=ingested.filename,
            format=ingested.format.value,
            size_bytes=ingested.size_bytes,
            sha256=ingested.sha256,
            language=ingested.language,
            page_count=ingested.page_count,
            chunk_count=len(ingested.chunks),
            **_coverage_columns(ingested),
            scanner=ingested.scan.scanner,
            blob_key=blob_key,
            stage_times=ingested.stage_times,
            created_by=created_by,
            published_at=func.now(),
            published_by=created_by,
        )
    )
    rows = chunk_rows(
        ingested.chunks,
        version_id=version_id,
        document_id=document_id,
        language=ingested.language,
        classification=classification,
        sha256=ingested.sha256,
    )
    conn.execute(insert(chunks), rows)
    entries = [indexing.entry(row["id"], title, row["heading_path"], row["text"]) for row in rows]
    write_index(conn, entries)
    return [(item.chunk_id, item.index_text) for item in entries]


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
    versions.c.published_at,
    versions.c.published_by,
    versions.c.withdrawn_at,
    versions.c.withdrawn_by,
    versions.c.rejected_at,
    versions.c.rejected_by,
    versions.c.reject_reason,
    versions.c.sections,
    versions.c.chars_extracted,
    versions.c.chars_indexed,
    versions.c.empty_pages,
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


def list_documents(conn: Connection, principal: Principal) -> list[tuple[Row, list[Row]]]:
    """The documents the caller reaches (clearance and audience), newest first."""
    docs = conn.execute(
        select(documents)
        .where(_document_reach(principal))
        .order_by(documents.c.created_at.desc(), documents.c.id)
    ).all()
    grouped = list_versions(conn, [doc.id for doc in docs])
    return [(doc, grouped[doc.id]) for doc in docs]


# --- publication, supersession, and withdrawal (ADR-0016) ---


def get_version(
    conn: Connection, version_id: uuid.UUID, principal: Principal, *, lock: bool = False
) -> Row | None:
    """The version with its document's classification, or None when it does not exist or the
    caller may not reach its document (clearance and audience; the cases look the same on
    purpose)."""
    query = (
        select(
            *_VERSION_COLUMNS,
            versions.c.blob_key,
            versions.c.stage_times,
            documents.c.classification,
            documents.c.title,
        )
        .join(documents, documents.c.id == versions.c.document_id)
        .where(versions.c.id == version_id, _document_reach(principal))
    )
    if lock:
        query = query.with_for_update(of=versions)
    return conn.execute(query).first()


# --- the extraction check (curators and the uploader read what was published) ---


def _chunk_reach(principal: Principal):
    return _where(
        reach(principal, document="chunks.document_id", classification="chunks.classification")
    )


def chunk_page(
    conn: Connection,
    principal: Principal,
    version_id: uuid.UUID,
    after: int | None,
    limit: int,
) -> list[Row]:
    """Chunks in ordinal order after the given ordinal, those the caller reaches. Reads the base
    table, which only the knowledge_rw role may do; the AI role sees published chunks through a
    view."""
    query = (
        select(
            chunks.c.id,
            chunks.c.ordinal,
            chunks.c.page_start,
            chunks.c.page_end,
            chunks.c.heading_path,
            chunks.c.text,
            chunks.c.token_estimate,
        )
        .where(chunks.c.version_id == version_id, _chunk_reach(principal))
        .order_by(chunks.c.ordinal)
        .limit(limit)
    )
    if after is not None:
        query = query.where(chunks.c.ordinal > after)
    return list(conn.execute(query))


def page_text(conn: Connection, principal: Principal, version_id: uuid.UUID, page: int) -> str:
    """The extracted text of one page: the chunks that cover it and the caller reaches, in order.
    A chunk that runs across pages is included whole in each page it covers."""
    rows = conn.execute(
        select(chunks.c.text)
        .where(
            _chunk_reach(principal),
            chunks.c.version_id == version_id,
            chunks.c.page_start <= page,
            func.coalesce(chunks.c.page_end, chunks.c.page_start) >= page,
        )
        .order_by(chunks.c.ordinal)
    )
    return "\n\n".join(row.text for row in rows)


def chunk_totals(conn: Connection, principal: Principal, version_id: uuid.UUID) -> tuple[int, int]:
    """(number of chunks, sum of their token estimates), of the chunks the caller reaches."""
    row = conn.execute(
        select(func.count(), func.coalesce(func.sum(chunks.c.token_estimate), 0)).where(
            chunks.c.version_id == version_id, _chunk_reach(principal)
        )
    ).one()
    return int(row[0]), int(row[1])


def chunk_page_spans(
    conn: Connection, principal: Principal, version_id: uuid.UUID
) -> list[tuple[int, int]]:
    """(page_start, page_end) of every chunk that has pages and the caller reaches."""
    rows = conn.execute(
        select(chunks.c.page_start, chunks.c.page_end).where(
            chunks.c.version_id == version_id,
            chunks.c.page_start.is_not(None),
            _chunk_reach(principal),
        )
    )
    return [(row.page_start, row.page_end or row.page_start) for row in rows]


def set_classification(conn: Connection, document_id: uuid.UUID, classification: str) -> None:
    """The document's level and its chunks' copy of it change together, in the caller's
    transaction (spec 5.1)."""
    conn.execute(
        update(documents).where(documents.c.id == document_id).values(classification=classification)
    )
    conn.execute(
        update(chunks)
        .where(chunks.c.document_id == document_id)
        .values(classification=classification)
    )


def set_safety_critical(conn: Connection, document_id: uuid.UUID, value: bool) -> None:
    """The flag lives on the document only; the view `published_chunks` reads it from there."""
    conn.execute(
        update(documents).where(documents.c.id == document_id).values(safety_critical=value)
    )


def lock_document(conn: Connection, document_id: uuid.UUID) -> None:
    """Serialise publications within one document, so two cannot both supersede the same version."""
    conn.execute(select(documents.c.id).where(documents.c.id == document_id).with_for_update())


def chunk_texts(conn: Connection, version_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    """(chunk id, the text to embed) in ordinal order: the index text."""
    rows = conn.execute(
        select(chunks.c.id, func.coalesce(chunks.c.index_text, chunks.c.text).label("text"))
        .where(chunks.c.version_id == version_id)
        .order_by(chunks.c.ordinal)
    )
    return [(row.id, row.text) for row in rows]


# --- the index text and the re-index command (#221) ---


def write_index(conn: Connection, entries: list[indexing.IndexEntry]) -> None:
    """Write the index text and both keyword vectors of each chunk."""
    if entries:
        conn.execute(text(indexing.WRITE_SQL), [indexing.parameters(item) for item in entries])


def published_versions(conn: Connection) -> list[Row]:
    """Every published version with its document's title and classification, oldest first."""
    return list(
        conn.execute(
            select(
                versions.c.id,
                versions.c.document_id,
                versions.c.version_number,
                documents.c.title,
                documents.c.classification,
                versions.c.format,
                versions.c.blob_key,
                versions.c.sha256,
                versions.c.language,
                versions.c.page_count,
            )
            .join(documents, documents.c.id == versions.c.document_id)
            .where(versions.c.status == "published")
            .order_by(versions.c.created_at, versions.c.id)
        )
    )


def index_entries(conn: Connection, version_id: uuid.UUID, title: str) -> list[indexing.IndexEntry]:
    """What the index of a version's chunks should hold, in ordinal order."""
    rows = conn.execute(
        select(chunks.c.id, chunks.c.heading_path, chunks.c.text)
        .where(chunks.c.version_id == version_id)
        .order_by(chunks.c.ordinal)
    )
    return [indexing.entry(row.id, title, row.heading_path, row.text) for row in rows]


def chunk_shape(conn: Connection, version_id: uuid.UUID) -> list[tuple]:
    """What the chunker decides about a version's chunks, in ordinal order: the text and where it
    sits. Two lists that are equal mean a new chunking changes nothing."""
    rows = conn.execute(
        select(
            chunks.c.ordinal,
            chunks.c.text,
            chunks.c.page_start,
            chunks.c.page_end,
            chunks.c.section_index,
            chunks.c.heading_path,
            chunks.c.token_estimate,
            chunks.c.unit_id,
        )
        .where(chunks.c.version_id == version_id)
        .order_by(chunks.c.ordinal)
    )
    return [
        (
            row.ordinal,
            row.text,
            row.page_start,
            row.page_end,
            row.section_index,
            tuple(row.heading_path),
            row.token_estimate,
            row.unit_id or "",
        )
        for row in rows
    ]


def draft_shape(drafts) -> list[tuple]:
    """`chunk_shape` of chunks not yet stored."""
    return [
        (
            d.ordinal,
            d.text,
            d.page_start,
            d.page_end,
            d.section_index,
            tuple(d.heading_path),
            d.token_estimate,
            d.unit_id or "",
        )
        for d in drafts
    ]


def set_coverage(conn: Connection, version_id: uuid.UUID, coverage, chunk_count: int) -> None:
    """Store what ingestion counted (DOC-10) and the number of chunks."""
    conn.execute(
        update(versions)
        .where(versions.c.id == version_id)
        .values(
            chunk_count=chunk_count,
            sections=coverage.sections,
            chars_extracted=coverage.chars_extracted,
            chars_indexed=coverage.chars_indexed,
            empty_pages=list(coverage.empty_pages),
        )
    )


def replace_chunks(
    conn: Connection,
    version_id: uuid.UUID,
    rows: list[dict],
    title: str,
) -> list[indexing.IndexEntry]:
    """Swap a version's chunks for new ones, in the caller's transaction. The old chunks go with
    their embeddings (ON DELETE CASCADE). Returns the index entries of the new chunks."""
    conn.execute(chunks.delete().where(chunks.c.version_id == version_id))
    conn.execute(insert(chunks), rows)
    entries = [indexing.entry(row["id"], title, row["heading_path"], row["text"]) for row in rows]
    write_index(conn, entries)
    return entries


def lock_published_version(conn: Connection, version_id: uuid.UUID) -> bool:
    """Lock the version's row; False when it is no longer published."""
    status = conn.execute(
        select(versions.c.status).where(versions.c.id == version_id).with_for_update()
    ).scalar_one_or_none()
    return status == "published"


def replace_embeddings(
    conn: Connection, rows: list[tuple[uuid.UUID, str]], vectors: list[list[float]], model: str
) -> None:
    """Swap the embeddings of these chunks for new ones, in the caller's transaction."""
    conn.execute(
        text("DELETE FROM chunk_embeddings WHERE chunk_id = ANY(:ids)"),
        {"ids": [chunk_id for chunk_id, _ in rows]},
    )
    if rows:
        store_embeddings(conn, rows, vectors, model)


def published_version_of(conn: Connection, document_id: uuid.UUID) -> Row | None:
    return conn.execute(
        select(versions.c.id, versions.c.version_number).where(
            versions.c.document_id == document_id, versions.c.status == "published"
        )
    ).first()


def drop_from_index(conn: Connection, version_id: uuid.UUID) -> int:
    """Delete a version's chunks; their embeddings go with them (ON DELETE CASCADE). Returns the
    number of chunks removed."""
    return conn.execute(chunks.delete().where(chunks.c.version_id == version_id)).rowcount


def set_status(conn: Connection, version_id: uuid.UUID, status: str, **columns) -> None:
    conn.execute(
        update(versions).where(versions.c.id == version_id).values(status=status, **columns)
    )


def store_embeddings(
    conn: Connection, rows: list[tuple[uuid.UUID, str]], vectors: list[list[float]], model: str
) -> None:
    """One embedding per chunk. The vector travels as pgvector's text form and is cast in SQL, so
    the service needs no pgvector client library."""
    conn.execute(
        text(
            "INSERT INTO chunk_embeddings (chunk_id, model_id, dimensions, embedding)"
            " VALUES (:chunk_id, :model_id, :dimensions, CAST(:embedding AS public.vector))"
        ),
        [
            {
                "chunk_id": chunk_id,
                "model_id": model,
                "dimensions": len(vector),
                "embedding": vector_literal(vector),
            }
            for (chunk_id, _), vector in zip(rows, vectors, strict=True)
        ],
    )


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8g}" for value in values) + "]"
