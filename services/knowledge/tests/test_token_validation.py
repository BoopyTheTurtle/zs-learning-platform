"""SEC-03: the token verifier answers 401, never 500, for any malformed or unsigned token."""

import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import SECRET, make_token

MISSING = object()


def claims(**overrides) -> dict:
    now = int(time.time())
    base = {"sub": "zs-k4m7q2x9", "roles": ["learner"], "iat": now, "exp": now + 300}
    return {k: v for k, v in {**base, **overrides}.items() if v is not MISSING}


def call(token: str):
    return TestClient(app, raise_server_exceptions=False).post(
        "/v1/search", json={"query": "x"}, headers={"Authorization": f"Bearer {token}"}
    )


def test_a_valid_token_is_accepted():
    # No database is wired in this module, so the route fails after authentication (500). Any
    # status but 401 means the token passed.
    response = call(jwt.encode(claims(roles=["ai_service"]), SECRET, algorithm="HS256"))
    assert response.status_code != 401


def test_a_token_signed_with_another_secret_is_rejected():
    assert call(jwt.encode(claims(), "x" * 40, algorithm="HS256")).status_code == 401


def test_an_unsigned_alg_none_token_is_rejected():
    assert call(jwt.encode(claims(), None, algorithm="none")).status_code == 401


def test_an_expired_token_is_rejected():
    past = int(time.time()) - 60
    token = jwt.encode(claims(iat=past - 300, exp=past), SECRET, algorithm="HS256")
    assert call(token).status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": MISSING},
        {"iat": MISSING},
        {"sub": MISSING},
        {"sub": ""},
        {"sub": 42},
        {"roles": "ai_service"},
        {"roles": ["ai_service", 7]},
        {"roles": {"ai_service": True}},
        {"clearance": "top-secret"},
        {"clearance": ["public"]},
        {"groups": "grp-a"},
        {"groups": ["grp-a", 7]},
        {"groups": [""]},
        {"groups": {"grp-a": True}},
    ],
    ids=lambda o: "-".join(f"{k}={'missing' if v is MISSING else v}" for k, v in o.items()),
)
def test_a_malformed_or_missing_claim_is_a_401_not_a_500(overrides):
    token = jwt.encode(claims(**{"roles": ["ai_service"], **overrides}), SECRET, algorithm="HS256")
    assert call(token).status_code == 401


@pytest.mark.parametrize("token", ["", "not-a-jwt", "a.b.c"])
def test_garbage_is_rejected(token):
    assert call(token).status_code == 401


def test_the_test_helper_mints_exp_and_iat():
    decoded = jwt.decode(make_token("zs-x"), SECRET, algorithms=["HS256"])
    assert {"exp", "iat", "sub"} <= decoded.keys()
