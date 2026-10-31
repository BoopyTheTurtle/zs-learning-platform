"""PRN-04: the gateway speaks the OpenAI wire format to any local or hosted server."""

import asyncio
import json

import httpx
import pytest

from app import main
from app.providers.openai_compatible import OpenAICompatibleProvider

CHAT = {"messages": [{"role": "user", "content": "Sveiki"}]}
REPLY = {
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "Labdien"}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 2},
}


def provider_with(handler, api_key: str = "") -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        base_url="http://runtime.local/v1/",
        api_key=api_key,
        timeout_s=5,
        transport=httpx.MockTransport(handler),
    )


@pytest.fixture
def seen():
    return []


@pytest.fixture
def client_with_runtime(make_client, seen):
    def factory(handler=None, **overrides):
        def default(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=REPLY)

        client = make_client(**overrides)
        main._provider = provider_with(handler or default)
        return client

    return factory


def test_chat_goes_to_the_configured_server_path():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=REPLY)

    result = asyncio.run(provider_with(handler).chat({"model": "m", "messages": []}))
    assert seen[0].url == "http://runtime.local/v1/chat/completions"
    assert result["usage"]["completion_tokens"] == 2


def test_greedy_chat_sends_top_p_one_unless_the_caller_set_it():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=REPLY)

    provider = provider_with(handler)
    asyncio.run(provider.chat({"model": "m", "messages": [], "temperature": 0}))
    asyncio.run(provider.chat({"model": "m", "messages": [], "temperature": 0, "top_p": 0.5}))
    asyncio.run(provider.chat({"model": "m", "messages": [], "temperature": 0.2}))
    assert bodies[0]["top_p"] == 1
    assert bodies[1]["top_p"] == 0.5
    assert "top_p" not in bodies[2]


def test_embeddings_go_to_the_embeddings_path():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": []})

    asyncio.run(provider_with(handler).embeddings({"model": "m", "input": "x"}))
    assert seen[0].url == "http://runtime.local/v1/embeddings"


def test_api_key_is_sent_as_a_bearer_token():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=REPLY)

    asyncio.run(provider_with(handler, api_key="secret").chat({"model": "m", "messages": []}))
    assert seen[0].headers["authorization"] == "Bearer secret"


def test_no_api_key_means_no_authorization_header(client_with_runtime, seen):
    client = client_with_runtime()
    client.post("/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"})
    assert "authorization" not in seen[0].headers


def test_requests_without_max_tokens_get_the_configured_limit(client_with_runtime, seen):
    client = client_with_runtime(max_tokens_per_request=256)
    client.post("/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"})
    assert json.loads(seen[0].content)["max_tokens"] == 256


def test_a_smaller_requested_max_tokens_is_kept(client_with_runtime, seen):
    client = client_with_runtime(max_tokens_per_request=256)
    client.post(
        "/v1/chat/completions",
        json={**CHAT, "max_tokens": 50},
        headers={"X-Data-Classification": "public"},
    )
    assert json.loads(seen[0].content)["max_tokens"] == 50


def test_the_configured_model_is_used_when_the_caller_names_none(client_with_runtime, seen):
    client = client_with_runtime(chat_model="local-chat")
    client.post("/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"})
    assert json.loads(seen[0].content)["model"] == "local-chat"


def test_a_missing_model_on_the_runtime_becomes_a_502(client_with_runtime):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    client = client_with_runtime(handler)
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "provider error: HTTP 404"


def test_a_slow_runtime_becomes_a_504(client_with_runtime):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client = client_with_runtime(handler)
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 504
    assert "timed out" in response.json()["detail"]


def test_the_runtime_status_code_is_named_in_the_502(client_with_runtime):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    client = client_with_runtime(handler)
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "provider error: HTTP 500"


def test_an_unreachable_runtime_becomes_a_502(client_with_runtime):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host")

    client = client_with_runtime(handler)
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 502
