"""Normalize chat completions so callers get answer text only, never the model's reasoning.

Reasoning models return `message.content` as a list of parts (`thinking`, then `text`), and some
servers add a `reasoning_content` field. Callers must not see, store, or log that reasoning
(ADR-0011: approved content decides; the model's private notes do not). The gateway is the only
door to a model, so it does the cleaning once for every caller.
"""

from typing import Any

# Message fields that carry reasoning on various providers.
REASONING_FIELDS = ("reasoning", "reasoning_content", "thinking")


class NoAnswerText(Exception):
    """The provider returned no usable answer text."""

    def __init__(self, finish_reason: str | None) -> None:
        super().__init__(finish_reason or "unknown")
        self.finish_reason = finish_reason


def extract_text(content: Any) -> str:
    """Join the plain `text` parts of a message; accept a string or a list of parts.

    Parts of any other type (thinking, reasoning, images) are dropped. A `text` part whose text
    is not a string is dropped too.
    """
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    pieces: list[str] = []
    for part in content:
        if isinstance(part, str):
            pieces.append(part)
        elif isinstance(part, dict) and part.get("type") == "text":
            text = part.get("text")
            if isinstance(text, str):
                pieces.append(text)
    return "".join(pieces)


def normalize_chat(result: dict[str, Any]) -> dict[str, Any]:
    """Make every choice's content a plain string and drop reasoning fields.

    Raises NoAnswerText when no choice holds any answer text, for example when the whole token
    budget went to reasoning.
    """
    choices = result.get("choices") or []
    has_text = False
    finish_reason = None
    for choice in choices:
        message = choice.get("message")
        if not isinstance(message, dict):
            continue
        text = extract_text(message.get("content"))
        message["content"] = text
        for field in REASONING_FIELDS:
            message.pop(field, None)
        has_text = has_text or bool(text.strip())
        finish_reason = finish_reason or choice.get("finish_reason")
    if not has_text:
        raise NoAnswerText(finish_reason)
    return result


def reasoning_tokens(result: dict[str, Any]) -> int | None:
    """Tokens the model spent on reasoning, if the provider reports them."""
    details = (result.get("usage") or {}).get("completion_tokens_details") or {}
    value = details.get("reasoning_tokens")
    return value if isinstance(value, int) else None
