"""SEC-22, SEC-08, ADR-0014: a hosted provider is a labeled, gated, public-data showcase."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from app.config import Settings, get_settings, is_local_host
from app.providers.openai_compatible import OpenAICompatibleProvider
from tests.conftest import SECRET, make_token

HOSTED = {
    "provider": "openai_compatible",
    "base_url": "https://api.mistral.ai/v1",
    "api_key": "test-key",
    "provider_locality": "public_cloud",
    "hosted_showcase": True,
    "external_hosts": "api.mistral.ai",
    "env": "dev",
}
CHAT = {"messages": [{"role": "user", "content": "Sveiki"}]}
REPLY = {
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "Labdien"}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 2},
}


def settings(**overrides) -> Settings:
    return Settings(**{"jwt_secret": SECRET, **HOSTED, **overrides})


def refused(**overrides) -> str:
    with pytest.raises(ValidationError) as caught:
        settings(**overrides)
    return str(caught.value)


@pytest.mark.parametrize(
    ("host", "local"),
    [
        ("localhost", True),
        ("127.0.0.1", True),
        ("10.3.0.2", True),
        ("192.168.1.20", True),
        ("ollama", True),
        ("gpu.mil.internal", True),
        ("api.mistral.ai", False),
        ("8.8.8.8", False),
        (None, False),
    ],
)
def test_which_hosts_count_as_local(host, local):
    assert is_local_host(host) is local


def test_the_showcase_config_is_accepted():
    assert settings().provider_locality == "public_cloud"


def test_a_hosted_provider_needs_the_showcase_flag():
    assert "GATEWAY_HOSTED_SHOWCASE" in refused(hosted_showcase=False)


def test_a_hosted_provider_is_refused_in_prod():
    message = refused(env="prod", jwt_secret="a-private-secret-of-more-than-32-characters")
    assert "prod" in message


def test_a_host_outside_the_allow_list_is_refused():
    assert "GATEWAY_EXTERNAL_HOSTS" in refused(base_url="https://api.us.example.com/v1")


def test_an_empty_allow_list_refuses_every_host():
    assert "GATEWAY_EXTERNAL_HOSTS" in refused(external_hosts="")


def test_a_hosted_provider_needs_an_api_key():
    assert "GATEWAY_API_KEY" in refused(api_key="")


def test_a_local_locality_with_an_external_url_is_refused():
    assert "data would leave the machine" in refused(provider_locality="local")


def test_a_local_locality_with_a_service_name_is_accepted():
    ok = settings(
        provider_locality="local", base_url="http://ollama:11434/v1", hosted_showcase=False
    )
    assert ok.provider_locality == "local"


def test_the_mock_provider_is_exempt_from_url_checks():
    ok = Settings(jwt_secret=SECRET, provider="mock", provider_locality="public_cloud", env="dev")
    assert ok.provider == "mock"


@pytest.fixture
def hosted_client():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=REPLY)

    config = settings()
    main.app.dependency_overrides[get_settings] = lambda: config
    main._provider = OpenAICompatibleProvider(
        base_url=config.base_url,
        api_key=config.api_key,
        timeout_s=5,
        transport=httpx.MockTransport(handler),
    )
    client = TestClient(main.app, headers={"Authorization": f"Bearer {make_token()}"})
    yield client, seen
    main.app.dependency_overrides.clear()
    main._provider = None


def test_hosted_responses_are_labeled(hosted_client):
    client, _ = hosted_client
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 200
    assert response.headers["X-AI-Locality"] == "public_cloud"
    assert response.headers["X-AI-Showcase"] == "true"


def test_hosted_embeddings_are_labeled_too(hosted_client):
    client, _ = hosted_client
    response = client.post(
        "/v1/embeddings", json={"input": "x"}, headers={"X-Data-Classification": "public"}
    )
    assert response.headers["X-AI-Showcase"] == "true"


@pytest.mark.parametrize("classification", ["internal", "restricted", None])
def test_only_public_data_reaches_the_hosted_provider(hosted_client, classification):
    client, seen = hosted_client
    headers = {"X-Data-Classification": classification} if classification else {}
    response = client.post("/v1/chat/completions", json=CHAT, headers=headers)
    assert response.status_code == 403
    assert seen == []  # nothing left the gateway


def test_the_models_endpoint_reports_the_showcase(hosted_client):
    client, _ = hosted_client
    body = client.get("/v1/models").json()
    assert body["showcase"] is True
    assert body["locality"] == "public_cloud"


def test_the_audit_record_marks_a_showcase_call(hosted_client, caplog):
    caplog.set_level("INFO", logger="audit")
    client, _ = hosted_client
    client.post("/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"})
    record = next(json.loads(r.message) for r in caplog.records if r.name == "audit")
    assert record["showcase"] is True
    assert record["locality"] == "public_cloud"
    assert "Sveiki" not in json.dumps(record)


def test_the_local_provider_is_not_labeled_a_showcase(make_client):
    client = make_client()
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.headers["X-AI-Locality"] == "local"
    assert response.headers["X-AI-Showcase"] == "false"
