"""Core reads the text of a source page through the knowledge contract only (INT-04, ADR-0015).

The request carries the learner's own bearer token, so knowledge applies the learner's clearance:
a page the learner could not open gives core nothing to grade against. Routes depend on
`PageTexts`; tests replace it with a fake and production uses `HttpPageTexts`.
"""

from typing import Annotated, Protocol
from uuid import UUID

import httpx
from fastapi import Depends

from app.config import Settings, get_settings
from app.knowledge_client import KnowledgeUnavailable


class PageTexts(Protocol):
    def page_text(self, token: str, version_id: UUID, page: int) -> str:
        """The extracted text of one page. Raises KnowledgeUnavailable when it cannot be read."""


class HttpPageTexts:
    def __init__(self, base_url: str, timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def page_text(self, token: str, version_id: UUID, page: int) -> str:
        try:
            response = httpx.get(
                f"{self._base_url}/v1/versions/{version_id}/pages/{page}/text",
                headers={"Authorization": f"Bearer {token}"},
                timeout=self._timeout_s,
            )
        except httpx.HTTPError as exc:
            raise KnowledgeUnavailable(str(exc)) from exc
        if response.status_code != 200:
            raise KnowledgeUnavailable(f"knowledge answered {response.status_code}")
        try:
            text = response.json()["text"]
        except (ValueError, KeyError, TypeError) as exc:
            raise KnowledgeUnavailable("knowledge sent a malformed answer") from exc
        if not isinstance(text, str):
            raise KnowledgeUnavailable("knowledge sent a malformed answer")
        return text


def get_page_texts(settings: Annotated[Settings, Depends(get_settings)]) -> PageTexts:
    return HttpPageTexts(settings.knowledge_url, settings.knowledge_timeout_s)
