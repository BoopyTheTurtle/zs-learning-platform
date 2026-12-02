"""Withdraw a published version, search the published index, and the deprecated approve, reject,
and revoke calls (DOC-07, DOC-08, RAG-01, RAG-03, RAG-04, AST-01, AST-06).

Upload publishes (ADR-0016; see routes_documents), so nothing waits for approval. Withdrawal is the
only way a version leaves the index besides supersession: one transaction changes the status and
deletes the chunks and their embeddings. Search reads through the read-only AI role and the view
of published chunks. `approve` and `revoke` stay as thin wrappers until the web drops them:
`revoke` calls withdraw, and `approve` publishes only a version that predates the change.
"""

import logging
import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Engine, func

from app import ingest_jobs, repo
from app.audit import AuditEvent, AuditSink, emit_safely, get_audit_sink
from app.config import Settings, get_settings
from app.core_client import AiSwitch, get_ai_switch, require_ai
from app.db import get_ai_ro_engine, get_rw_engine
from app.errors import error
from app.gateway import Gateway, GatewayError, get_gateway
from app.identity import Principal, get_principal
from app.outcomes import record_search
from app.publication import audit_publication, embed_texts, supersede_current
from app.ratelimit import limit_search
from app.routes_documents import VersionOut, require_manager
from app.search import Passage, search_passages

log = logging.getLogger("knowledge.index")


def get_engine() -> Engine:
    return get_rw_engine()


def get_ro_engine() -> Engine:
    return get_ai_ro_engine()


def parse_version_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise error(404, "version_not_found", "No such version.") from None


def _version_out(conn, principal: Principal, version_id: uuid.UUID) -> VersionOut:
    return VersionOut.model_validate(
        repo.get_version(conn, version_id, principal), from_attributes=True
    )


def approve_version(
    engine: Engine,
    gateway: Gateway,
    sink: AuditSink,
    settings: Settings,
    principal: Principal,
    version_id: uuid.UUID,
) -> VersionOut:
    """Deprecated. A published version is returned unchanged: the upload already approved it.
    A `processed` version, left over from before upload published, is published now, so the
    versions that waited in review are not stranded. Any other status is a conflict."""
    with engine.connect() as conn:
        found = repo.get_version(conn, version_id, principal)
        if found is None:
            raise error(404, "version_not_found", "No such version.")
        if found.status == "published":
            return VersionOut.model_validate(found, from_attributes=True)
        # A version in the background pipeline (#254) is not in review: its job publishes it.
        if found.status != "processed" or found.ingestion_state is not None:
            raise error(
                409, "version_not_in_review", "Only a version that is in review can be approved."
            )
        rows = repo.chunk_texts(conn, version_id)

    # The model call happens before the transaction opens, so no row stays locked while it runs.
    model, vectors = embed_texts(
        gateway,
        [text for _, text in rows],
        found.classification,
        settings.embed_batch_size,
        settings.embedding_dimensions,
    )

    with engine.begin() as conn:
        current = repo.get_version(conn, version_id, principal, lock=True)
        if current is None:
            raise error(404, "version_not_found", "No such version.")
        if current.status != "processed":
            raise error(
                409, "version_not_in_review", "Only a version that is in review can be approved."
            )
        repo.lock_document(conn, current.document_id)
        superseded = supersede_current(conn, current.document_id)
        repo.store_embeddings(conn, rows, vectors, model)
        repo.set_status(
            conn, version_id, "published", published_at=func.now(), published_by=principal.sub
        )
        out = _version_out(conn, principal, version_id)

    audit_publication(
        sink,
        principal.sub,
        version_id=version_id,
        document_id=found.document_id,
        version_number=found.version_number,
        classification=found.classification,
        chunks=len(rows),
        model=model,
        superseded=superseded,
        via="approve",
    )
    return out


def withdraw_version(
    engine: Engine,
    sink: AuditSink,
    principal: Principal,
    version_id: uuid.UUID,
    curators: tuple[str, ...],
) -> VersionOut:
    """One transaction: the status change and the deletion of the chunks and their embeddings.
    No reader sees the version without its chunks gone, or its chunks without the status.
    A curator may withdraw any version; an instructor only one they uploaded."""
    with engine.begin() as conn:
        found = repo.get_version(conn, version_id, principal, lock=True)
        if found is None:
            raise error(404, "version_not_found", "No such version.")
        is_uploader = found.created_by == principal.sub
        if not principal.roles.intersection(curators) and not is_uploader:
            raise error(403, "role_not_permitted", "Only the uploader or a curator may withdraw.")
        # A version still being processed stops with its job; the worker publishes nothing
        # (#254). A version stored before background ingestion has no job.
        in_progress = found.status in ingest_jobs.IN_PROGRESS and ingest_jobs.stop(conn, version_id)
        if found.status != "published" and not in_progress:
            raise error(409, "version_not_published", "Only a published version can be withdrawn.")
        removed = repo.drop_from_index(conn, version_id)
        repo.set_status(
            conn, version_id, "withdrawn", withdrawn_at=func.now(), withdrawn_by=principal.sub
        )
        out = _version_out(conn, principal, version_id)
    emit_safely(
        sink,
        AuditEvent(
            "version.withdraw",
            principal.sub,
            str(version_id),
            {
                "document_id": str(found.document_id),
                "version_number": found.version_number,
                "classification": found.classification,
                "chunks_removed": removed,
                "by_uploader": is_uploader,
            },
        ),
    )
    return out


