"""Who may call the gateway and which models it serves (#174): SEC-08 and SEC-03 listed services
only, ADR-0013 configured models only, NFR-10 the token ceiling, INT-04 the contract's reasons and
order of checks."""

import json

import pytest

from app.config import Settings
from tests.conftest import make_token

CHAT = {"messages": [{"role": "user", "content": "Sveiki"}]}
PUBLIC = {"X-Data-Classification": "public"}

NO_ROLE = "caller lacks the service role"
NOT_LISTED = "caller is not in GATEWAY_ALLOWED_CALLERS"
NOT_CHAT_MODEL = "model is not the configured chat model (GATEWAY_CHAT_MODEL)"
NOT_EMBEDDING_MODEL = "model is not the configured embedding model (GATEWAY_EMBEDDING_MODEL)"
ABOVE_LIMIT = "max_tokens is above the limit (GATEWAY_MAX_TOKENS_PER_REQUEST)"

ROUTES = [
    ("GET", "/v1/models", None),
    ("POST", "/v1/chat/completions", CHAT),
    ("POST", "/v1/embeddings", {"input": "a"}),
]


def bearer(token: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **extra}


def call(client, method, path, body, token):
    return client.request(method, path, json=body, headers=bearer(token, **PUBLIC))


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
@pytest.mark.parametrize(
    ("sub", "roles"),
    [
        ("user:learner-1", ("learner",)),
        ("user:admin-1", ("admin",)),
        ("service:core", ("ai_service",)),
        ("service:core", ()),
    ],
)
def test_sec08_sec03_a_token_without_the_service_role_gets_403(
    make_client, method, path, body, sub, roles
):
    response = call(make_client(), method, path, body, make_token(sub, roles))
    assert response.status_code == 403
    assert response.json() == {"detail": NO_ROLE}


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
@pytest.mark.parametrize(
    "sub", ["service:eval", "service:Core", "service:core ", "service:cor", "core"]
)
def test_sec08_a_service_absent_from_the_caller_list_gets_403(make_client, method, path, body, sub):
    response = call(make_client(), method, path, body, make_token(sub, ("service",)))
    assert response.status_code == 403
    assert response.json() == {"detail": NOT_LISTED}


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
@pytest.mark.parametrize("sub", ["service:core", "service:knowledge"])
def test_sec08_a_listed_service_gets_200(make_client, method, path, body, sub):
    response = call(make_client(), method, path, body, make_token(sub, ("service",)))
    assert response.status_code == 200


def test_sec08_the_caller_list_is_a_setting(make_client):
    client = make_client(allowed_callers="service:eval, service:knowledge")
    statuses = {
        sub: call(client, "GET", "/v1/models", None, make_token(sub, ("service",))).status_code
        for sub in ("service:eval", "service:knowledge", "service:core")
    }
    assert statuses == {"service:eval": 200, "service:knowledge": 200, "service:core": 403}


def test_sec08_the_caller_list_comes_from_the_environment(monkeypatch):
    assert Settings().allowed_callers == "service:core,service:knowledge"
    monkeypatch.setenv("GATEWAY_ALLOWED_CALLERS", "service:eval")
    assert Settings().caller_list == frozenset({"service:eval"})


def test_sec08_an_empty_caller_list_serves_nobody(make_client):
    client = make_client(allowed_callers="")
    assert client.get("/v1/models").json() == {"detail": NOT_LISTED}


def test_sec08_a_refused_caller_is_logged_with_the_subject_and_no_token(make_client, caplog):
    caplog.set_level("INFO", logger="audit")
    client = make_client()
    learner = make_token("user:learner-1", ("learner",))
    unlisted = make_token("service:eval", ("service",))
    client.post("/v1/chat/completions", json=CHAT, headers=bearer(learner))
    client.post("/v1/embeddings", json={"input": "a"}, headers=bearer(unlisted))
    lines = [r.message for r in caplog.records if r.name == "audit"]
    records = [json.loads(line) for line in lines]
    assert [(r["event"], r["caller"], r["reason"]) for r in records] == [
        ("ai_refusal", "user:learner-1", NO_ROLE),
        ("ai_refusal", "service:eval", NOT_LISTED),
    ]
    assert [r["path"] for r in records] == ["/v1/chat/completions", "/v1/embeddings"]
    logged = "\n".join(lines)
    assert learner not in logged and unlisted not in logged
    assert "Sveiki" not in logged


def test_adr0013_a_chat_for_another_model_gets_400(make_client):
    client = make_client(chat_model="chat-x", embedding_model="embed-x")
    for name in ("local-chat", "embed-x", "Chat-x", ""):
        response = client.post("/v1/chat/completions", json={**CHAT, "model": name}, headers=PUBLIC)
        assert response.status_code == 400
        assert response.json() == {"detail": NOT_CHAT_MODEL}


