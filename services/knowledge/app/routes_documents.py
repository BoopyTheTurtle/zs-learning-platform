"""Upload a document and send it to review; list documents and versions (DOC-01, DOC-02,
DOC-04, DOC-05, SEC-01).

Ingestion ends at `in_review`. Approval, indexing, and search belong to later tickets, and no
route here calls a model. Every write goes through the knowledge_rw engine (ADR-0003).
"""

import logging
import re
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.routing import APIRoute
from pydantic import BaseModel
from sqlalchemy import Engine, Row
from sqlalchemy.exc import DataError, IntegrityError

from app import repo
from app.config import Settings, get_settings
from app.db import get_rw_engine
from app.identity import Principal, get_principal
from app.ingestion import classified, render
from app.ingestion.blobstore import BlobError, BlobStore, build_blob_store
from app.ingestion.pipeline import IngestConfig, Ingested, IngestError, ingest
from app.ingestion.scanner import Scanner, build_scanner
from app.ingestion.text import inline
from app.tables import CLASSIFICATIONS

log = logging.getLogger("knowledge.documents")

# Headroom above the file limit for the multipart envelope and the other form fields.
FORM_OVERHEAD_BYTES = 1024 * 1024
LANGUAGE = re.compile(r"^[a-z]{2,3}$")
MAX_TITLE = 200


def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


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
    approved_at: datetime | None = None
    approved_by: str | None = None
    revoked_at: datetime | None = None
    revoked_by: str | None = None
    rejected_at: datetime | None = None
    rejected_by: str | None = None
    reject_reason: str | None = None


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    classification: str
    language: str
    created_at: datetime
    created_by: str
    version_count: int
    latest_version: VersionOut


class UploadResult(BaseModel):
    document: DocumentOut
    version: VersionOut


def _document_out(doc: Row, doc_versions: list[Row]) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        title=doc.title,
        classification=doc.classification,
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


def _check_classification(value: str | None, principal: Principal) -> str:
    """DOC-04 / SEC-01: a classification is required, must be a known level, may not name
    state-secret material, and may not exceed the uploader's own clearance."""
    value = (value or "").strip()
    if not value:
        raise error(422, "classification_required", "Choose a classification before uploading.")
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


def _store(
    engine: Engine,
    blobs: BlobStore,
    *,
    data: bytes,
    ingested: Ingested,
    principal: Principal,
    classification: str,
    document_id: uuid.UUID | None,
    title: str = "",
) -> UploadResult:
    """One transaction: the document row (or its lock), the version, and the chunks. The original
    goes to the blob store inside it, and is deleted again if the transaction fails."""
    version_id = uuid.uuid4()
    key = ""
    written = False
    try:
        with engine.begin() as conn:
            if document_id is None:
                document_id = repo.insert_document(
                    conn,
                    title=title,
                    classification=classification,
                    language=ingested.language,
                    created_by=principal.sub,
                )
            else:
                doc = repo.get_document(conn, document_id, principal.clearance, lock=True)
                if doc is None:
                    raise error(404, "document_not_found", "No such document.")
                if doc.classification != classification:
                    raise error(
                        422,
                        "classification_mismatch",
                        f"The document is classified {doc.classification}; "
                        "a new version keeps that classification.",
                    )
                if repo.has_version_with_hash(conn, document_id, ingested.sha256):
                    raise error(
                        409,
                        "duplicate_version",
                        "This exact file is already a version of the document.",
                    )
            key = f"{document_id}/{version_id}"
            repo.insert_version(
                conn,
                document_id=document_id,
                version_id=version_id,
                blob_key=key,
                classification=classification,
                ingested=ingested,
                created_by=principal.sub,
            )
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
            doc = repo.get_document(conn, document_id, principal.clearance)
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
    return UploadResult(
        document=_document_out(doc, doc_versions),
        version=VersionOut.model_validate(doc_versions[0], from_attributes=True),
    )


def _forget(blobs: BlobStore, key: str, written: bool) -> None:
    if written:
        try:
            blobs.delete(key)
            render.discard(blobs, key)
        except BlobError:
            log.error("could not remove orphan blob %s", key)


def build_router(roles: tuple[str, ...]) -> APIRouter:
    """The document routes for the given uploading roles (the service's UPLOADERS)."""

    def manager(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        return require_manager(principal, roles)

    Manager = Annotated[Principal, Depends(manager)]
    router = APIRouter(route_class=guarded_route(roles))

    @router.get("/v1/documents", response_model=list[DocumentOut])
    def list_documents(principal: Manager, engine: Annotated[Engine, Depends(get_engine)]):
        with engine.connect() as conn:
            rows = repo.list_documents(conn, principal.clearance)
        return [_document_out(doc, doc_versions) for doc, doc_versions in rows if doc_versions]

    @router.post("/v1/documents", status_code=201, response_model=UploadResult)
    def create_document(
        principal: Manager,
        engine: Annotated[Engine, Depends(get_engine)],
        scanner: Annotated[Scanner, Depends(get_scanner)],
        blobs: Annotated[BlobStore, Depends(get_blob_store)],
        settings: Annotated[Settings, Depends(get_settings)],
        file: Annotated[UploadFile | None, File()] = None,
        classification: Annotated[str | None, Form()] = None,
        title: Annotated[str | None, Form()] = None,
        language: Annotated[str | None, Form()] = None,
    ):
        level = _check_classification(classification, principal)
        title = inline(title or "")  # no control characters, one line, NFC
        if not title or len(title) > MAX_TITLE:
            raise error(
                422, "title_required", f"Give the document a title of up to {MAX_TITLE} characters."
            )
        declared = _check_language(language)
        data, ingested = _run_pipeline(file, declared, scanner, settings)
        return _store(
            engine,
            blobs,
            data=data,
            ingested=ingested,
            principal=principal,
            classification=level,
            document_id=None,
            title=title,
        )

    @router.get("/v1/documents/{document_id}/versions", response_model=list[VersionOut])
    def list_versions(
        document_id: str, principal: Manager, engine: Annotated[Engine, Depends(get_engine)]
    ):
        parsed = _parse_id(document_id)
        with engine.connect() as conn:
            if repo.get_document(conn, parsed, principal.clearance) is None:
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
        settings: Annotated[Settings, Depends(get_settings)],
        file: Annotated[UploadFile | None, File()] = None,
        classification: Annotated[str | None, Form()] = None,
        language: Annotated[str | None, Form()] = None,
    ):
        parsed = _parse_id(document_id)
        level = _check_classification(classification, principal)
        declared = _check_language(language)
        with engine.connect() as conn:
            if repo.get_document(conn, parsed, principal.clearance) is None:
                raise error(404, "document_not_found", "No such document.")
        data, ingested = _run_pipeline(file, declared, scanner, settings)
        return _store(
            engine,
            blobs,
            data=data,
            ingested=ingested,
            principal=principal,
            classification=level,
            document_id=parsed,
        )

    return router


def _parse_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise error(404, "document_not_found", "No such document.") from None
