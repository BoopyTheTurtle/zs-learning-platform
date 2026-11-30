"""Core's one door to the ai-gateway (ADR-0004).

Core never names a model or a vendor. The gateway picks the model; core asks it which one it
runs (`GET /v1/models`) and records that name next to what the model wrote. Every call declares
the data classification of its payload, and the gateway refuses what its provider may not
receive. Routes depend on `Gateway`; tests replace it with a fake.
"""

import time
from dataclasses import dataclass
from typing import Annotated, Protocol

import httpx
import jwt
from fastapi import Depends

from app.config import Settings, get_settings


class GatewayError(Exception):
    """The gateway or its model failed, or returned something unusable."""


class GatewayPolicyError(GatewayError):
    """The gateway refused the payload's classification for its provider (HTTP 403)."""


class GatewayCallerError(GatewayError):
    """The gateway refused core as a caller: its role or the gateway's caller list (HTTP 403)."""


@dataclass(frozen=True)
class GatewayInfo:
    """What the gateway runs, from its own configuration."""

    provider: str
    model: str
    locality: str  # local, private_cloud, public_cloud
    showcase: bool


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str | None


class Gateway(Protocol):
    def info(self) -> GatewayInfo: ...

    def chat(
        self,
        messages: list[dict[str, str]],
        classification: str,
        *,
        max_tokens: int,
        reasoning_effort: str | None = None,
        temperature: float = 0.2,
    ) -> Completion: ...


def _detail(response: httpx.Response) -> str:
    """The gateway's own account of a failure (its `detail`), or nothing when it gives none.

    The gateway words it from the provider's status or error field, never from a prompt.
    """
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return ""
    return detail[:300] if isinstance(detail, str) else ""


def _reason(response: httpx.Response) -> str:
    """The detail as the tail of the log line that follows."""
    detail = _detail(response)
    return f": {detail}" if detail else ""


class HttpGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self, classification: str | None) -> dict[str, str]:
        now = int(time.time())
        token = jwt.encode(
            {"sub": "service:core", "roles": ["service"], "iat": now, "exp": now + 300},
            self.settings.jwt_secret,
            algorithm="HS256",
        )
        headers = {"Authorization": f"Bearer {token}"}
        if classification:
            headers["X-Data-Classification"] = classification
        return headers

    def _request(
        self, method: str, path: str, classification: str | None, body: dict | None = None
    ) -> httpx.Response:
        try:
            response = httpx.request(
                method,
                self.settings.gateway_url.rstrip("/") + path,
                json=body,
                headers=self._headers(classification),
                timeout=self.settings.gateway_timeout_s,
            )
        except httpx.HTTPError as exc:
            raise GatewayError(f"gateway unreachable: {type(exc).__name__}") from exc
        if response.status_code == 403:
            # The gateway's two kinds of 403: a caller reason starts with `caller`, a policy
            # reason with `classification` (contracts/ai-gateway.openapi.yaml).
            detail = _detail(response)
            if detail.startswith("caller"):
                raise GatewayCallerError(f"the gateway refused this caller: {detail}")
            raise GatewayPolicyError("the gateway refused this classification")
        if response.status_code >= 400:
            raise GatewayError(f"gateway error: HTTP {response.status_code}{_reason(response)}")
        return response

    def info(self) -> GatewayInfo:
        response = self._request("GET", "/v1/models", None)
        try:
            body = response.json()
            return GatewayInfo(
                provider=str(body["provider"]),
                model=str(body["chat_model"]),
                locality=str(body["locality"]),
                showcase=bool(body["showcase"]),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise GatewayError("the gateway described itself in an unusable way") from exc

    def chat(
        self,
        messages: list[dict[str, str]],
        classification: str,
        *,
        max_tokens: int,
        reasoning_effort: str | None = None,
        temperature: float = 0.2,
    ) -> Completion:
        body: dict = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
        response = self._request("POST", "/v1/chat/completions", classification, body)
        try:
            choice = response.json()["choices"][0]
            text = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise GatewayError("the gateway returned a malformed completion") from exc
        # The gateway always returns a plain string; check anyway, so a list of parts can never
        # reach the validator.
        if not isinstance(text, str):
            raise GatewayError("the gateway returned non-text content")
        return Completion(text=text, finish_reason=finish_reason)


def get_gateway(settings: Annotated[Settings, Depends(get_settings)]) -> Gateway:
    return HttpGateway(settings)