class SearchBody(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    document_id: uuid.UUID | None = None

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("the query is empty")
        return value


class PassageOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    version_id: uuid.UUID
    version_number: int
    classification: str
    page: int
    page_start: int | None
    page_end: int | None
    snippet: str
    page_image_url: str
    heading_path: list[str]
    text: str
    score: float
    dense_similarity: float | None
    keyword_match: bool


class SearchResponse(BaseModel):
    query: str
    mode: str
    results: list[PassageOut]


def run_search(
    ro_engine: Engine,
    gateway: Gateway,
    settings: Settings,
    principal: Principal,
    *,
    query: str,
    top_k: int,
    document_id: uuid.UUID | None = None,
) -> tuple[str, list[Passage]]:
    """Embed the query when the gateway lets it, then search. A query the gateway cannot embed
    falls back to keyword search, so a model outage never blocks the lookup."""
    embedding = None
    try:
        embedding = gateway.embed([query], settings.query_classification)
    except GatewayError as exc:
        log.warning("query not embedded, keyword search only: %s", exc)
    with ro_engine.connect() as conn:
        passages = search_passages(
            conn,
            query=query,
            principal=principal,
            top_k=top_k,
            settings=settings,
            query_embedding=embedding,
            document_id=document_id,
        )
    return ("hybrid" if embedding is not None else "keyword"), passages


def build_index_router(curators: tuple[str, ...], uploaders: tuple[str, ...]) -> APIRouter:
    router = APIRouter()

    def curator(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        return require_manager(principal, curators)

    def withdrawer(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        """Whether an instructor uploaded the version is known once it is loaded."""
        return require_manager(principal, uploaders)

    Curator = Annotated[Principal, Depends(curator)]
    Withdrawer = Annotated[Principal, Depends(withdrawer)]

    @router.post("/v1/versions/{version_id}/withdraw", response_model=VersionOut)
    def withdraw(
        version_id: str,
        principal: Withdrawer,
        engine: Annotated[Engine, Depends(get_engine)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        return withdraw_version(engine, sink, principal, parse_version_id(version_id), curators)

    @router.post(
        "/v1/versions/{version_id}/ingestion/retry", status_code=202, response_model=VersionOut
    )
    def retry_ingestion(
        version_id: str,
        principal: Withdrawer,
        engine: Annotated[Engine, Depends(get_engine)],
        kick: Annotated[Callable[[uuid.UUID], None], Depends(ingest_jobs.get_kick)],
    ):
        """Queue a failed ingestion again; it resumes at the stage that failed (#254). Whoever may
        read the version may retry it: a curator, or the instructor who uploaded it. The version
        comes through the access predicate, so one outside the caller's reach is missing."""
        parsed = parse_version_id(version_id)
        with engine.begin() as conn:
            found = repo.get_version(conn, parsed, principal, lock=True)
            if found is None:
                raise error(404, "version_not_found", "No such version.")
            if not principal.roles.intersection(curators) and found.created_by != principal.sub:
                raise error(
                    403, "role_not_permitted", "Only the uploader or a curator may retry this."
                )
            ingest_jobs.retry(conn, parsed)
            out = _version_out(conn, principal, parsed)
        kick(parsed)
        return out

    @router.post("/v1/versions/{version_id}/approve", response_model=VersionOut, deprecated=True)
    def approve(
        version_id: str,
        principal: Curator,
        engine: Annotated[Engine, Depends(get_engine)],
        gateway: Annotated[Gateway, Depends(get_gateway)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
        settings: Annotated[Settings, Depends(get_settings)],
    ):
        return approve_version(
            engine, gateway, sink, settings, principal, parse_version_id(version_id)
        )

    @router.post("/v1/versions/{version_id}/revoke", response_model=VersionOut, deprecated=True)
    def revoke(
        version_id: str,
        principal: Curator,
        engine: Annotated[Engine, Depends(get_engine)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        # A curator holds a curator role, so the uploader rule never applies here.
        return withdraw_version(engine, sink, principal, parse_version_id(version_id), curators)

    @router.post("/v1/search", response_model=SearchResponse)
    def search(
        body: SearchBody,
        principal: Annotated[Principal, Depends(get_principal)],
        ro_engine: Annotated[Engine, Depends(get_ro_engine)],
        gateway: Annotated[Gateway, Depends(get_gateway)],
        settings: Annotated[Settings, Depends(get_settings)],
        ai_switch: Annotated[AiSwitch, Depends(get_ai_switch)],
        engine: Annotated[Engine, Depends(get_engine)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
        _: Annotated[None, Depends(limit_search)],
    ):
        require_ai(ai_switch)
        mode, passages = run_search(
            ro_engine,
            gateway,
            settings,
            principal,
            query=body.query,
            top_k=body.top_k,
            document_id=body.document_id,
        )
        # The count and the normalized terms, with no user ID and no raw query (#247, ANA-03).
        record_search(engine, settings, body.query, len(passages))
        # The audit event names the searcher, the count, and the mode; it holds no query text
        # (SEC-09). The stored terms above hold no user, so neither record gives both.
        emit_safely(
            sink,
            AuditEvent(
                "search.query",
                principal.sub,
                principal.sub,
                {"results": len(passages), "mode": mode},
            ),
        )
        return SearchResponse(
            query=body.query,
            mode=mode,
            results=[PassageOut(**vars(p)) for p in passages],
        )

    return router
