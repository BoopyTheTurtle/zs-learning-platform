"""Approve a version into the index, revoke it, and search it (DOC-07, DOC-08, RAG-01, RAG-03,
RAG-04, AST-01).

Approval is the only door into the index. It embeds the version's chunks through the gateway,
then in one transaction stores the embeddings, marks the version approved, and supersedes the
version it replaces. Search reads through the read-only AI role and the view of approved chunks.
"""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Engine, func

from app import repo
from app.audit import AuditEvent, AuditSink, emit_safely, get_audit_sink
from app.config import Settings, get_settings
from app.db import get_ai_ro_engine, get_rw_engine
from app.gateway import Gateway, GatewayError, GatewayPolicyError, get_gateway
from app.identity import Principal, get_principal
from app.routes_documents import VersionOut, error, require_manager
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


def embed_all(
    gateway: Gateway, rows: list[tuple[uuid.UUID, str]], classification: str, batch: int
) -> tuple[str, list[list[float]]]:
    """Embed every chunk text in batches. Returns the model id the gateway reports and the
    vectors in chunk order. One model must serve all batches."""
    vectors: list[list[float]] = []
    model = ""
    for start in range(0, len(rows), batch):
        result = gateway.embed([text for _, text in rows[start : start + batch]], classification)
        if model and result.model != model:
            raise GatewayError("the embedding model changed in the middle of one version")
        model = result.model
        vectors.extend(result.vectors)
    return model, vectors


def approve_version(
    engine: Engine,
    gateway: Gateway,
    sink: AuditSink,
    settings: Settings,
    principal: Principal,
    version_id: uuid.UUID,
) -> VersionOut:
    with engine.connect() as conn:
        found = repo.get_version(conn, version_id, principal.clearance)
        if found is None:
            raise error(404, "version_not_found", "No such version.")
        if found.status != "in_review":
            raise error(
                409, "version_not_in_review", "Only a version that is in review can be approved."
            )
        rows = repo.chunk_texts(conn, version_id)

    # The model call happens before the transaction opens, so no row stays locked while it runs.
    try:
        model, vectors = embed_all(gateway, rows, found.classification, settings.embed_batch_size)
    except GatewayPolicyError as exc:
        raise error(
            409,
            "embedding_policy_refused",
            "The model gateway may not receive a document with this classification.",
        ) from exc
    except GatewayError as exc:
        log.error("embedding failed for version %s: %s", version_id, exc)
        raise error(
            503, "embedding_unavailable", "The embedding model is unavailable. Try again later."
        ) from exc

    superseded = None
    with engine.begin() as conn:
        current = repo.get_version(conn, version_id, principal.clearance, lock=True)
        if current is None:
            raise error(404, "version_not_found", "No such version.")
        if current.status != "in_review":
            raise error(
                409, "version_not_in_review", "Only a version that is in review can be approved."
            )
        if current.classification != found.classification:
            # The chunks went to the gateway under the old level. Embed again under the new one.
            raise error(
                409,
                "classification_changed",
                "The classification changed while the version was being approved. Approve again.",
            )
        repo.lock_document(conn, current.document_id)
        previous = repo.approved_version_of(conn, current.document_id)
        if previous is not None:
            repo.drop_from_index(conn, previous.id)
            repo.set_status(conn, previous.id, "superseded")
            superseded = previous
        repo.store_embeddings(conn, rows, vectors, model)
        repo.set_status(
            conn, version_id, "approved", approved_at=func.now(), approved_by=principal.sub
        )
        out = VersionOut.model_validate(
            repo.get_version(conn, version_id, principal.clearance), from_attributes=True
        )

    detail = {
        "document_id": str(found.document_id),
        "version_number": found.version_number,
        "classification": found.classification,
    }
    emit_safely(
        sink,
        AuditEvent(
            "version.approve",
            principal.sub,
            str(version_id),
            {**detail, "chunks": len(rows), "embedding_model": model},
        ),
    )
    if superseded is not None:
        emit_safely(
            sink,
            AuditEvent(
                "version.supersede",
                principal.sub,
                str(superseded.id),
                {
                    **detail,
                    "version_number": superseded.version_number,
                    "superseded_by": str(version_id),
                },
            ),
        )
    return out


def revoke_version(
    engine: Engine, sink: AuditSink, principal: Principal, version_id: uuid.UUID
) -> VersionOut:
    """One transaction: the status change and the deletion of the chunks and their embeddings.
    No reader sees the version without its chunks gone, or its chunks without the status."""
    with engine.begin() as conn:
        found = repo.get_version(conn, version_id, principal.clearance, lock=True)
        if found is None:
            raise error(404, "version_not_found", "No such version.")
        if found.status != "approved":
            raise error(409, "version_not_approved", "Only an approved version can be revoked.")
        removed = repo.drop_from_index(conn, version_id)
        repo.set_status(
            conn, version_id, "revoked", revoked_at=func.now(), revoked_by=principal.sub
        )
        out = VersionOut.model_validate(
            repo.get_version(conn, version_id, principal.clearance), from_attributes=True
        )
    emit_safely(
        sink,
        AuditEvent(
            "version.revoke",
            principal.sub,
            str(version_id),
            {
                "document_id": str(found.document_id),
                "version_number": found.version_number,
                "classification": found.classification,
                "chunks_removed": removed,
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
    page_start: int | None
    page_end: int | None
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
            clearance=principal.clearance,
            top_k=top_k,
            settings=settings,
            query_embedding=embedding,
            document_id=document_id,
        )
    return ("hybrid" if embedding is not None else "keyword"), passages


def build_index_router(curators: tuple[str, ...]) -> APIRouter:
    router = APIRouter()

    def curator(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        return require_manager(principal, curators)

    Curator = Annotated[Principal, Depends(curator)]

    @router.post("/v1/versions/{version_id}/approve", response_model=VersionOut)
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

    @router.post("/v1/versions/{version_id}/revoke", response_model=VersionOut)
    def revoke(
        version_id: str,
        principal: Curator,
        engine: Annotated[Engine, Depends(get_engine)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        return revoke_version(engine, sink, principal, parse_version_id(version_id))

    @router.post("/v1/search", response_model=SearchResponse)
    def search(
        body: SearchBody,
        principal: Annotated[Principal, Depends(get_principal)],
        ro_engine: Annotated[Engine, Depends(get_ro_engine)],
        gateway: Annotated[Gateway, Depends(get_gateway)],
        settings: Annotated[Settings, Depends(get_settings)],
    ):
        mode, passages = run_search(
            ro_engine,
            gateway,
            settings,
            principal,
            query=body.query,
            top_k=body.top_k,
            document_id=body.document_id,
        )
        return SearchResponse(
            query=body.query,
            mode=mode,
            results=[PassageOut(**vars(p)) for p in passages],
        )

    return router
