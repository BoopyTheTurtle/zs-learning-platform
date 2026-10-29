"""Core's one door to the ai-gateway (ADR-0004, SEC-23).

Core never names a model or a vendor. The gateway picks the model; core records what the gateway
reports. Every call declares the data classification of its payload, and the gateway refuses what
its provider may not receive. Nothing here logs a message: a learner's answer is in it.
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


@dataclass(frozen=True)
class GatewayInfo:
    """Who answers: read from the gateway's `/v1/models`, never from core's configuration."""

    provider: str
    locality: str  # local, private_cloud, public_cloud
    showcase: bool
    model: str
    config_version: str


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    showcase: bool  # a hosted model answered, under the labeled showcase exception


class Gateway(Protocol):
    def info(self) -> GatewayInfo: ...

    def chat(
        self, messages: list[dict[str, str]], classification: str, *, max_tokens: int
    ) -> Completion: ...


class HttpGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self, classification: str | None = None) -> dict[str, str]:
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

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = httpx.request(
                method,
                self.settings.gateway_url.rstrip("/") + path,
                timeout=self.settings.gateway_timeout_s,
                **kwargs,
            )
        except httpx.HTTPError as exc:
            raise GatewayError(f"gateway unreachable: {type(exc).__name__}") from exc
        if response.status_code == 403:
            raise GatewayPolicyError("the gateway refused this classification")
        if response.status_code >= 400:
            raise GatewayError(f"gateway error: HTTP {response.status_code}")
        return response

    def info(self) -> GatewayInfo:
        response = self._request("GET", "/v1/models", headers=self._headers())
        try:
            body = response.json()
            return GatewayInfo(
                provider=str(body["provider"]),
                locality=str(body["locality"]),
                showcase=bool(body["showcase"]),
                model=str(body["chat_model"]),
                config_version=str(body["config_version"]),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise GatewayError("the gateway returned a malformed description") from exc

    def chat(
        self, messages: list[dict[str, str]], classification: str, *, max_tokens: int
    ) -> Completion:
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0}
        response = self._request(
            "POST", "/v1/chat/completions", json=body, headers=self._headers(classification)
        )
        try:
            payload = response.json()
            text = payload["choices"][0]["message"]["content"]
            model = str(payload["model"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise GatewayError("the gateway returned a malformed completion") from exc
        # The gateway always returns a plain string (it drops reasoning parts); check anyway,
        # so a list of parts can never reach the validator.
        if not isinstance(text, str):
            raise GatewayError("the gateway returned non-text content")
        return Completion(
            text=text,
            model=model,
            showcase=response.headers.get("X-AI-Showcase", "false") == "true",
        )


def get_gateway(settings: Annotated[Settings, Depends(get_settings)]) -> Gateway:
    return HttpGateway(settings)
