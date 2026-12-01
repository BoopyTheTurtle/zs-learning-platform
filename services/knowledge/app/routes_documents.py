"""Upload a document and publish it; list documents and versions; set a document's flag and
audience (DOC-01, DOC-02, DOC-04, DOC-05, DOC-06, DOC-07, SEC-01, SEC-03).

Upload is approval (ADR-0016). A file that passes the scan and extraction is chunked, embedded,
and stored as a published version in one transaction, so it is searchable when the response
arrives. A file that fails any stage stores nothing. Every write goes through the knowledge_rw
engine (ADR-0003). The only model call is the embedding of the chunks, through the gateway.
"""

import logging
import re
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr, model_validator
from sqlalchemy import Engine, Row
from sqlalchemy.exc import DataError, IntegrityError

from app import indexing, repo
from app.access import unbound
from app.audit import AuditEvent, AuditSink, emit_safely, get_audit_sink
from app.config import Settings, get_settings
from app.db import get_rw_engine
from app.errors import error
from app.gateway import Gateway, get_gateway
from app.identity import Principal, get_principal
from app.ingestion import classified, render
from app.ingestion.blobstore import BlobError, BlobStore, build_blob_store
from app.ingestion.pipeline import Coverage, IngestConfig, Ingested, IngestError, ingest
from app.ingestion.scanner import Scanner, build_scanner
from app.ingestion.text import inline
from app.publication import audit_publication, embed_texts, supersede_current
from app.tables import CLASSIFICATIONS

log = logging.getLogger("knowledge.documents")

# Headroom above the file limit for the multipart envelope and the other form fields.
FORM_OVERHEAD_BYTES = 1024 * 1024
LANGUAGE = re.compile(r"^[a-z]{2,3}$")
MAX_TITLE = 200
DEFAULT_CLASSIFICATION = "internal"  # DOC-04: an upload with no classification is never public
MAX_AUDIENCE = 50  # group IDs per document
MAX_GROUP_ID = 64  # characters per group ID


def require_manager(principal: Principal, roles: tuple[str, ...]) -> Principal:
    """The AI service principal never writes, whatever roles its token carries (ADR-0003), and
    it never lists unapproved material. Only the document-managing roles pass."""
    if principal.is_service or not principal.roles.intersection(roles):
        raise error(403, "role_not_permitted", "Your role may not manage documents.")
    return principal


def guarded_route(roles: tuple[str, ...]) -> type[APIRoute]:
    """A route class that checks the caller and the body size before FastAPI reads the body.

    FastAPI parses a multipart body before it runs dependencies, so authentication has to come
    first here, or an anonymous caller could make the service parse 25 MB. The byte count wraps
    `receive`, so it also stops chunked bodies, which send no Content-Length, in mid-stream.
    A reverse proxy in front should set its own body limit too; this is the second line."""

    class GuardedRoute(APIRoute):
        def get_route_handler(self) -> Callable:
            handler = super().get_route_handler()

            async def guarded(request: Request):
                provider = request.app.dependency_overrides.get(get_settings, get_settings)
                settings = provider()
                require_manager(get_principal(request, settings), roles)
                if request.method != "POST":
                    return await handler(request)

                limit = settings.upload_ceiling() + FORM_OVERHEAD_BYTES
                declared = request.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > limit:
                    raise too_large()
                received = 0

                async def counting_receive():
                    nonlocal received
                    message = await request.receive()
                    if message["type"] == "http.request":
                        received += len(message.get("body", b""))
                        if received > limit:
                            raise too_large()
                    return message

                return await handler(Request(request.scope, counting_receive, request._send))

            return guarded

    return GuardedRoute


def too_large() -> HTTPException:
    return error(413, "file_too_large", "The upload is larger than the size limit.")


class CoverageOut(BaseModel):
    sections: int
    chars_extracted: int
    chars_indexed: int
    empty_pages: list[int]
    warnings: list[Literal["shortfall", "empty_pages"]]


def coverage_of(row) -> CoverageOut | None:
    """What the version's ingestion counted (DOC-10), or None for a version stored before the
    count existed (#268) and not yet chunked again."""
    if getattr(row, "sections", None) is None:
        return None
    coverage = Coverage(
        pages=None,
        sections=row.sections,
        chars_extracted=row.chars_extracted,
        chars_indexed=row.chars_indexed,
        empty_pages=tuple(row.empty_pages or ()),
    )
    return CoverageOut(
        sections=coverage.sections,
        chars_extracted=coverage.chars_extracted,
        chars_indexed=coverage.chars_indexed,
        empty_pages=list(coverage.empty_pages),
        warnings=coverage.warnings,
    )


class VersionOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    version_number: int
    status: str
    filename: str
    format: str
    size_bytes: int
    sha256: str
    language: str
    page_count: int | None
    chunk_count: int
    scanner: str
    created_at: datetime
    created_by: str
    published_at: datetime | None = None
    published_by: str | None = None
    withdrawn_at: datetime | None = None
    withdrawn_by: str | None = None
    rejected_at: datetime | None = None
    rejected_by: str | None = None
    reject_reason: str | None = None
    coverage: CoverageOut | None = None

    @model_validator(mode="before")
    @classmethod
    def _read_coverage(cls, data):
        """A database row carries the count in four columns; the response groups them."""
        if isinstance(data, dict):
            return data
        values = {name: getattr(data, name) for name in cls.model_fields if hasattr(data, name)}
        values["coverage"] = coverage_of(data)
        return values


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    classification: str
    safety_critical: bool
    audience: list[str]
    language: str
    created_at: datetime
    created_by: str
    version_count: int
    latest_version: VersionOut


class SafetyCriticalChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    safety_critical: StrictBool


class AudienceChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group_ids: list[StrictStr]


class UploadResult(BaseModel):
    document: DocumentOut
    version: VersionOut


def _document_out(doc: Row, doc_versions: list[Row]) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        title=doc.title,
        classification=doc.classification,
        safety_critical=doc.safety_critical,
        audience=sorted(doc.audience),
        language=doc.language,
        created_at=doc.created_at,
        created_by=doc.created_by,
        version_count=len(doc_versions),
        latest_version=VersionOut.model_validate(doc_versions[0], from_attributes=True),
    )


def get_engine() -> Engine:
    return get_rw_engine()


def get_scanner(settings: Annotated[Settings, Depends(get_settings)]) -> Scanner:
    return build_scanner(settings)


def get_blob_store(settings: Annotated[Settings, Depends(get_settings)]) -> BlobStore:
    return build_blob_store(settings)


def _read_limited(file: UploadFile, limit: int) -> bytes:
    data = bytearray()
    while chunk := file.file.read(1024 * 1024):
        data += chunk
        if len(data) > limit:
            raise error(
                413,
                "file_too_large",
                f"The file is larger than the {limit // (1024 * 1024)} MB limit.",
            )
    return bytes(data)


def _check_classification(
    value: str | None, principal: Principal, default: str = DEFAULT_CLASSIFICATION
) -> str:
    """DOC-04 / SEC-01: an absent classification takes the default, a given one must be a known
    level, may not name state-secret material, and may not exceed the uploader's own clearance."""
    value = (value or "").strip() or default
    if classified.is_declared_classified(value):
        raise error(
            422,
            "classified_material_rejected",
            "State secrets never enter the platform. Do not upload this document.",
        )
    if value not in CLASSIFICATIONS:
        raise error(
            422,
            "classification_invalid",
            f"The classification must be one of: {', '.join(CLASSIFICATIONS)}.",
        )
    if CLASSIFICATIONS.index(value) > CLASSIFICATIONS.index(principal.clearance):
        raise error(
            403,
            "classification_above_clearance",
            "You cannot upload a document classified above your own clearance.",
        )
    return value


def _check_audience(group_ids: list[str] | None, principal: Principal) -> list[str]:
    """DOC-06, SEC-03: up to 50 distinct group IDs of 1 to 64 characters, sorted. An instructor
    names only groups from their own token; a content owner or an administrator names any ID.
    The service cannot check that a group exists: an ID no token carries admits nobody."""
    values = list(group_ids or [])
    if (
        len(values) > MAX_AUDIENCE
        or len(set(values)) != len(values)
        or not all(0 < len(v) <= MAX_GROUP_ID and v == v.strip() for v in values)
    ):
        raise error(
            422,
            "audience_invalid",
            f"Name up to {MAX_AUDIENCE} different groups, each by its ID.",
        )
    if not unbound(principal) and not set(values) <= set(principal.groups):
        raise error(
            422,
            "audience_group_not_allowed",
            "You may restrict a document only to groups you belong to.",
        )
    return sorted(values)