def test_adr0013_embeddings_for_another_model_get_400(make_client):
    client = make_client(chat_model="chat-x", embedding_model="embed-x")
    for name in ("local-chat", "chat-x", ""):
        response = client.post("/v1/embeddings", json={"input": "a", "model": name})
        assert response.status_code == 400
        assert response.json() == {"detail": NOT_EMBEDDING_MODEL}


@pytest.mark.parametrize("named", [{}, {"model": "chat-x"}])
def test_adr0013_the_configured_chat_model_and_no_model_get_200(make_client, named):
    client = make_client(chat_model="chat-x")
    response = client.post("/v1/chat/completions", json={**CHAT, **named}, headers=PUBLIC)
    assert response.status_code == 200
    assert response.headers["X-AI-Model"] == "chat-x"


@pytest.mark.parametrize("named", [{}, {"model": "embed-x"}])
def test_adr0013_the_configured_embedding_model_and_no_model_get_200(make_client, named):
    client = make_client(embedding_model="embed-x")
    response = client.post("/v1/embeddings", json={"input": "a", **named})
    assert response.status_code == 200
    assert response.headers["X-AI-Model"] == "embed-x"


def test_nfr10_max_tokens_above_the_ceiling_gets_400(make_client):
    client = make_client(max_tokens_per_request=10)
    response = client.post("/v1/chat/completions", json={**CHAT, "max_tokens": 11}, headers=PUBLIC)
    assert response.status_code == 400
    assert response.json() == {"detail": ABOVE_LIMIT}
    at_limit = client.post("/v1/chat/completions", json={**CHAT, "max_tokens": 10}, headers=PUBLIC)
    assert at_limit.status_code == 200


# The order of checks (INT-04): each request below fails every later check too.
HOSTED = {
    "provider_locality": "public_cloud",
    "hosted_showcase": True,
    "max_tokens_per_request": 10,
}
EVERYTHING_WRONG = {**CHAT, "model": "local-chat", "max_tokens": 11}
MALFORMED = {"messages": "none", "model": "local-chat", "max_tokens": 11}


def test_int04_a_bad_token_answers_before_every_other_check(make_client):
    client = make_client(**HOSTED)
    for headers in ({"Authorization": ""}, bearer("not-a-jwt")):
        response = client.post("/v1/chat/completions", json=MALFORMED, headers=headers)
        assert response.status_code == 401


def test_int04_the_role_check_comes_before_the_caller_list(make_client):
    token = make_token("service:eval", ("ai_service",))
    response = make_client().get("/v1/models", headers=bearer(token))
    assert response.json() == {"detail": NO_ROLE}


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/embeddings"])
def test_int04_a_refused_caller_answers_before_the_body_is_checked(make_client, path):
    client = make_client(**HOSTED)
    token = make_token("service:eval", ("service",))
    malformed = client.post(path, json=MALFORMED, headers=bearer(token))
    not_json = client.post(
        path, content=b"{not json", headers=bearer(token, **{"Content-Type": "application/json"})
    )
    for response in (malformed, not_json):
        assert response.status_code == 403
        assert response.json() == {"detail": NOT_LISTED}


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/embeddings"])
def test_int04_a_tokenless_request_with_a_body_that_is_not_json_gets_401(make_client, path):
    response = make_client().post(
        path,
        content=b"{not json",
        headers={"Authorization": "", "Content-Type": "application/json"},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "missing bearer token"}


def test_int04_the_body_shape_answers_before_the_classification(make_client):
    client = make_client(**HOSTED)
    response = client.post("/v1/chat/completions", json=MALFORMED)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


def test_int04_sec08_the_classification_answers_before_the_model(make_client):
    client = make_client(**HOSTED)
    chat = client.post("/v1/chat/completions", json=EVERYTHING_WRONG)
    embeddings = client.post("/v1/embeddings", json={"input": "a", "model": "local-chat"})
    for response in (chat, embeddings):
        assert response.status_code == 403
        assert response.json() == {
            "detail": "classification 'restricted' may not reach a 'public_cloud' provider"
        }


def test_int04_the_model_answers_before_max_tokens(make_client):
    client = make_client(max_tokens_per_request=10)
    response = client.post("/v1/chat/completions", json=EVERYTHING_WRONG, headers=PUBLIC)
    assert response.json() == {"detail": NOT_CHAT_MODEL}


def test_sec08_no_reason_echoes_the_token_subject_prompt_or_model(make_client):
    client = make_client(max_tokens_per_request=10)
    token = make_token("service:probe-7", ("service",))
    refused_caller = client.post("/v1/chat/completions", json=CHAT, headers=bearer(token))
    refused_model = client.post(
        "/v1/chat/completions", json={**CHAT, "model": "local-chat"}, headers=PUBLIC
    )
    refused_limit = client.post(
        "/v1/chat/completions", json={**CHAT, "max_tokens": 11}, headers=PUBLIC
    )
    for response in (refused_caller, refused_model, refused_limit):
        assert response.status_code in (400, 403)
        for secret in (token, "service:probe-7", "Sveiki", "local-chat"):
            assert secret not in response.text
