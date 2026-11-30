"""The only way knowledge reaches a model: HTTP calls to the ai-gateway (ADR-0004).

Knowledge never names a model or a vendor. The gateway picks the model; the service records the
model id the gateway reports. Every call declares the data classification of its payload, and the
gateway refuses what its provider may not receive.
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
    """The gateway refused knowledge as a caller: its role or the caller list (HTTP 403)."""


def _detail(response: httpx.Response) -> str:
    """The gateway's own reason for a refusal (its `detail`), or nothing when it gives none."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return ""
    return detail[:300] if isinstance(detail, str) else ""


@dataclass(frozen=True)
class Embeddings:
    model: str
    vectors: list[list[float]]


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str | None
    locality: str  # local, private_cloud, public_cloud
    showcase: bool
    model: str | None = None  # X-AI-Model: the model that answered (SEC-10)
    model_version: str | None = None  # X-AI-Model-Version: the gateway's configuration version


class Gateway(Protocol):
    def embed(self, texts: list[str], classification: str) -> Embeddings: ...

    def chat(
        self,
        messages: list[dict[str, str]],
        classification: str,
        *,
        max_tokens: int,
        reasoning_effort: str | None = None,
        temperature: float = 0.0,
    ) -> Completion: ...


class HttpGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self, classification: str) -> dict[str, str]:
        now = int(time.time())
        token = jwt.encode(
            {"sub": "service:knowledge", "roles": ["service"], "iat": now, "exp": now + 300},
            self.settings.jwt_secret,
            algorithm="HS256",
        )
        return {"Authorization": f"Bearer {token}", "X-Data-Classification": classification}

    def _post(self, path: str, body: dict, classification: str) -> httpx.Response:
        try:
            response = httpx.post(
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
            raise GatewayError(f"gateway error: HTTP {response.status_code}")
        return response

    def embed(self, texts: list[str], classification: str) -> Embeddings:
        response = self._post("/v1/embeddings", {"input": texts}, classification)
        try:
            payload = response.json()
            rows = sorted(payload["data"], key=lambda row: row["index"])
            vectors = [[float(x) for x in row["embedding"]] for row in rows]
            model = str(payload["model"])
        except (ValueError, KeyError, TypeError) as exc:
            raise GatewayError("the gateway returned malformed embeddings") from exc
        if len(vectors) != len(texts) or not all(vectors) or len({len(v) for v in vectors}) != 1:
            raise GatewayError("the gateway returned the wrong number of embeddings")
        return Embeddings(model=model, vectors=vectors)

    def chat(
        self,
        messages: list[dict[str, str]],
        classification: str,
        *,
        max_tokens: int,
        reasoning_effort: str | None = None,
        temperature: float = 0.0,
    ) -> Completion:
        body: dict = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
        response = self._post("/v1/chat/completions", body, classification)
        try:
            choice = response.json()["choices"][0]
            text = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise GatewayError("the gateway returned a malformed completion") from exc
        # The gateway always returns a plain string (it drops reasoning parts); check anyway, so
        # a list of parts can never reach the validator or a log.
        if not isinstance(text, str):
            raise GatewayError("the gateway returned non-text content")
        return Completion(
            text=text,
            finish_reason=finish_reason,
            locality=response.headers.get("X-AI-Locality", "local"),
            showcase=response.headers.get("X-AI-Showcase", "false") == "true",
            model=response.headers.get("X-AI-Model"),
            model_version=response.headers.get("X-AI-Model-Version"),
        )


def get_gateway(settings: Annotated[Settings, Depends(get_settings)]) -> Gateway:
    return HttpGateway(settings)
