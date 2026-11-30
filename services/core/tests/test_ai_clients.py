"""INT-04, ADR-0004: core reaches the deck through knowledge and the model through the gateway."""

import httpx
import jwt
import pytest

from app.config import Settings
from app.deck_client import DeckForbidden, HttpDeckSource
from app.gateway_client import (
    GatewayCallerError,
    GatewayError,
    GatewayPolicyError,
    HttpGateway,
)
from app.knowledge_client import KnowledgeUnavailable, UnknownDocument
from tests.conftest import SECRET
from tests.courses_helpers import CURRENT_VERSION

DETAIL = {"classification": "internal"}


def chunk(ordinal, start, end, text="Teksts."):
    return {"ordinal": ordinal, "page_start": start, "page_end": end, "text": text}


def serving(monkeypatch, routes, calls=None):
    """Answer GET and request calls by path; `routes` maps a path to (status, payload)."""

    def respond(method, url, **kwargs):
        path = url.split("//", 1)[1].split("/", 1)[1]
        if calls is not None:
            calls.append((method, "/" + path, kwargs))
        status, payload = routes["/" + path]
        return httpx.Response(status, json=payload, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "get", lambda url, **kw: respond("GET", url, **kw))
    monkeypatch.setattr(httpx, "request", lambda method, url, **kw: respond(method, url, **kw))


