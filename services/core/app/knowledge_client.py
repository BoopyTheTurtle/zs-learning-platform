"""Core's one door to the knowledge service (ADR-0015, INT-04).

A module links to a knowledge document by id. Core confirms the document and version through
the knowledge contract, with the caller's own bearer token, so knowledge applies the caller's
clearance. Core never reads knowledge's tables. Routes depend on `KnowledgeCatalog`; tests
replace it with a fake and production uses `HttpKnowledgeCatalog`.
"""

from dataclasses import dataclass
from typing import Annotated, Protocol
from uuid import UUID

import httpx
from fastapi import Depends

from app.config import Settings, get_settings

# `published` is the version status in the knowledge contract; `approved` is the value the
# service used before ticket #93 renamed it.
CURRENT_STATUSES = frozenset({"published", "approved"})


@dataclass(frozen=True)
class LinkedVersion:
    document_id: UUID
    version_id: UUID
    page_count: int | None


class UnknownDocument(Exception):
    """No such document, a version that is not the document's, or one that is not current."""


class KnowledgeUnavailable(Exception):
    """Knowledge did not answer, or refused core's request."""


class KnowledgeCatalog(Protocol):
    def resolve(self, token: str, document_id: UUID, version_id: UUID | None) -> LinkedVersion:
        """The version a module may link to. `version_id` None means the current one."""


class HttpKnowledgeCatalog:
    def __init__(self, base_url: str, timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def resolve(self, token: str, document_id: UUID, version_id: UUID | None) -> LinkedVersion:
        try:
            response = httpx.get(
                f"{self._base_url}/v1/documents/{document_id}/versions",
                headers={"Authorization": f"Bearer {token}"},
                timeout=self._timeout_s,
            )
        except httpx.HTTPError as exc:
            raise KnowledgeUnavailable(str(exc)) from exc
        if response.status_code == 404:
            raise UnknownDocument
        if response.status_code != 200:
            raise KnowledgeUnavailable(f"knowledge answered {response.status_code}")
        try:
            versions = response.json()
        except ValueError as exc:
            raise KnowledgeUnavailable("knowledge sent a malformed answer") from exc
        return pick_version(versions, document_id, version_id)


def pick_version(versions: list[dict], document_id: UUID, version_id: UUID | None) -> LinkedVersion:
    """Choose the linked version from a document's version list, newest first."""
    current = [v for v in versions if v.get("status") in CURRENT_STATUSES]
    if version_id is None:
        chosen = current[0] if current else None
    else:
        chosen = next((v for v in current if v.get("id") == str(version_id)), None)
    if chosen is None or chosen.get("document_id") != str(document_id):
        raise UnknownDocument
    return LinkedVersion(document_id, UUID(chosen["id"]), chosen.get("page_count"))


def get_knowledge_catalog(
    settings: Annotated[Settings, Depends(get_settings)],
) -> KnowledgeCatalog:
    return HttpKnowledgeCatalog(settings.knowledge_url, settings.knowledge_timeout_s)
