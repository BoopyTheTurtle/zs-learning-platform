from typing import Any, Protocol


class Provider(Protocol):
    name: str

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Return an OpenAI-shaped chat completion for the payload."""
        ...

    async def embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Return an OpenAI-shaped embeddings response for the payload."""
        ...
