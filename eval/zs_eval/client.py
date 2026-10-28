"""Gateway client. It signs a service token, declares the data public, and never leaves the gateway.

Every model call in the harness goes through the AI gateway (ADR-0004). The harness holds no
provider URL, no provider key, and no model name of its own.
"""

import time
from dataclasses import dataclass, field

import httpx
import jwt

RETRY_DELAYS_S = (2.0, 6.0)
TRANSIENT = (
    "HTTP 429",
    "HTTP 503",
    "provider error: RemoteProtocolError",
    "provider error: ConnectError",
    "provider error: ReadError",
)


def _is_transient(error: str | None) -> bool:
    return bool(error) and any(marker in error for marker in TRANSIENT)


@dataclass
class ChatResult:
    text: str = ""
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int = 0
    model: str | None = None
    locality: str | None = None
    showcase: str | None = None
    error: str | None = None
    raw_usage: dict = field(default_factory=dict)
    retries: int = 0


class Gateway:
    def __init__(
        self,
        url: str,
        secret: str,
        caller: str = "service:eval",
        timeout_s: float = 900.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.url = url.rstrip("/")
        self._secret = secret
        self._caller = caller
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def _headers(self) -> dict[str, str]:
        now = int(time.time())
        token = jwt.encode(
            {"sub": self._caller, "roles": ["ai_service"], "iat": now, "exp": now + 3600},
            self._secret,
            algorithm="HS256",
        )
        # Eval data is synthetic and public (ADR-0008). A hosted provider accepts nothing else.
        return {"Authorization": f"Bearer {token}", "X-Data-Classification": "public"}

    def models(self) -> dict:
        response = self._client.get(f"{self.url}/v1/models", headers=self._headers())
        response.raise_for_status()
        return response.json()

    def chat(self, *args, **kwargs) -> ChatResult:
        """Call the gateway; retry a transient provider fault (dropped connection, 429, 503)."""
        result = self._chat_once(*args, **kwargs)
        for delay in RETRY_DELAYS_S:
            if not _is_transient(result.error):
                break
            time.sleep(delay)
            retries = result.retries + 1
            result = self._chat_once(*args, **kwargs)
            result.retries = retries
        return result

    def _chat_once(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        max_tokens: int = 600,
        temperature: float = 0.0,
        reasoning_effort: str | None = None,
    ) -> ChatResult:
        body: dict = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if model:
            body["model"] = model
        if reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
        started = time.perf_counter()
        try:
            response = self._client.post(
                f"{self.url}/v1/chat/completions", json=body, headers=self._headers()
            )
        except httpx.HTTPError as exc:
            return ChatResult(
                error=f"{type(exc).__name__}: {exc}",
                latency_ms=round((time.perf_counter() - started) * 1000),
            )
        result = ChatResult(
            latency_ms=round((time.perf_counter() - started) * 1000),
            locality=response.headers.get("x-ai-locality"),
            showcase=response.headers.get("x-ai-showcase"),
        )
        if response.status_code != 200:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            result.error = f"HTTP {response.status_code}: {detail}"
            return result
        payload = response.json()
        choice = (payload.get("choices") or [{}])[0]
        result.text = (choice.get("message") or {}).get("content") or ""
        result.finish_reason = choice.get("finish_reason")
        result.model = payload.get("model")
        usage = payload.get("usage") or {}
        result.prompt_tokens = usage.get("prompt_tokens")
        result.completion_tokens = usage.get("completion_tokens")
        result.raw_usage = usage
        return result

    def embed(self, inputs: list[str], model: str | None = None) -> list[list[float]]:
        body: dict = {"input": inputs}
        if model:
            body["model"] = model
        response = self._client.post(
            f"{self.url}/v1/embeddings", json=body, headers=self._headers()
        )
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda d: d["index"])
        return [d["embedding"] for d in data]
