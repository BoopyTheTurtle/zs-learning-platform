"""ADR-0011, NFR-10: callers get answer text only; reasoning never leaves the gateway."""

import json

import httpx
import pytest

from app import main
from app.answer import NoAnswerText, extract_text, normalize_chat, reasoning_tokens
from app.providers.openai_compatible import OpenAICompatibleProvider

CHAT = {"messages": [{"role": "user", "content": "Sveiki"}]}
SECRET_THOUGHT = "PRIVATE-REASONING-MARKER"
PUBLIC = {"X-Data-Classification": "public"}


def completion(content, finish_reason="stop", **message):
    return {
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content, **message},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": 5,
            "completion_tokens": 40,
            "completion_tokens_details": {"reasoning_tokens": 30},
        },
    }


THINKING_THEN_TEXT = [
    {"type": "thinking", "thinking": [{"type": "text", "text": SECRET_THOUGHT}]},
    {"type": "text", "text": "Žņaugs ir "},
    {"type": "text", "text": "pārsējs asiņošanas apturēšanai."},
]


# ---- the extractor ----------------------------------------------------------------------


def test_a_string_passes_through():
    assert extract_text("Labdien") == "Labdien"


def test_text_parts_are_joined_and_thinking_is_dropped():
    text = extract_text(THINKING_THEN_TEXT)
    assert text == "Žņaugs ir pārsējs asiņošanas apturēšanai."
    assert SECRET_THOUGHT not in text


@pytest.mark.parametrize(
    "content",
    [
        None,
        42,
        {"type": "text", "text": "not in a list"},
        [],
        [{"type": "thinking", "thinking": "x"}],
        [{"type": "text", "text": ["not", "a", "string"]}],
        [{"type": "image_url", "image_url": "x"}],
        [None, 3],
    ],
)
def test_nothing_usable_gives_an_empty_string(content):
    assert extract_text(content) == ""


def test_normalize_makes_content_a_string_and_drops_reasoning_fields():
    result = completion(
        THINKING_THEN_TEXT, reasoning_content=SECRET_THOUGHT, reasoning=SECRET_THOUGHT, thinking="x"
    )
    cleaned = normalize_chat(result)
    message = cleaned["choices"][0]["message"]
    assert message["content"] == "Žņaugs ir pārsējs asiņošanas apturēšanai."
    assert not {"reasoning_content", "reasoning", "thinking"} & set(message)
    assert SECRET_THOUGHT not in json.dumps(cleaned)


def test_normalize_raises_when_the_budget_went_to_reasoning():
    result = completion([{"type": "thinking", "thinking": "..."}], finish_reason="length")
    with pytest.raises(NoAnswerText) as caught:
        normalize_chat(result)
    assert caught.value.finish_reason == "length"


def test_normalize_keeps_a_partial_answer_and_its_finish_reason():
    cleaned = normalize_chat(completion("Žņaugs ir", finish_reason="length"))
    assert cleaned["choices"][0]["finish_reason"] == "length"


def test_reasoning_tokens_are_read_from_usage():
    assert reasoning_tokens(completion("x")) == 30
    assert reasoning_tokens({"usage": {}}) is None
    assert reasoning_tokens({}) is None


# ---- through the gateway ----------------------------------------------------------------


@pytest.fixture
def gateway(make_client):
    seen = []

    def build(reply, **settings):
        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(json.loads(request.content))
            return httpx.Response(200, json=reply)

        client = make_client(**settings)
        main._provider = OpenAICompatibleProvider(
            base_url="http://runtime.local/v1",
            api_key="",
            timeout_s=5,
            transport=httpx.MockTransport(handler),
        )
        return client

    return build, seen


def test_the_response_carries_answer_text_only(gateway):
    build, _ = gateway
    client = build(completion(THINKING_THEN_TEXT, reasoning_content=SECRET_THOUGHT))
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"].startswith("Žņaugs ir")
    assert SECRET_THOUGHT not in response.text


def test_a_budget_used_up_by_reasoning_is_a_clear_502(gateway):
    build, _ = gateway
    client = build(completion([{"type": "thinking", "thinking": "..."}], finish_reason="length"))
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 502
    assert "token budget was used up" in response.json()["detail"]
    assert "reasoning_effort" in response.json()["detail"]


def test_an_empty_answer_without_truncation_is_a_502(gateway):
    build, _ = gateway
    client = build(completion("", finish_reason="stop"))
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 502
    assert response.json()["detail"] == "provider returned no answer text"


def test_the_callers_reasoning_effort_reaches_the_provider(gateway):
    build, seen = gateway
    client = build(completion("Labdien"))
    client.post("/v1/chat/completions", json={**CHAT, "reasoning_effort": "low"}, headers=PUBLIC)
    assert seen[0]["reasoning_effort"] == "low"


def test_the_configured_default_applies_when_the_caller_omits_it(gateway):
    build, seen = gateway
    client = build(completion("Labdien"), reasoning_effort="none")
    client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert seen[0]["reasoning_effort"] == "none"


def test_the_caller_overrides_the_configured_default(gateway):
    build, seen = gateway
    client = build(completion("Labdien"), reasoning_effort="none")
    client.post("/v1/chat/completions", json={**CHAT, "reasoning_effort": "high"}, headers=PUBLIC)
    assert seen[0]["reasoning_effort"] == "high"


def test_no_effort_is_sent_when_none_is_set(gateway):
    build, seen = gateway
    client = build(completion("Labdien"))
    client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert "reasoning_effort" not in seen[0]


def test_an_unknown_effort_is_rejected(gateway):
    build, _ = gateway
    client = build(completion("Labdien"))
    response = client.post(
        "/v1/chat/completions", json={**CHAT, "reasoning_effort": "maximum"}, headers=PUBLIC
    )
    assert response.status_code == 422


def test_the_audit_record_has_reasoning_tokens_and_no_thoughts(gateway, caplog):
    caplog.set_level("INFO", logger="audit")
    build, _ = gateway
    client = build(completion(THINKING_THEN_TEXT, reasoning_content=SECRET_THOUGHT))
    client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    record = next(json.loads(r.message) for r in caplog.records if r.name == "audit")
    assert record["reasoning_tokens"] == 30
    assert record["finish_reason"] == "stop"
    assert SECRET_THOUGHT not in json.dumps(record)


def test_an_empty_effort_variable_means_unset(monkeypatch):
    """Compose passes GATEWAY_REASONING_EFFORT as an empty string when none is configured."""
    from app.config import Settings

    monkeypatch.setenv("GATEWAY_REASONING_EFFORT", "")
    assert Settings(jwt_secret="x" * 40, env="dev").reasoning_effort is None
    monkeypatch.setenv("GATEWAY_REASONING_EFFORT", "low")
    assert Settings(jwt_secret="x" * 40, env="dev").reasoning_effort == "low"