def test_int04_the_deck_is_read_page_by_page_with_the_callers_token(monkeypatch):
    calls = []
    base = f"/v1/versions/{CURRENT_VERSION}"
    pages = [
        {"items": [chunk(0, 1, 1, "Viens."), chunk(1, None, None)], "total": 3, "next_after": 1},
        {"items": [chunk(2, 2, 3, "Divi.")], "total": 3, "next_after": None},
    ]
    answers = iter(pages)

    def respond(url, **kwargs):
        path = url.split("//", 1)[1].split("/", 1)[1]
        calls.append(("/" + path, kwargs["params"], kwargs["headers"]))
        if path.endswith("/chunks"):
            return httpx.Response(200, json=next(answers), request=httpx.Request("GET", url))
        return httpx.Response(200, json=DETAIL, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", respond)
    deck = HttpDeckSource("http://knowledge:8002/", 2.0).read("tok", CURRENT_VERSION)
    assert deck.classification == "internal"
    assert [(c.page_start, c.page_end, c.text) for c in deck.chunks] == [
        (1, 1, "Viens."),
        (2, 3, "Divi."),
    ]
    assert deck.page_text(3) == "Divi." and deck.last_page == 3
    assert [(c[0], c[1]) for c in calls] == [
        (base, None),
        (f"{base}/chunks", {"limit": 200}),
        (f"{base}/chunks", {"limit": 200, "after": 1}),
    ]
    assert {c[2]["Authorization"] for c in calls} == {"Bearer tok"}


@pytest.mark.parametrize(
    "status, error",
    [(404, UnknownDocument), (403, DeckForbidden), (500, KnowledgeUnavailable)],
)
def test_int04_a_refusal_from_knowledge_is_named(monkeypatch, status, error):
    serving(monkeypatch, {f"/v1/versions/{CURRENT_VERSION}": (status, {})})
    with pytest.raises(error):
        HttpDeckSource("http://knowledge:8002", 2.0).read("tok", CURRENT_VERSION)


def test_int04_a_malformed_chunk_page_is_unavailable(monkeypatch):
    base = f"/v1/versions/{CURRENT_VERSION}"
    routes = {
        base: (200, DETAIL),
        f"{base}/chunks": (200, {"items": [{"x": 1}], "next_after": None}),
    }
    serving(monkeypatch, routes)
    with pytest.raises(KnowledgeUnavailable):
        HttpDeckSource("http://knowledge:8002", 2.0).read("tok", CURRENT_VERSION)


def gateway():
    return HttpGateway(Settings(jwt_secret=SECRET, gateway_url="http://gw:8003/"))


def test_adr0004_the_gateway_names_its_own_model(monkeypatch):
    models = {
        "provider": "p",
        "chat_model": "m",
        "locality": "local",
        "showcase": False,
        "embedding_model": "e",
    }
    calls = []
    serving(monkeypatch, {"/v1/models": (200, models)}, calls)
    info = gateway().info()
    assert (info.provider, info.model, info.locality, info.showcase) == ("p", "m", "local", False)
    assert calls[0][1] == "/v1/models"


def test_adr0004_a_chat_declares_the_classification_and_sends_no_model(monkeypatch):
    calls = []
    body = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
    serving(monkeypatch, {"/v1/chat/completions": (200, body)}, calls)
    completion = gateway().chat([{"role": "user", "content": "x"}], "public", max_tokens=99)
    assert (completion.text, completion.finish_reason) == ("{}", "stop")
    (method, _, kwargs) = calls[0]
    assert method == "POST" and "model" not in kwargs["json"] and kwargs["json"]["max_tokens"] == 99
    headers = kwargs["headers"]
    assert headers["X-Data-Classification"] == "public"
    claims = jwt.decode(headers["Authorization"].split()[1], SECRET, algorithms=["HS256"])
    assert claims["sub"] == "service:core" and claims["roles"] == ["service"]


@pytest.mark.parametrize(
    "status, payload, error",
    [
        (403, {}, GatewayPolicyError),
        (502, {}, GatewayError),
        (200, {"choices": []}, GatewayError),
        (200, {"choices": [{"message": {"content": ["parts"]}}]}, GatewayError),
    ],
)
def test_adr0004_a_failed_or_odd_chat_is_a_gateway_error(monkeypatch, status, payload, error):
    serving(monkeypatch, {"/v1/chat/completions": (status, payload)})
    with pytest.raises(error):
        gateway().chat([], "public", max_tokens=9)


CLASSIFICATION_REFUSED = "classification 'restricted' may not reach a 'public_cloud' provider"


@pytest.mark.parametrize(
    "detail", ["caller lacks the service role", "caller is not in GATEWAY_ALLOWED_CALLERS"]
)
def test_sec08_a_refused_caller_is_told_from_a_refused_classification(monkeypatch, detail):
    routes = {
        "/v1/chat/completions": (403, {"detail": detail}),
        "/v1/models": (403, {"detail": detail}),
    }
    serving(monkeypatch, routes)
    for use in (lambda: gateway().chat([], "public", max_tokens=9), lambda: gateway().info()):
        with pytest.raises(GatewayCallerError) as caught:
            use()
        assert not isinstance(caught.value, GatewayPolicyError)
        assert str(caught.value) == f"the gateway refused this caller: {detail}"


@pytest.mark.parametrize(
    "payload", [{"detail": CLASSIFICATION_REFUSED}, {}, {"detail": ["caller"]}]
)
def test_sec08_any_other_403_stays_a_refused_classification(monkeypatch, payload):
    serving(monkeypatch, {"/v1/chat/completions": (403, payload)})
    with pytest.raises(GatewayPolicyError):
        gateway().chat([], "restricted", max_tokens=9)


def test_adr0004_the_gateways_reason_is_in_the_error_text(monkeypatch):
    detail = "provider error: HTTP 400: reasoning_effort none is not supported for this model"
    serving(monkeypatch, {"/v1/chat/completions": (502, {"detail": detail})})
    with pytest.raises(GatewayError) as caught:
        gateway().chat([], "public", max_tokens=9)
    assert str(caught.value) == f"gateway error: HTTP 502: {detail}"


def test_adr0004_a_reasonless_failure_keeps_the_bare_text(monkeypatch):
    serving(monkeypatch, {"/v1/chat/completions": (502, {})})
    with pytest.raises(GatewayError) as caught:
        gateway().chat([], "public", max_tokens=9)
    assert str(caught.value) == "gateway error: HTTP 502"


def test_adr0004_an_unreachable_gateway_is_a_gateway_error(monkeypatch):
    def refuse(*args, **kwargs):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(httpx, "request", refuse)
    with pytest.raises(GatewayError):
        gateway().info()
