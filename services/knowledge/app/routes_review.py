"""The extraction check: read what an upload published (DOC-05, DOC-06, PRN-11, RAG-01).

Upload publishes (ADR-0016), so reading the extracted text gates nothing; it lets the uploader
or a curator confirm the extraction is sound and withdraw the version if it is not. These routes
give the version detail, the extracted chunks, the original file, a classification change, and
the deprecated rejection of a version that predates the change. The content owner and admin read
any version; an instructor reads the ones they uploaded, and the detail and chunks of any
published version they reach (clearance and audience, #252), which is what core reads when a
course owner drafts from a document someone else uploaded (#341); the original stays with the
uploader and the curators; the classification change is for curators only. The AI service
principal gets 403 on all of them (ADR-0003), and its read path
never sees an unpublished chunk: it reads a view of published chunks and holds no grant on the
tables these routes read.
"""

import logging
import uuid
from collections.abc import Iterator
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, Row, func

from app import repo
from app.audit import AuditEvent, AuditSink, emit_safely, get_audit_sink
from app.errors import error
from app.identity import CLEARANCES, Principal, get_principal
from app.ingestion.blobstore import BlobError, BlobStore
from app.routes_documents import VersionOut, get_blob_store, get_engine, require_manager
from app.routes_index import parse_version_id
from app.tables import CLASSIFICATIONS, REJECT_REASONS

log = logging.getLogger("knowledge.review")

MAX_CHUNK_PAGE = 200
DEFAULT_CHUNK_PAGE = 50

# What a browser may be told about each stored format. Only a PDF is shown inline; the rest
# download, and they never run in the service's origin (sandboxing policy below).
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt": "text/plain; charset=utf-8",
    "html": "text/html; charset=utf-8",
}


class ScanOut(BaseModel):
    scanner: str
    verdict: str
    scanned_at: str | None


class ExtractionOut(BaseModel):
    extracted_at: str | None
    language: str
    page_count: int | None
    chunk_count: int
    token_estimate: int
    pages_uncovered: list[int] | None


class VersionDetail(VersionOut):
    document_title: str
    classification: str
    scan: ScanOut
    extraction: ExtractionOut


class ReviewChunk(BaseModel):
    id: uuid.UUID
    ordinal: int
    page_start: int | None
    page_end: int | None
    heading_path: list[str]
    text: str
    token_estimate: int


class ChunkPage(BaseModel):
    items: list[ReviewChunk]
    total: int
    next_after: int | None


class ClassificationChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    classification: str


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str


def pages_uncovered(page_count: int | None, spans: list[tuple[int, int]]) -> list[int] | None:
    """Pages from 1 outside every chunk's page range, or None when the format has no pages. A chunk
    that runs across a blank page covers it, so this lists the gaps the chunks leave, not every
    page the extractor found empty."""
    if page_count is None:
        return None
    covered: set[int] = set()
    for start, end in spans:
        covered.update(range(max(start, 1), min(end, page_count) + 1))
    return [page for page in range(1, page_count + 1) if page not in covered]


def version_detail(conn, principal: Principal, row: Row) -> VersionDetail:
    count, tokens = repo.chunk_totals(conn, principal, row.id)
    pages = (
        pages_uncovered(row.page_count, repo.chunk_page_spans(conn, principal, row.id))
        if row.format in ("pdf", "pptx")
        else None
    )
    times = row.stage_times or {}
    base = VersionOut.model_validate(row, from_attributes=True).model_dump()
    return VersionDetail(
        **base,
        document_title=row.title,
        classification=row.classification,
        # Only a clean file is stored; the scanner's verdict is the fact that it got this far.
        scan=ScanOut(scanner=row.scanner, verdict="clean", scanned_at=times.get("scanned")),
        extraction=ExtractionOut(
            extracted_at=times.get("extracted"),
            language=row.language,
            page_count=row.page_count,
            chunk_count=count,
            token_estimate=tokens,
            pages_uncovered=pages,
        ),
    )


def _load(
    conn,
    principal: Principal,
    version_id: uuid.UUID,
    *,
    lock: bool = False,
    curators: tuple[str, ...] = (),
    published_to_reach: bool = False,
) -> Row:
    """The version, or 404 outside the caller's reach (clearance and audience). With `curators`
    given, a caller outside those roles gets 403 unless they uploaded it, or, with
    `published_to_reach`, the version is published: its text is then what search already gives
    the caller, so a course owner may draft from it (#341)."""
    row = repo.get_version(conn, version_id, principal, lock=lock)
    if row is None:
        raise error(404, "version_not_found", "No such version.")
    if published_to_reach and row.status == "published":
        return row
    if curators and not principal.roles.intersection(curators) and row.created_by != principal.sub:
        raise error(
            403, "role_not_permitted", "Only the uploader or a curator may read this version."
        )
    return row


def classify_version(
    engine: Engine,
    sink: AuditSink,
    principal: Principal,
    version_id: uuid.UUID,
    classification: str,
) -> VersionDetail:
    if classification not in CLASSIFICATIONS:
        raise error(
            422,
            "classification_invalid",
            f"The classification must be one of: {', '.join(CLASSIFICATIONS)}.",
        )
    if CLEARANCES.index(classification) > CLEARANCES.index(principal.clearance):
        raise error(
            403,
            "classification_above_clearance",
            "You cannot classify a document above your own clearance.",
        )
    with engine.begin() as conn:
        found = _load(conn, principal, version_id, lock=True)
        if found.status != "published":
            raise error(
                409,
                "version_not_published",
                "Only a published version can be reclassified.",
            )
        repo.lock_document(conn, found.document_id)
        previous = found.classification
        if previous != classification:
            repo.set_classification(conn, found.document_id, classification)
        out = version_detail(conn, principal, _load(conn, principal, version_id))
    if previous != classification:
        emit_safely(
            sink,
            AuditEvent(
                "version.classify",
                principal.sub,
                str(version_id),
                {
                    "document_id": str(found.document_id),
                    "version_number": found.version_number,
                    "from": previous,
                    "to": classification,
                },
            ),
        )
    return out


