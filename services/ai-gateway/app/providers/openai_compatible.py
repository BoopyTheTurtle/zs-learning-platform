from typing import Any

import httpx


class OpenAICompatibleProvider:
    """Talks to any server that speaks the OpenAI wire format (Ollama, llama.cpp, vLLM, hosted)."""

    name = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout_s: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport
        )

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self._client.post(path, json=payload)
        response.raise_for_status()
        return response.json()

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post("/chat/completions", payload)

    async def embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post("/embeddings", payload)
