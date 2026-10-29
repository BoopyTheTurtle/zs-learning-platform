"""Fakes for the AI grading tests: a gateway and a page-text source that touch no network."""

import json
from pathlib import Path
from uuid import UUID

from app.gateway_client import Completion, GatewayError, GatewayInfo, GatewayPolicyError
from app.knowledge_client import KnowledgeUnavailable

CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "ai_grading_cases.json").read_text(encoding="utf-8")
)
PAGE, PAGE_TEXT = CASES["page"], CASES["page_text"]


def case(name: str) -> dict:
    return next(c for c in CASES["cases"] if c["name"] == name)


def reply(name: str) -> str:
    return json.dumps(case(name)["model_reply"], ensure_ascii=False)


LOCAL = GatewayInfo("openai_compatible", "local", False, "local-model", "cfg-1")
HOSTED = GatewayInfo("openai_compatible", "public_cloud", True, "hosted-model", "cfg-2")


class FakeGateway:
    """Answers `text` to every chat call and records what core sent."""

    def __init__(self, text: str = "", info: GatewayInfo = LOCAL) -> None:
        self.text, self._info = text, info
        self.fail: type[GatewayError] | None = None
        self.calls: list[tuple[list[dict[str, str]], str]] = []

    def info(self) -> GatewayInfo:
        return self._info

    def chat(self, messages, classification, *, max_tokens) -> Completion:
        self.calls.append((messages, classification))
        if self.fail:
            raise self.fail("down")
        showcase = self._info.showcase
        return Completion(text=self.text, model=self._info.model, showcase=showcase)


class FakePages:
    def __init__(self, text: str = PAGE_TEXT) -> None:
        self.text, self.unavailable = text, False
        self.calls: list[tuple[str, UUID, int]] = []

    def page_text(self, token: str, version_id: UUID, page: int) -> str:
        self.calls.append((token, version_id, page))
        if self.unavailable:
            raise KnowledgeUnavailable("down")
        return self.text


__all__ = ["FakeGateway", "FakePages", "GatewayPolicyError", "HOSTED", "LOCAL", "case", "reply"]
