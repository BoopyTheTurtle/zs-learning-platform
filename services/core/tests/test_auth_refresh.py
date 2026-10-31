"""SEC-03: session renewal re-issues a token only for a still-valid one, never past the maximum."""

import time

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.config import Settings, get_settings
from app.models import users
from tests.conftest import PASSWORD, SECRET

LEARNER_1 = "zs-k4m7q2x9"


def login(app, username: str = "learner1") -> dict:
    response = TestClient(app).post(
        "/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()


def refresh(app, token: str):
    return TestClient(app).post("/v1/auth/refresh", headers={"Authorization": f"Bearer {token}"})


def sign(**claims) -> str:
    now = int(time.time())
    base = {"sub": LEARNER_1, "roles": ["learner"], "iat": now, "exp": now + 300}
    return jwt.encode({**base, **claims}, SECRET, algorithm="HS256")


def claims_of(token: str) -> dict:
    return jwt.decode(token, SECRET, algorithms=["HS256"])


def test_sec03_login_stamps_the_session_clock_and_reports_its_end(db_app):
    issued = login(db_app)
    claims = claims_of(issued["access_token"])
    assert claims["auth_time"] == claims["iat"]
    assert 0 < issued["expires_in"] <= issued["session_expires_in"]


def test_sec03_refresh_issues_a_new_token_with_the_same_session_clock(db_app):
    issued = login(db_app)
    old = claims_of(issued["access_token"])
    response = refresh(db_app, issued["access_token"])
    assert response.status_code == 200
    new = claims_of(response.json()["access_token"])
    assert new["sub"] == old["sub"]
    assert new["roles"] == old["roles"]
    assert new["clearance"] == old["clearance"]
    assert new["auth_time"] == old["auth_time"]
    assert new["exp"] >= old["exp"]


def test_sec03_refresh_never_extends_past_the_maximum_session(db_app):
    app = db_app
    start = int(time.time()) - 3600
    # The session began an hour ago and may last 10 minutes more: the new token is capped there,
    # although the normal lifetime is 15 minutes.
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, dev_user_password=PASSWORD, session_max_s=3600 + 600
    )
    response = refresh(app, sign(auth_time=start, iat=start, exp=int(time.time()) + 120))
    assert response.status_code == 200
    body = response.json()
    assert claims_of(body["access_token"])["exp"] <= start + 3600 + 600
    assert body["expires_in"] <= 600
    assert body["session_expires_in"] <= 600


def test_sec03_refresh_is_refused_at_the_maximum_session(db_app):
    start = int(time.time()) - 8 * 3600 - 5
    token = sign(auth_time=start, iat=int(time.time()) - 10, exp=int(time.time()) + 300)
    assert refresh(db_app, token).status_code == 401


def test_sec03_a_token_without_auth_time_counts_from_iat(db_app):
    old = int(time.time()) - 9 * 3600
    assert refresh(db_app, sign(iat=old, exp=int(time.time()) + 300)).status_code == 401
    assert refresh(db_app, sign()).status_code == 200


@pytest.mark.parametrize("auth_time", ["yesterday", True, 1.5, None, [1]])
def test_sec03_a_malformed_auth_time_is_a_401(db_app, auth_time):
    assert refresh(db_app, sign(auth_time=auth_time)).status_code == 401


def test_sec03_an_auth_time_in_the_future_is_a_401(db_app):
    assert refresh(db_app, sign(auth_time=int(time.time()) + 3600)).status_code == 401


def test_sec03_an_expired_token_cannot_be_renewed(db_app):
    past = int(time.time()) - 60
    assert refresh(db_app, sign(iat=past - 300, exp=past)).status_code == 401


def test_sec03_a_forged_or_missing_token_cannot_be_renewed(db_app):
    forged = jwt.encode(
        {"sub": LEARNER_1, "roles": ["admin"], "iat": 1, "exp": 2**31}, "x" * 40, algorithm="HS256"
    )
    assert refresh(db_app, forged).status_code == 401
    assert TestClient(db_app).post("/v1/auth/refresh").status_code == 401


def test_sec03_an_unknown_subject_cannot_be_renewed(db_app):
    assert refresh(db_app, sign(sub="service:ai-gateway")).status_code == 401


def test_sec03_refresh_reads_roles_from_the_database_not_the_old_token(db_app, core_engine):
    forged_roles = sign(roles=["admin"], clearance="restricted")
    response = refresh(db_app, forged_roles)
    assert response.status_code == 200
    claims = claims_of(response.json()["access_token"])
    assert claims["roles"] == ["learner"]
    assert claims["clearance"] == "internal"


def test_sec03_a_deactivated_user_cannot_renew(db_app, core_engine):
    issued = login(db_app)
    with core_engine.begin() as conn:
        conn.execute(update(users).where(users.c.id == LEARNER_1).values(active=False))
    try:
        assert refresh(db_app, issued["access_token"]).status_code == 401
    finally:
        with core_engine.begin() as conn:
            conn.execute(update(users).where(users.c.id == LEARNER_1).values(active=True))
