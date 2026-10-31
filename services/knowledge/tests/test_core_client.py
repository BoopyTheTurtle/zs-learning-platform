"""SEC-25, PRN-11, SCN-06: knowledge reports audit events to core and reads core's AI switch,
signing as a service. A switch it cannot read counts as off."""

import httpx
import jwt
import pytest

from app.audit import AuditEvent, build_audit_sink
from app.config import Settings
from app.core_client import CoreAiSwitch, CoreAuditSink, require_ai
from tests.conftest import SECRET

SETTINGS = Settings(jwt_secret=SECRET, core_url="http://core:8001", audit_sink="core")


class Recorder:
    def __init__(self, status=200, payload=None, error=None):
        self.calls = []
        self.status, self.payload, self.error = status, payload, error

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return httpx.Response(self.status, json=self.payload, request=httpx.Request("GET", url))


def claims_of(call):
    token = call[1]["headers"]["Authorization"].removeprefix("Bearer ")
    return jwt.decode(token, SECRET, algorithms=["HS256"], options={"verify_aud": False})


def test_sec25_the_core_sink_is_chosen_by_configuration():
    assert isinstance(build_audit_sink(SETTINGS), CoreAuditSink)


def test_sec25_an_event_goes_to_core_with_its_idempotency_key(monkeypatch):
    post = Recorder(status=201, payload={"seq": 7})
    monkeypatch.setattr(httpx, "post", post)
    event = AuditEvent("version.withdraw", "zs-owner0001", "ver-1", {"chunks_removed": 3})
    CoreAuditSink(SETTINGS).emit(event)
    url, kwargs = post.calls[0]
    assert url == "http://core:8001/v1/audit/events"
    assert kwargs["json"] == {
        "event_id": event.event_id,
        "action": "version.withdraw",
        "actor": "zs-owner0001",
        "target": "ver-1",
        "detail": {"chunks_removed": 3},
    }


def test_sec25_the_service_token_has_the_audience_and_a_short_life(monkeypatch):
    post = Recorder(status=201, payload={"seq": 1})
    monkeypatch.setattr(httpx, "post", post)
    CoreAuditSink(SETTINGS).emit(AuditEvent("version.upload", "u1", "v1", {}))
    claims = claims_of(post.calls[0])
    assert (claims["sub"], claims["roles"], claims["aud"]) == (
        "service:knowledge",
        ["service"],
        "core.audit",
    )
    assert claims["exp"] - claims["iat"] <= 300


def test_sec25_a_refusal_from_core_raises_so_the_event_is_logged_for_replay(monkeypatch):
    monkeypatch.setattr(httpx, "post", Recorder(status=422, payload={"detail": "x"}))
    with pytest.raises(httpx.HTTPStatusError):
        CoreAuditSink(SETTINGS).emit(AuditEvent("version.upload", "u1", "v1", {}))


def switch(monkeypatch, recorder, ticks=None):
    monkeypatch.setattr(httpx, "get", recorder)
    clock = iter(ticks or [0.0] * 20)
    return CoreAiSwitch(SETTINGS, clock=lambda: next(clock))


def test_scn06_the_switch_follows_core(monkeypatch):
    assert switch(monkeypatch, Recorder(payload={"enabled": True})).enabled() is True
    assert switch(monkeypatch, Recorder(payload={"enabled": False})).enabled() is False


@pytest.mark.parametrize(
    "recorder",
    [
        Recorder(error=httpx.ConnectError("down")),
        Recorder(status=500, payload={}),
        Recorder(payload={"enabled": "yes"}),
        Recorder(payload={}),
    ],
)
def test_scn06_a_switch_that_cannot_be_read_counts_as_off(monkeypatch, recorder):
    assert switch(monkeypatch, recorder).enabled() is False


def test_scn06_the_answer_is_cached_for_a_few_seconds_then_asked_again(monkeypatch):
    recorder = Recorder(payload={"enabled": True})
    flag = switch(monkeypatch, recorder, ticks=[0.0, 1.0, 4.9, 5.1])
    assert [flag.enabled() for _ in range(4)] == [True] * 4
    assert len(recorder.calls) == 2  # at 0.0 and again at 5.1


def test_scn06_the_switch_call_signs_as_the_service_without_an_audience(monkeypatch):
    # Core's ordinary verifier refuses a token that carries an audience, so the status call must
    # not send one: with the audit audience core answered 401 and the AI looked switched off.
    recorder = Recorder(payload={"enabled": True})
    switch(monkeypatch, recorder).enabled()
    assert recorder.calls[0][0] == "http://core:8001/v1/ai/status"
    claims = claims_of(recorder.calls[0])
    assert claims["sub"] == "service:knowledge" and "aud" not in claims
    # PyJWT, which core uses, rejects an audience claim when the verifier names none.
    token = recorder.calls[0][1]["headers"]["Authorization"].removeprefix("Bearer ")
    assert jwt.decode(token, SECRET, algorithms=["HS256"])["sub"] == "service:knowledge"


def test_scn06_require_ai_answers_503_with_a_stable_code():
    class Off:
        def enabled(self):
            return False

    with pytest.raises(Exception) as caught:
        require_ai(Off())
    assert caught.value.status_code == 503
    assert caught.value.detail["code"] == "ai_switched_off"
