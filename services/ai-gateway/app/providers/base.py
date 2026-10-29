from typing import Any, Protocol

import httpx


class Provider(Protocol):
    name: str

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Return an OpenAI-shaped chat completion for the payload."""
        ...

    async def embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Return an OpenAI-shaped embeddings response for the payload."""
        ...


REASON_LIMIT = 200


def rejection_reason(response: httpx.Response) -> str | None:
    """The provider's own words for refusing a request (HTTP 400 or 422), kept short.

    It names the setting the provider disliked, for example an unsupported reasoning effort. The
    request body is never echoed back; the text comes from the provider's error field.
    """
    if response.status_code not in (400, 422):
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error", body.get("message")) if isinstance(body, dict) else None
    if isinstance(error, dict):
        error = error.get("message")
    if not isinstance(error, str) or not error.strip():
        return None
    return " ".join(error.split())[:REASON_LIMIT]
