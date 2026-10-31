import json
from typing import Any

import httpx


def _parts_of(content: Any) -> list[Any]:
    """A delta's content as a list of parts: a string becomes one text part."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    return list(content) if isinstance(content, list) else []


def assemble_stream(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Fold OpenAI-style stream chunks into one chat completion.

    Content deltas are strings, or lists of parts on reasoning models. Reasoning fields in a delta
    are dropped here; the gateway never passes them on (ADR-0011).
    """
    choices: dict[int, dict[str, Any]] = {}
    completion: dict[str, Any] = {}
    for event in events:
        for key in ("id", "model", "usage"):
            if event.get(key) is not None:
                completion[key] = event[key]
        for choice in event.get("choices") or []:
            slot = choices.setdefault(
                choice.get("index") or 0, {"parts": [], "finish_reason": None}
            )
            slot["parts"].extend(_parts_of((choice.get("delta") or {}).get("content")))
            if choice.get("finish_reason"):
                slot["finish_reason"] = choice["finish_reason"]
    completion["choices"] = [
        {
            "index": index,
            "message": {"role": "assistant", "content": slot["parts"]},
            "finish_reason": slot["finish_reason"],
        }
        for index, slot in sorted(choices.items())
    ]
    return completion


class OpenAICompatibleProvider:
    """Talks to any server that speaks the OpenAI wire format (Ollama, llama.cpp, vLLM, hosted)."""

    name = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout_s: float,
        transport: httpx.AsyncBaseTransport | None = None,
        stream: bool = True,
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._stream = stream
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport
        )

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self._client.post(path, json=payload)
        response.raise_for_status()
        return response.json()

    async def _post_streaming(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Ask for a stream and fold it into one completion.

        Hosted providers close a connection that sends no bytes for about a minute, and a long
        generation does exactly that when read in one piece. A stream keeps bytes flowing. A server
        that ignores `stream` and answers with plain JSON is read as before.
        """
        async with self._client.stream("POST", path, json={**payload, "stream": True}) as response:
            if response.status_code >= 400:
                await response.aread()
                response.raise_for_status()
            if "text/event-stream" not in response.headers.get("content-type", ""):
                await response.aread()
                return response.json()
            events: list[dict[str, Any]] = []
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError as exc:
                    raise httpx.DecodingError("malformed stream chunk") from exc
                if isinstance(event, dict) and event.get("error"):
                    raise httpx.RemoteProtocolError("the provider's stream ended in an error")
                if isinstance(event, dict):
                    events.append(event)
        return assemble_stream(events)

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("temperature") == 0 and "top_p" not in payload:
            # Some hosted servers answer HTTP 400 to greedy sampling unless top_p is 1.
            payload = {**payload, "top_p": 1}
        if self._stream:
            return await self._post_streaming("/chat/completions", payload)
        return await self._post("/chat/completions", payload)

    async def embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post("/embeddings", payload)
