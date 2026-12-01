"""What publishing a version takes, shared by the upload routes and the deprecated approve call
(ADR-0016, DOC-07, DOC-08): embed the chunks, replace the document's current version, and tell
the audit sink. Nothing here decides who may publish; the routes check the caller first.
"""

import logging
import uuid

from sqlalchemy import Connection, Row

from app import repo
from app.audit import AuditEvent, AuditSink, emit_safely
from app.errors import error
from app.gateway import Gateway, GatewayError, GatewayPolicyError

log = logging.getLogger("knowledge.publication")


class EmbeddingSizeError(GatewayError):
    """The model returned vectors of another size than KNOWLEDGE_EMBEDDING_DIMENSIONS (#253)."""


def embed_batches(
    gateway: Gateway, texts: list[str], classification: str, batch: int, dimensions: int
) -> tuple[str, list[list[float]]]:
    """Embed every text in batches. Returns the model id the gateway reports and the vectors in
    order. One model must serve all batches, and every vector must hold `dimensions` values: a
    vector of another size is refused, never cut or padded. A gateway failure raises
    GatewayError."""
    vectors: list[list[float]] = []
    model = ""
    for start in range(0, len(texts), batch):
        result = gateway.embed(texts[start : start + batch], classification)
        if model and result.model != model:
            raise GatewayError("the embedding model changed in the middle of one version")
        model = result.model
        for vector in result.vectors:
            if len(vector) != dimensions:
                raise EmbeddingSizeError(
                    f"the embedding model {model!r} returned {len(vector)} dimensions;"
                    f" KNOWLEDGE_EMBEDDING_DIMENSIONS is {dimensions}"
                )
        vectors.extend(result.vectors)
    return model, vectors


def embed_texts(
    gateway: Gateway, texts: list[str], classification: str, batch: int, dimensions: int
) -> tuple[str, list[list[float]]]:
    """`embed_batches` for a request: a gateway failure becomes the request's error, so the
    caller stores and publishes nothing."""
    try:
        return embed_batches(gateway, texts, classification, batch, dimensions)
    except GatewayPolicyError as exc:
        raise error(
            422,
            "embedding_policy_refused",
            "The model gateway may not receive a document with this classification.",
        ) from exc
    except GatewayError as exc:
        log.error("embedding failed: %s", exc)
        raise error(
            503, "embedding_unavailable", "The embedding model is unavailable. Try again later."
        ) from exc


def supersede_current(conn: Connection, document_id: uuid.UUID) -> Row | None:
    """Mark the document's published version superseded and drop its chunks and embeddings. The
    caller holds the document's row lock, and publishes the replacement in the same transaction."""
    previous = repo.published_version_of(conn, document_id)
    if previous is not None:
        repo.drop_from_index(conn, previous.id)
        repo.set_status(conn, previous.id, "superseded")
    return previous


def audit_publication(
    sink: AuditSink,
    actor: str,
    *,
    version_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    classification: str,
    chunks: int,
    model: str,
    superseded: Row | None,
    via: str | None = None,
) -> None:
    """`version.upload`, then `version.supersede` when a version was replaced."""
    detail = {
        "document_id": str(document_id),
        "version_number": version_number,
        "classification": classification,
    }
    emit_safely(
        sink,
        AuditEvent(
            "version.upload",
            actor,
            str(version_id),
            {**detail, "chunks": chunks, "embedding_model": model, **({"via": via} if via else {})},
        ),
    )
    if superseded is not None:
        emit_safely(
            sink,
            AuditEvent(
                "version.supersede",
                actor,
                str(superseded.id),
                {
                    **detail,
                    "version_number": superseded.version_number,
                    "superseded_by": str(version_id),
                },
            ),
        )
