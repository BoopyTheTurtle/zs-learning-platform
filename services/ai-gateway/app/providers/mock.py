import hashlib
from typing import Any

EMBEDDING_DIM = 16


class MockProvider:
    """Deterministic stand-in for tests and offline demos."""

    name = "mock"

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        last_user = next(
            (m["content"] for m in reversed(payload["messages"]) if m["role"] == "user"), ""
        )
        text = f"[mock] {last_user}"
        return {
            "object": "chat.completion",
            "model": payload.get("model", "mock"),
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": sum(len(m["content"]) for m in payload["messages"]) // 4,
                "completion_tokens": len(text) // 4,
            },
        }

    async def embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        inputs = payload["input"]
        inputs = [inputs] if isinstance(inputs, str) else inputs
        data = []
        for index, text in enumerate(inputs):
            digest = hashlib.sha256(text.encode()).digest()
            vector = [b / 255 for b in digest[:EMBEDDING_DIM]]
            data.append({"object": "embedding", "index": index, "embedding": vector})
        return {
            "object": "list",
            "model": payload.get("model", "mock"),
            "data": data,
            "usage": {"prompt_tokens": sum(len(t) for t in inputs) // 4},
        }