def reject_version(
    engine: Engine,
    sink: AuditSink,
    principal: Principal,
    version_id: uuid.UUID,
    reason: str,
) -> VersionOut:
    if reason not in REJECT_REASONS:
        raise error(
            422,
            "reject_reason_invalid",
            f"The reason must be one of: {', '.join(REJECT_REASONS)}.",
        )
    with engine.begin() as conn:
        found = _load(conn, principal, version_id, lock=True)
        # A version in the background pipeline (#254) is not in review: its job decides.
        if found.status != "processed" or found.ingestion_state is not None:
            raise error(
                409, "version_not_in_review", "Only a version that is in review can be rejected."
            )
        # A rejected version is withdrawn, with the reason kept. It was never published.
        repo.drop_from_index(conn, version_id)
        repo.set_status(
            conn,
            version_id,
            "withdrawn",
            withdrawn_at=func.now(),
            withdrawn_by=principal.sub,
            rejected_at=func.now(),
            rejected_by=principal.sub,
            reject_reason=reason,
        )
        out = VersionOut.model_validate(_load(conn, principal, version_id), from_attributes=True)
    emit_safely(
        sink,
        AuditEvent(
            "version.reject",
            principal.sub,
            str(version_id),
            {
                "document_id": str(found.document_id),
                "version_number": found.version_number,
                "classification": found.classification,
                "reason": reason,
            },
        ),
    )
    return out


def _download_name(filename: str) -> str:
    """Content-Disposition filename parameters: an ASCII fallback and the UTF-8 form (RFC 6266)."""
    ascii_name = "".join(
        c if c.isascii() and c.isprintable() and c not in '"\\;' else "_" for c in filename
    )
    return f"filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"


def original_response(blobs: BlobStore, row: Row) -> StreamingResponse:
    """The stored bytes, as the stored format. The blob key comes from the database, never from
    the request, and the store refuses a key that leaves its root."""
    try:
        size, pieces = blobs.stream(row.blob_key)
    except BlobError as exc:
        log.error("original of version %s unreadable: %s", row.id, exc)
        raise error(
            503, "storage_unavailable", "The file store is unavailable. Try again later."
        ) from exc
    inline = row.format == "pdf"
    disposition = "inline" if inline else "attachment"
    headers = {
        "Content-Length": str(size),
        "Content-Disposition": f"{disposition}; {_download_name(row.filename)}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    if not inline:
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return StreamingResponse(
        _counted(pieces, size), media_type=MEDIA_TYPES[row.format], headers=headers
    )


def _counted(pieces: Iterator[bytes], size: int) -> Iterator[bytes]:
    """Stop at the announced length, so a blob that grew after fstat cannot break the framing."""
    sent = 0
    for piece in pieces:
        piece = piece[: size - sent]
        sent += len(piece)
        yield piece
        if sent >= size:
            break


def build_review_router(curators: tuple[str, ...]) -> APIRouter:
    router = APIRouter()

    def curator(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        return require_manager(principal, curators)

    def reader(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        """Curators, and instructors for the versions they uploaded."""
        return require_manager(principal, (*curators, "instructor"))

    Curator = Annotated[Principal, Depends(curator)]
    Reader = Annotated[Principal, Depends(reader)]
    Db = Annotated[Engine, Depends(get_engine)]

    @router.get("/v1/versions/{version_id}", response_model=VersionDetail)
    def read_version(version_id: str, principal: Reader, engine: Db):
        parsed = parse_version_id(version_id)
        with engine.connect() as conn:
            row = _load(conn, principal, parsed, curators=curators, published_to_reach=True)
            return version_detail(conn, principal, row)

    @router.get("/v1/versions/{version_id}/chunks", response_model=ChunkPage)
    def read_chunks(
        version_id: str,
        principal: Reader,
        engine: Db,
        after: Annotated[int | None, Query(ge=0)] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_CHUNK_PAGE)] = DEFAULT_CHUNK_PAGE,
    ):
        parsed = parse_version_id(version_id)
        with engine.connect() as conn:
            _load(conn, principal, parsed, curators=curators, published_to_reach=True)
            rows = repo.chunk_page(conn, principal, parsed, after, limit + 1)
            total, _ = repo.chunk_totals(conn, principal, parsed)
        page = rows[:limit]
        return ChunkPage(
            items=[ReviewChunk.model_validate(row, from_attributes=True) for row in page],
            total=total,
            next_after=page[-1].ordinal if len(rows) > limit else None,
        )

    @router.get("/v1/versions/{version_id}/original")
    def read_original(
        version_id: str,
        principal: Reader,
        engine: Db,
        blobs: Annotated[BlobStore, Depends(get_blob_store)],
    ):
        parsed = parse_version_id(version_id)
        with engine.connect() as conn:
            row = _load(conn, principal, parsed, curators=curators)
        return original_response(blobs, row)

    @router.put("/v1/versions/{version_id}/classification", response_model=VersionDetail)
    def classify(
        version_id: str,
        body: ClassificationChange,
        principal: Curator,
        engine: Db,
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        return classify_version(
            engine, sink, principal, parse_version_id(version_id), body.classification
        )

    @router.post("/v1/versions/{version_id}/reject", response_model=VersionOut, deprecated=True)
    def reject(
        version_id: str,
        body: RejectRequest,
        principal: Curator,
        engine: Db,
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        return reject_version(engine, sink, principal, parse_version_id(version_id), body.reason)

    return router
