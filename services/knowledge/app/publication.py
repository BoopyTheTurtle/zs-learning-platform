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


def embed_texts(
    gateway: Gateway, texts: list[str], classification: str, batch: int
) -> tuple[str, list[list[float]]]:
    """Embed every chunk text in batches. Returns the model id the gateway reports and the
    vectors in chunk order. One model must serve all batches. A gateway failure becomes the
    request's error, so the caller stores and publishes nothing."""
    vectors: list[list[float]] = []
    model = ""
    try:
        for start in range(0, len(texts), batch):
            result = gateway.embed(texts[start : start + batch], classification)
            if model and result.model != model:
                raise GatewayError("the embedding model changed in the middle of one version")
            model = result.model
            vectors.extend(result.vectors)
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
    return model, vectors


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
    ocr_engine: str | None = None,
) -> None:
    """`version.upload`, then `version.supersede` when a version was replaced. An upload whose
    text came from OCR names the engine, so the log shows which published text no person typed."""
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
            {
                **detail,
                "chunks": chunks,
                "embedding_model": model,
                **({"via": via} if via else {}),
                **({"ocr_engine": ocr_engine} if ocr_engine else {}),
            },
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
