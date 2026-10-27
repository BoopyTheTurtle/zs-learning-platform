from typing import Literal

from pydantic import BaseModel


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage]
    temperature: float | None = None
    max_tokens: int | None = None
    reasoning_effort: Literal["none", "low", "medium", "high"] | None = None


class EmbeddingRequest(BaseModel):
    model: str | None = None
    input: str | list[str]
