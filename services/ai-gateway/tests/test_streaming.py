"""The adapter reads long generations as a stream (providers cut a silent connection at ~60 s)
and still returns one normalised completion (ADR-0011: no reasoning leaves the gateway)."""

import asyncio
import json

import httpx
import pytest

from app import main
from app.providers.openai_compatible import OpenAICompatibleProvider, assemble_stream

CHAT = {"messages": [{"role": "user", "content": "Sveiki"}]}
PUBLIC = {"X-Data-Classification": "public"}
SECRET_THOUGHT = "PRIVATE-REASONING-MARKER"


def sse(*events, done=True) -> httpx.Response:
    lines = [f"data: {json.dumps(e)}\n\n" for e in events]
    if done:
        lines.append("data: [DONE]\n\n")
    return httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content="".join(lines).encode()
    )


def delta(content, finish_reason=None, **extra):
    return {
        "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": finish_reason}],
        **extra,
    }


STREAM = [
    delta([{"type": "thinking", "thinking": [{"type": "text", "text": SECRET_THOUGHT}]}]),
    delta([{"type": "text", "text": "Žņaugs ir "}]),
    delta(
        [{"type": "text", "text": "pārsējs."}],
        "stop",
        usage={"prompt_tokens": 5, "completion_tokens": 9},
    ),
]


def provider_with(handler, **kwargs) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        base_url="http://runtime.local/v1/",
        api_key="",
        timeout_s=5,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def test_the_request_asks_for_a_stream_and_the_chunks_become_one_completion():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return sse(*STREAM)

    result = asyncio.run(provider_with(handler).chat({"model": "m", "messages": []}))
    assert seen[0]["stream"] is True
    message = result["choices"][0]["message"]
    assert [p["text"] for p in message["content"] if p["type"] == "text"] == [
        "Žņaugs ir ",
        "pārsējs.",
    ]
    assert result["choices"][0]["finish_reason"] == "stop"
    assert result["usage"]["completion_tokens"] == 9


def test_string_deltas_join_into_the_text():
    events = [delta("Lab"), delta("dien", "stop")]
    result = assemble_stream(events)
    assert "".join(p["text"] for p in result["choices"][0]["message"]["content"]) == "Labdien"


def test_the_gateway_returns_plain_text_and_no_reasoning_from_a_stream(make_client):
    client = make_client()
    main._provider = provider_with(lambda request: sse(*STREAM))
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "Žņaugs ir pārsējs."
    assert SECRET_THOUGHT not in response.text


def test_a_stream_of_only_reasoning_that_hits_the_limit_is_a_502_naming_the_budget(make_client):
    client = make_client()
    thought = [{"type": "thinking", "thinking": [{"type": "text", "text": SECRET_THOUGHT}]}]
    main._provider = provider_with(lambda request: sse(delta(thought, "length")))
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 502
    assert "token budget" in response.json()["detail"]
    assert SECRET_THOUGHT not in response.text


def test_a_server_that_ignores_stream_and_sends_json_is_read_as_before():
    reply = {"choices": [{"index": 0, "message": {"role": "assistant", "content": "Labdien"}}]}
    result = asyncio.run(
        provider_with(lambda request: httpx.Response(200, json=reply)).chat({"model": "m"})
    )
    assert result == reply


def test_streaming_can_be_switched_off():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": []})

    asyncio.run(provider_with(handler, stream=False).chat({"model": "m"}))
    assert "stream" not in seen[0]


def test_a_dropped_stream_becomes_a_502(make_client):
    client = make_client()

    def handler(request):
        raise httpx.RemoteProtocolError("server closed the connection")

    main._provider = provider_with(handler)
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 502
    assert response.json()["detail"] == "provider error: RemoteProtocolError"


def test_an_error_event_inside_the_stream_becomes_a_502(make_client):
    client = make_client()
    main._provider = provider_with(
        lambda request: sse(delta("Lab"), {"error": {"message": "boom"}})
    )
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 502
    assert response.json()["detail"] == "provider error: RemoteProtocolError"


def test_the_providers_reason_for_a_400_reaches_the_502_detail(make_client):
    client = make_client()
    body = {
        "message": "reasoning_effort none is not supported for this model",
        "type": "invalid_request",
    }
    main._provider = provider_with(lambda request: httpx.Response(400, json=body))
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.status_code == 502
    assert response.json()["detail"] == (
        "provider error: HTTP 400: reasoning_effort none is not supported for this model"
    )


def test_a_nested_error_message_is_found_and_long_ones_are_cut(make_client):
    client = make_client()
    body = {"error": {"message": "x" * 500}}
    main._provider = provider_with(lambda request: httpx.Response(422, json=body))
    detail = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC).json()["detail"]
    assert detail == "provider error: HTTP 422: " + "x" * 200


@pytest.mark.parametrize("status", [401, 404, 429, 500])
def test_other_statuses_keep_the_bare_detail(make_client, status):
    client = make_client()
    main._provider = provider_with(
        lambda request: httpx.Response(status, json={"message": "secret"})
    )
    detail = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC).json()["detail"]
    assert detail == f"provider error: HTTP {status}"
