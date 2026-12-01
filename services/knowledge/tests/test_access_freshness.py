"""SEC-03, SEC-19, DOC-06 (#252): a change of a person's access applies at the next request.

Knowledge reads the person's access-changed stamp from core (`GET /v1/users/{id}/access-stamp`)
and refuses a token issued before it. A stamp is cached for two seconds; core that cannot answer
fails the request closed. Service principals have no stamp.
"""

import time

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core_client import CoreAccessStamps
from app.main import app
from tests.conftest import SECRET, make_token

SETTINGS = Settings(jwt_secret=SECRET, core_url="http://core:8001")


class Recorder:
    def __init__(self, status=200, payload=None, error=None):
        self.calls = []
        self.status, self.payload, self.error = status, payload, error

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return httpx.Response(self.status, json=self.payload, request=httpx.Request("GET", url))


def stamp(changed_at=None, active=True, user_id="u1"):
    return {"user_id": user_id, "access_changed_at": changed_at, "active": active}


def reader(monkeypatch, recorder, ticks=None) -> CoreAccessStamps:
    monkeypatch.setattr(httpx, "get", recorder)
    clock = iter(ticks or [0.0] * 20)
    return CoreAccessStamps(SETTINGS, clock=lambda: next(clock))


def refusal(call) -> tuple[int, object]:
    with pytest.raises(Exception) as caught:
        call()
    return caught.value.status_code, caught.value.detail


# --- the reader ---


def test_sec19_a_token_issued_before_the_stamp_is_stale(monkeypatch):
    stamps = reader(monkeypatch, Recorder(payload=stamp("2026-12-02T10:00:01Z")))
    changed = 1796205601  # 2026-12-02T10:00:01Z
    stamps.refuse_stale("u1", changed)  # issued in the second the stamp names: fresh
    stamps.refuse_stale("u1", changed + 30)
    status, detail = refusal(lambda: stamps.refuse_stale("u1", changed - 1))
    assert (status, detail["code"]) == (401, "token_stale")


def test_sec19_a_user_whose_access_never_changed_is_fresh(monkeypatch):
    reader(monkeypatch, Recorder(payload=stamp(None))).refuse_stale("u1", 1)


def test_sec19_every_token_of_a_deactivated_user_is_refused(monkeypatch):
    stamps = reader(monkeypatch, Recorder(payload=stamp(None, active=False)))
    assert refusal(lambda: stamps.refuse_stale("u1", time.time()))[0] == 401


def test_sec19_a_user_core_does_not_know_keeps_the_claims_as_in_core(monkeypatch):
    """Core treats a `sub` with no user row the same way: such a token comes from a service or a
    test, and its claims are all it has."""
    reader(monkeypatch, Recorder(status=404, payload={"detail": "no such user"})).refuse_stale(
        "eval-harness", 1
    )


@pytest.mark.parametrize(
    "recorder",
    [
        Recorder(error=httpx.ConnectError("down")),
        Recorder(error=httpx.ReadTimeout("slow")),
        Recorder(status=500, payload={}),
        Recorder(status=403, payload={"detail": "not a configured service"}),
        Recorder(payload={}),
        Recorder(payload=stamp("yesterday")),
        Recorder(payload=stamp("2026-12-02T10:00:01")),  # no time zone
        Recorder(payload=stamp(None, active="yes")),
    ],
)
def test_sec19_core_that_cannot_answer_fails_closed(monkeypatch, recorder):
    stamps = reader(monkeypatch, recorder)
    status, detail = refusal(lambda: stamps.refuse_stale("u1", time.time()))
    assert (status, detail["code"]) == (503, "access_check_unavailable")


def test_sec19_a_stamp_is_cached_for_two_seconds_and_a_failure_is_not(monkeypatch):
    recorder = Recorder(payload=stamp(None))
    stamps = reader(monkeypatch, recorder, ticks=[0.0, 1.0, 1.9, 2.1])
    for _ in range(4):
        stamps.refuse_stale("u1", 1)
    assert len(recorder.calls) == 2  # at 0.0 and again at 2.1

    failing = Recorder(error=httpx.ConnectError("down"))
    stamps = reader(monkeypatch, failing, ticks=[0.0, 0.5])
    for _ in range(2):
        refusal(lambda: stamps.refuse_stale("u1", 1))
    assert len(failing.calls) == 2


def test_sec19_the_call_signs_as_knowledge_for_the_access_door(monkeypatch):
    recorder = Recorder(payload=stamp(None))
    reader(monkeypatch, recorder).refuse_stale("zs-a/b c", 1)
    url, kwargs = recorder.calls[0]
    assert url == "http://core:8001/v1/users/zs-a%2Fb%20c/access-stamp"
    token = kwargs["headers"]["Authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, SECRET, algorithms=["HS256"], audience="core.access")
    assert (claims["sub"], claims["aud"]) == ("service:knowledge", "core.access")
    assert claims["exp"] - claims["iat"] <= 300


def test_sec19_the_cache_lasts_two_seconds_by_default():
    assert Settings(jwt_secret=SECRET).access_stamp_cache_s == 2.0


# --- the routes ---


def search(sub="learner1", *roles, **claims):
    """No database is wired here, so a token that passes fails later (500). Any status but 401
    and 503 means the token passed."""
    token = make_token(sub, *(roles or ("learner",)), **claims)
    client = TestClient(
        app, headers={"Authorization": f"Bearer {token}"}, raise_server_exceptions=False
    )
    return client.post("/v1/search", json={"query": "žņaugs", "top_k": 1})


def test_sec03_a_stale_token_is_refused_on_every_route(access_stamps):
    access_stamps.stamps["learner1"] = time.time() + 60
    response = search()
    assert (response.status_code, response.json()["detail"]["code"]) == (401, "token_stale")
    token = make_token("learner1", "instructor")
    client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    for method, path in (
        ("GET", "/v1/documents"),
        ("POST", "/v1/documents"),
        ("GET", "/v1/versions/00000000-0000-0000-0000-000000000000/pages"),
        ("POST", "/v1/answer"),
    ):
        response = client.request(method, path, json={})
        assert response.status_code == 401, (method, path)


def test_sec03_core_unreachable_refuses_with_503(access_stamps):
    access_stamps.unreachable = True
    response = search()
    assert (response.status_code, response.json()["detail"]["code"]) == (
        503,
        "access_check_unavailable",
    )


def test_sec03_a_deactivated_user_is_refused(access_stamps):
    access_stamps.inactive.add("learner1")
    assert search().status_code == 401


def test_sec03_a_service_principal_is_not_looked_up(access_stamps):
    access_stamps.unreachable = True
    assert search("service:ai", "ai_service").status_code not in (401, 503)
    assert access_stamps.asked == []


def test_sec03_a_fresh_person_passes_the_check(access_stamps):
    access_stamps.stamps["learner1"] = time.time() - 60
    assert search().status_code not in (401, 503)
    assert access_stamps.asked == ["learner1"]