def _audit_audience(
    sink: AuditSink, principal: Principal, document_id, before: list[str], after: list[str]
) -> None:
    """`document.audience` with the group IDs added and removed; no change writes no event."""
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    if added or removed:
        emit_safely(
            sink,
            AuditEvent(
                "document.audience",
                principal.sub,
                str(document_id),
                {"added": added, "removed": removed},
            ),
        )


def _check_same_classification(doc: Row, classification: str) -> None:
    if doc.classification != classification:
        raise error(
            422,
            "classification_mismatch",
            f"The document is classified {doc.classification}; "
            "a new version keeps that classification.",
        )


def _check_language(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    if value and not LANGUAGE.match(value):
        raise error(
            422, "language_invalid", "The language is a two- or three-letter code, such as lv."
        )
    return value or None


def _run_pipeline(
    file: UploadFile | None, language: str | None, scanner: Scanner, settings: Settings
):
    if file is None or not file.filename:
        raise error(422, "file_required", "Choose a file to upload.")
    data = _read_limited(file, settings.upload_ceiling())
    try:
        return data, ingest(
            data,
            file.filename,
            scanner=scanner,
            config=IngestConfig.from_settings(settings),
            language=language,
        )
    except IngestError as exc:
        raise error(exc.status, exc.code, exc.message) from exc


def _publish(
    engine: Engine,
    blobs: BlobStore,
    gateway: Gateway,
    sink: AuditSink,
    settings: Settings,
    *,
    data: bytes,
    ingested: Ingested,
    principal: Principal,
    classification: str,
    document_id: uuid.UUID | None,
    title: str = "",
    audience: list[str] | None = None,
) -> UploadResult:
    """Publish an ingested file. The pipeline has scanned, extracted, and chunked it. Stages that
    can still refuse it run before the transaction, so a refusal stores nothing:

    1. Embed the chunks through the gateway. Rendering the PDF and page images (#94) slots in
       here too, ahead of the embedding, and raises `render_failed` or `render_timeout`.
    2. One transaction: the document row (or its lock), the replaced version superseded, the new
       version published with its chunks and embeddings. The original goes to the blob store
       inside it, and is deleted again if the transaction fails.
    3. After the commit, the audit events `version.upload` and `version.supersede`.
    """
    if document_id is not None:  # a new version takes the document's title, which never changes
        with engine.connect() as conn:
            doc = repo.get_document(conn, document_id, principal)
        if doc is None:
            raise error(404, "document_not_found", "No such document.")
        title = doc.title
    new_document = document_id is None
    # The embedding reads what search reads: the title, the heading path, then the text.
    index_texts = [
        indexing.index_text(title, draft.heading_path, draft.text) for draft in ingested.chunks
    ]
    model, vectors = embed_texts(
        gateway,
        index_texts,
        classification,
        settings.embed_batch_size,
        settings.embedding_dimensions,
    )
    version_id = uuid.uuid4()
    key = ""
    written = False
    superseded = None
    try:
        with engine.begin() as conn:
            if document_id is None:
                document_id = repo.insert_document(
                    conn,
                    title=title,
                    classification=classification,
                    language=ingested.language,
                    created_by=principal.sub,
                    audience=audience,
                )
            else:
                doc = repo.get_document(conn, document_id, principal, lock=True)
                if doc is None:
                    raise error(404, "document_not_found", "No such document.")
                _check_same_classification(doc, classification)
                if repo.has_version_with_hash(conn, document_id, ingested.sha256):
                    raise error(
                        409,
                        "duplicate_version",
                        "This exact file is already a version of the document.",
                    )
            key = f"{document_id}/{version_id}"
            superseded = supersede_current(conn, document_id)
            chunk_rows = repo.insert_version(
                conn,
                document_id=document_id,
                version_id=version_id,
                blob_key=key,
                classification=classification,
                ingested=ingested,
                created_by=principal.sub,
                title=title,
            )
            repo.store_embeddings(conn, chunk_rows, vectors, model)
            try:
                blobs.put(key, data)
                written = True
                if ingested.rendered is not None:
                    render.save(blobs, key, ingested.rendered)  # the PDF and pages, beside it
            except BlobError as exc:
                log.error("blob store failed: %s", exc)
                raise error(
                    503, "storage_unavailable", "The file store is unavailable. Try again later."
                ) from exc
            doc = repo.get_document(conn, document_id, principal)
            doc_versions = repo.list_versions(conn, [document_id])[document_id]
    except DataError as exc:
        # The database refused a value the checks above let through. Never a 500.
        _forget(blobs, key, written)
        raise error(
            422, "invalid_content", "The document holds a value the service cannot store."
        ) from exc
    except IntegrityError as exc:
        _forget(blobs, key, written)
        raise error(
            409, "duplicate_version", "This exact file is already a version of the document."
        ) from exc
    except BaseException:
        _forget(blobs, key, written)
        raise
    finally:
        ingested.close()  # the temporary page images
    published = doc_versions[0]
    coverage = ingested.coverage
    if coverage is not None and coverage.warnings:
        # The version publishes anyway (#268). The numbers are stored on it.
        log.warning(
            "coverage warning for version %s: %s (extracted %d, indexed %d, empty pages %s)",
            version_id,
            ",".join(coverage.warnings),
            coverage.chars_extracted,
            coverage.chars_indexed,
            list(coverage.empty_pages),
        )
    audit_publication(
        sink,
        principal.sub,
        version_id=version_id,
        document_id=document_id,
        version_number=published.version_number,
        classification=classification,
        chunks=len(ingested.chunks),
        model=model,
        superseded=superseded,
    )
    if new_document:
        _audit_audience(sink, principal, document_id, [], list(audience or []))
    return UploadResult(
        document=_document_out(doc, doc_versions),
        version=VersionOut.model_validate(published, from_attributes=True),
    )


def _forget(blobs: BlobStore, key: str, written: bool) -> None:
    if written:
        try:
            blobs.delete(key)
            render.discard(blobs, key)
        except BlobError:
            log.error("could not remove orphan blob %s", key)


def build_router(roles: tuple[str, ...], curators: tuple[str, ...]) -> APIRouter:
    """The document routes for the given uploading roles (the service's UPLOADERS). `curators`
    may change any document's safety-critical flag; an instructor only their own document's."""

    def manager(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        return require_manager(principal, roles)

    Manager = Annotated[Principal, Depends(manager)]
    router = APIRouter(route_class=guarded_route(roles))

    @router.get("/v1/documents", response_model=list[DocumentOut])
    def list_documents(principal: Manager, engine: Annotated[Engine, Depends(get_engine)]):
        with engine.connect() as conn:
            rows = repo.list_documents(conn, principal)
        return [_document_out(doc, doc_versions) for doc, doc_versions in rows if doc_versions]

    @router.post("/v1/documents", status_code=201, response_model=UploadResult)
    def create_document(
        principal: Manager,
        engine: Annotated[Engine, Depends(get_engine)],
        scanner: Annotated[Scanner, Depends(get_scanner)],
        blobs: Annotated[BlobStore, Depends(get_blob_store)],
        gateway: Annotated[Gateway, Depends(get_gateway)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
        settings: Annotated[Settings, Depends(get_settings)],
        file: Annotated[UploadFile | None, File()] = None,
        classification: Annotated[str | None, Form()] = None,
        title: Annotated[str | None, Form()] = None,
        language: Annotated[str | None, Form()] = None,
        audience: Annotated[list[str] | None, Form()] = None,
    ):
        level = _check_classification(classification, principal)
        groups = _check_audience(audience, principal)
        title = inline(title or "")  # no control characters, one line, NFC
        if not title or len(title) > MAX_TITLE:
            raise error(
                422, "title_required", f"Give the document a title of up to {MAX_TITLE} characters."
            )
        declared = _check_language(language)
        data, ingested = _run_pipeline(file, declared, scanner, settings)
        return _publish(
            engine,
            blobs,
            gateway,
            sink,
            settings,
            data=data,
            ingested=ingested,
            principal=principal,
            classification=level,
            document_id=None,
            title=title,
            audience=groups,
        )

    @router.get("/v1/documents/{document_id}/versions", response_model=list[VersionOut])
    def list_versions(
        document_id: str, principal: Manager, engine: Annotated[Engine, Depends(get_engine)]
    ):
        parsed = _parse_id(document_id)
        with engine.connect() as conn:
            if repo.get_document(conn, parsed, principal) is None:
                raise error(404, "document_not_found", "No such document.")
            return repo.list_versions(conn, [parsed])[parsed]

    @router.post(
        "/v1/documents/{document_id}/versions", status_code=201, response_model=UploadResult
    )
    def create_version(
        document_id: str,
        principal: Manager,
        engine: Annotated[Engine, Depends(get_engine)],
        scanner: Annotated[Scanner, Depends(get_scanner)],
        blobs: Annotated[BlobStore, Depends(get_blob_store)],
        gateway: Annotated[Gateway, Depends(get_gateway)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
        settings: Annotated[Settings, Depends(get_settings)],
        file: Annotated[UploadFile | None, File()] = None,
        classification: Annotated[str | None, Form()] = None,
        language: Annotated[str | None, Form()] = None,
    ):
        parsed = _parse_id(document_id)
        declared = _check_language(language)
        with engine.connect() as conn:
            doc = repo.get_document(conn, parsed, principal)
        if doc is None:
            raise error(404, "document_not_found", "No such document.")
        # A new version keeps the document's classification; one given in the form must match.
        level = _check_classification(classification, principal, default=doc.classification)
        _check_same_classification(doc, level)
        data, ingested = _run_pipeline(file, declared, scanner, settings)
        return _publish(
            engine,
            blobs,
            gateway,
            sink,
            settings,
            data=data,
            ingested=ingested,
            principal=principal,
            classification=level,
            document_id=parsed,
        )

    @router.put("/v1/documents/{document_id}/safety-critical", response_model=DocumentOut)
    def set_safety_critical(
        document_id: str,
        body: SafetyCriticalChange,
        principal: Manager,
        engine: Annotated[Engine, Depends(get_engine)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        """Mark a document safety-critical or not (ADR-0011, AST-03). A curator changes any
        document; an instructor only one they created. The route class has already turned away
        learners and service principals. A change writes one audit event; the same value writes
        none."""
        parsed = _parse_id(document_id)
        with engine.begin() as conn:
            doc = repo.get_document(conn, parsed, principal, lock=True)
            doc_versions = repo.list_versions(conn, [parsed]).get(parsed, []) if doc else []
            if doc is None or not doc_versions:
                raise error(404, "document_not_found", "No such document.")
            if not principal.roles.intersection(curators) and doc.created_by != principal.sub:
                raise error(
                    403,
                    "role_not_permitted",
                    "Only the document's uploader or a curator may change this.",
                )
            previous = doc.safety_critical
            if previous != body.safety_critical:
                repo.set_safety_critical(conn, parsed, body.safety_critical)
                doc = repo.get_document(conn, parsed, principal)
        if previous != body.safety_critical:
            emit_safely(
                sink,
                AuditEvent(
                    "document.safety_critical",
                    principal.sub,
                    str(parsed),
                    {"from": previous, "to": body.safety_critical},
                ),
            )
        return _document_out(doc, doc_versions)

    @router.put("/v1/documents/{document_id}/audience", response_model=DocumentOut)
    def set_audience(
        document_id: str,
        body: AudienceChange,
        principal: Manager,
        engine: Annotated[Engine, Depends(get_engine)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        """Set the groups a document is for (DOC-06, SEC-03). A curator changes any document;
        an instructor only one they created, and names only their own groups. The change applies
        to every version at the next request; nothing is re-indexed. A change writes one audit
        event; the same audience writes none."""
        parsed = _parse_id(document_id)
        with engine.begin() as conn:
            doc = repo.get_document(conn, parsed, principal, lock=True)
            doc_versions = repo.list_versions(conn, [parsed]).get(parsed, []) if doc else []
            if doc is None or not doc_versions:
                raise error(404, "document_not_found", "No such document.")
            if not principal.roles.intersection(curators) and doc.created_by != principal.sub:
                raise error(
                    403,
                    "role_not_permitted",
                    "Only the document's uploader or a curator may change this.",
                )
            groups = _check_audience(body.group_ids, principal)
            previous = sorted(doc.audience)
            if previous != groups:
                repo.set_audience(conn, parsed, groups)
                doc = repo.get_document(conn, parsed, principal)
        _audit_audience(sink, principal, parsed, previous, groups)
        return _document_out(doc, doc_versions)

    return router


def _parse_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise error(404, "document_not_found", "No such document.") from None
