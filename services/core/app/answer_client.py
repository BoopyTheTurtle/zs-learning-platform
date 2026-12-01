"""Core asks knowledge for a grounded answer through the knowledge contract only (#229, INT-04).

The request carries the learner's own bearer token, so knowledge applies the learner's clearance,
reports the `ai.answer` audit event, and sends the learner's text only to a local model unless the
asker is a demo account in the hosted showcase (SEC-23, ADR-0014). Core calls no model. Routes
depend on `AnswerSource`; tests replace it with a fake and production uses `HttpAnswerSource`.
"""

from typing import Annotated, Any, Protocol

import httpx
from fastapi import Depends

from app.config import Settings, get_settings
from app.knowledge_client import KnowledgeUnavailable


class AnswerRateLimited(Exception):
    """Knowledge's per-user limit of answers is reached."""

    def __init__(self, retry_after: str | None) -> None:
        super().__init__("rate limited")
        self.retry_after = retry_after


class AnswerSwitchedOff(Exception):
    """Knowledge reports the AI switch off."""


class AnswerSource(Protocol):
    def answer(self, token: str, request: dict[str, Any]) -> dict[str, Any]:
        """knowledge's `AnswerResponse` for `request`. Raises `AnswerRateLimited`,
        `AnswerSwitchedOff`, or `KnowledgeUnavailable`."""


class HttpAnswerSource:
    def __init__(self, base_url: str, timeout_s: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def answer(self, token: str, request: dict[str, Any]) -> dict[str, Any]:
        try:
            response = httpx.post(
                f"{self._base_url}/v1/answer",
                json=request,
                headers={"Authorization": f"Bearer {token}"},
                timeout=self._timeout_s,
            )
        except httpx.HTTPError as exc:
            raise KnowledgeUnavailable(str(exc)) from exc
        if response.status_code == 429:
            raise AnswerRateLimited(response.headers.get("Retry-After"))
        if response.status_code == 503 and _code(response) == "ai_switched_off":
            raise AnswerSwitchedOff
        if response.status_code != 200:
            raise KnowledgeUnavailable(f"knowledge answered {response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise KnowledgeUnavailable("knowledge sent a malformed answer") from exc
        if not isinstance(body, dict) or "status" not in body:
            raise KnowledgeUnavailable("knowledge sent a malformed answer")
        return body


def _code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("code") if isinstance(body, dict) else None


def get_answer_source(settings: Annotated[Settings, Depends(get_settings)]) -> AnswerSource:
    return HttpAnswerSource(settings.knowledge_url, settings.tutor_answer_timeout_s)
