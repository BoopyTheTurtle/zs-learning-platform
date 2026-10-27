"""Gateway behaviour: PRN-04 provider switch, SEC-08 egress policy, SEC-09 audit log."""

import json

from fastapi.testclient import TestClient

from app import main

CHAT = {"messages": [{"role": "user", "content": "Sveiki"}]}


def test_health_is_open():
    assert TestClient(main.app).get("/health").json() == {"status": "ok"}


def test_models_requires_token():
    assert TestClient(main.app).get("/v1/models").status_code == 401


def test_chat_with_mock_provider(make_client):
    client = make_client()
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "[mock] Sveiki"


def test_missing_classification_defaults_to_restricted_and_blocks_public_cloud(make_client):
    client = make_client(provider_locality="public_cloud", hosted_showcase=True)
    assert client.post("/v1/chat/completions", json=CHAT).status_code == 403


def test_public_cloud_accepts_public_data(make_client):
    client = make_client(provider_locality="public_cloud", hosted_showcase=True)
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 200


def test_private_cloud_blocks_restricted(make_client):
    client = make_client(provider_locality="private_cloud", hosted_showcase=True)
    response = client.post(
        "/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "restricted"}
    )
    assert response.status_code == 403


def test_embeddings_shape(make_client):
    client = make_client()
    response = client.post(
        "/v1/embeddings",
        json={"input": ["a", "b"]},
        headers={"X-Data-Classification": "internal"},
    )
    assert [d["index"] for d in response.json()["data"]] == [0, 1]


def test_token_limit(make_client):
    client = make_client(max_tokens_per_request=10)
    response = client.post(
        "/v1/chat/completions",
        json={**CHAT, "max_tokens": 11},
        headers={"X-Data-Classification": "public"},
    )
    assert response.status_code == 429


def test_audit_record_names_model_and_config_version(make_client, caplog):
    caplog.set_level("INFO", logger="audit")
    client = make_client(config_version="cfg-42")
    client.post("/v1/chat/completions", json=CHAT, headers={"X-Data-Classification": "public"})
    record = next(json.loads(r.message) for r in caplog.records if r.name == "audit")
    assert record["config_version"] == "cfg-42"
    assert record["model"] == "chat-default"
    assert record["caller"] == "service:core"
    assert "Sveiki" not in json.dumps(record)  # prompt text is hashed, not logged
