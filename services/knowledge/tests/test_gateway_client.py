"""ADR-0004, ADR-0014, SEC-23: the gateway client signs as a service, declares the classification
of every payload, passes the token budget and reasoning effort, and never accepts reasoning."""

import httpx
import jwt
import pytest

from app.config import Settings
from app.gateway import GatewayCallerError, GatewayError, GatewayPolicyError, HttpGateway
from tests.conftest import SECRET


class Recorder:
    def __init__(self, status=200, payload=None, headers=None, error=None):
        self.calls = []
        self.status, self.payload, self.headers, self.error = status, payload, headers, error

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return httpx.Response(
            self.status,
            json=self.payload,
            headers=self.headers or {},
            request=httpx.Request("POST", url),
        )


@pytest.fixture
def gateway():
    return HttpGateway(Settings(jwt_secret=SECRET, gateway_url="http://gw:8003"))


def chat_payload(content, finish="stop"):
    return {
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}]
    }


def test_adr0004_embeddings_carry_the_classification_and_a_service_token(gateway, monkeypatch):
    rec = Recorder(
        payload={
            "model": "m1",
            "data": [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]}],
        }
    )
    monkeypatch.setattr(httpx, "post", rec)
    result = gateway.embed(["a", "b"], "internal")
    assert result.model == "m1" and result.vectors == [[1.0, 0.0], [0.0, 1.0]]
    url, kwargs = rec.calls[0]
    assert url == "http://gw:8003/v1/embeddings"
    assert kwargs["headers"]["X-Data-Classification"] == "internal"
    claims = jwt.decode(kwargs["headers"]["Authorization"].split()[1], SECRET, algorithms=["HS256"])
    assert claims["sub"] == "service:knowledge"


def test_adr0004_a_wrong_number_of_embeddings_is_an_error(gateway, monkeypatch):
    monkeypatch.setattr(
        httpx, "post", Recorder(payload={"model": "m", "data": [{"index": 0, "embedding": [1.0]}]})
    )
    with pytest.raises(GatewayError):
        gateway.embed(["a", "b"], "public")


def test_adr0011_chat_passes_the_budget_and_effort_and_reads_the_label(gateway, monkeypatch):
    rec = Recorder(
        payload=chat_payload("[1] «x»"),
        headers={"X-AI-Locality": "public_cloud", "X-AI-Showcase": "true"},
    )
    monkeypatch.setattr(httpx, "post", rec)
    done = gateway.chat(
        [{"role": "user", "content": "q"}], "public", max_tokens=1536, reasoning_effort="low"
    )
    body = rec.calls[0][1]["json"]
    assert (body["max_tokens"], body["reasoning_effort"], body["temperature"]) == (1536, "low", 0.0)
    assert (done.locality, done.showcase, done.finish_reason) == ("public_cloud", True, "stop")


def test_adr0011_a_list_of_parts_from_the_gateway_is_refused_never_read(gateway, monkeypatch):
    parts = [{"type": "thinking", "thinking": "secret notes"}, {"type": "text", "text": "ok"}]
    monkeypatch.setattr(httpx, "post", Recorder(payload=chat_payload(parts)))
    with pytest.raises(GatewayError, match="non-text"):
        gateway.chat([{"role": "user", "content": "q"}], "public", max_tokens=10)


def test_sec08_a_refused_caller_is_told_from_a_refused_classification(gateway, monkeypatch):
    for detail in ("caller lacks the service role", "caller is not in GATEWAY_ALLOWED_CALLERS"):
        monkeypatch.setattr(httpx, "post", Recorder(status=403, payload={"detail": detail}))
        for use in (
            lambda: gateway.embed(["a"], "public"),
            lambda: gateway.chat([{"role": "user", "content": "q"}], "public", max_tokens=10),
        ):
            with pytest.raises(GatewayCallerError) as caught:
                use()
            assert not isinstance(caught.value, GatewayPolicyError)
            assert str(caught.value) == f"the gateway refused this caller: {detail}"


@pytest.mark.parametrize(
    "payload",
    [
        {"detail": "classification 'restricted' may not reach a 'public_cloud' provider"},
        {"detail": ["caller"]},
    ],
)
def test_sec08_any_other_403_stays_a_refused_classification(gateway, monkeypatch, payload):
    monkeypatch.setattr(httpx, "post", Recorder(status=403, payload=payload))
    with pytest.raises(GatewayPolicyError):
        gateway.embed(["a"], "restricted")


@pytest.mark.parametrize(
    ("rec", "error"),
    [
        (Recorder(status=403, payload={}), GatewayPolicyError),
        (Recorder(status=502, payload={}), GatewayError),
        (Recorder(error=httpx.ConnectTimeout("slow")), GatewayError),
    ],
)
def test_adr0014_gateway_failures_become_typed_errors(gateway, monkeypatch, rec, error):
    monkeypatch.setattr(httpx, "post", rec)
    with pytest.raises(error):
        gateway.chat([{"role": "user", "content": "q"}], "restricted", max_tokens=10)
