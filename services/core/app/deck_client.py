"""The text of a module's deck, read through the knowledge contract (ADR-0015).

Core reads `GET /v1/versions/{id}` for the classification and `GET /v1/versions/{id}/chunks` for
the extracted text, with the caller's own bearer token, so knowledge applies the caller's rights.
Every chunk carries the pages it covers. Core never reads knowledge's tables. Routes depend on
`DeckSource`; tests replace it with a fake.
"""

from dataclasses import dataclass
from typing import Annotated, Protocol
from uuid import UUID

import httpx
from fastapi import Depends

from app.config import Settings, get_settings
from app.knowledge_client import KnowledgeUnavailable, UnknownDocument

CHUNK_PAGE_SIZE = 200


class DeckForbidden(Exception):
    """Knowledge refused the caller the deck text. Since #341 an instructor reads a published
    version they reach; an unpublished one stays with its uploader and the curators."""


@dataclass(frozen=True)
class DeckChunk:
    page_start: int
    page_end: int
    text: str


@dataclass(frozen=True)
class Deck:
    classification: str
    chunks: list[DeckChunk]

    @property
    def last_page(self) -> int:
        return max((c.page_end for c in self.chunks), default=0)

    def page_text(self, page: int) -> str:
        """The text of every chunk that covers `page`, in order."""
        return "\n".join(c.text for c in self.chunks if c.page_start <= page <= c.page_end)


class DeckSource(Protocol):
    def read(self, token: str, version_id: UUID) -> Deck:
        """The deck of a version. Raises UnknownDocument, DeckForbidden, KnowledgeUnavailable."""


class HttpDeckSource:
    def __init__(self, base_url: str, timeout_s: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def _get(self, token: str, path: str, params: dict | None = None):
        try:
            response = httpx.get(
                self._base_url + path,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=self._timeout_s,
            )
        except httpx.HTTPError as exc:
            raise KnowledgeUnavailable(str(exc)) from exc
        if response.status_code == 404:
            raise UnknownDocument
        if response.status_code == 403:
            raise DeckForbidden
        if response.status_code != 200:
            raise KnowledgeUnavailable(f"knowledge answered {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise KnowledgeUnavailable("knowledge sent a malformed answer") from exc

    def read(self, token: str, version_id: UUID) -> Deck:
        detail = self._get(token, f"/v1/versions/{version_id}")
        chunks: list[DeckChunk] = []
        after: int | None = None
        try:
            classification = str(detail["classification"])
            while True:
                params = {"limit": CHUNK_PAGE_SIZE, **({} if after is None else {"after": after})}
                body = self._get(token, f"/v1/versions/{version_id}/chunks", params)
                for item in body["items"]:
                    start, end = item["page_start"], item["page_end"]
                    if start is None:
                        continue  # text that no page holds cannot be cited
                    chunks.append(DeckChunk(start, end if end is not None else start, item["text"]))
                after = body["next_after"]
                if after is None:
                    return Deck(classification, chunks)
        except (KeyError, TypeError) as exc:
            raise KnowledgeUnavailable("knowledge sent a malformed answer") from exc


def get_deck_source(settings: Annotated[Settings, Depends(get_settings)]) -> DeckSource:
    return HttpDeckSource(settings.knowledge_url, settings.knowledge_timeout_s)
