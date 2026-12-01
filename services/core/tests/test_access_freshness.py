"""SEC-03, SEC-19: the token names the caller's groups, and a changed access refuses older tokens.

A change of clearance, roles, or group membership stamps the user. Core refuses a token issued
before the stamp with 401 `token_stale` on every route except the refresh, and serves the stamp
to knowledge, which refuses the same tokens (#251, spec #215).
"""

import time
from datetime import datetime

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.config import Settings, get_settings
from app.main import app
from app.models import users
from tests import lti_helpers
from tests.conftest import PASSWORD, SECRET, make_token
from tests.lti_platform import INSTRUCTOR, LTI, launch

LEARNER_1 = "zs-k4m7q2x9"
LEARNER_4 = "zs-p6v5j8f3"
ALPHA = "grp-4k9x2m"
BRAVO = "grp-8q3w7z"
ACCESS = f"/v1/admin/users/{LEARNER_4}/access"
LEARNER_ACCESS = {"roles": ["learner"], "clearance": "internal"}
STAMP = "/v1/users/{}/access-stamp"

configure = lti_helpers.configure
leave_no_launched_rows = lti_helpers.leave_no_launched_rows
platform = lti_helpers.platform


def login(app, username: str) -> str:
    response = TestClient(app).post(
        "/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def claims_of(token: str) -> dict:
    return jwt.decode(token, SECRET, algorithms=["HS256"])


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def me(app, token: str):
    return TestClient(app).get("/v1/me", headers=bearer(token))


def service_token(sub: str = "service:knowledge", aud: str = "core.access", ttl: int = 60) -> str:
    now = int(time.time())
    claims = {"sub": sub, "roles": ["service"], "aud": aud, "iat": now, "exp": now + ttl}
    return jwt.encode(claims, SECRET, algorithm="HS256")


def stamp_of(app, user_id: str, token: str | None = None):
    return TestClient(app).get(STAMP.format(user_id), headers=bearer(token or service_token()))


@pytest.fixture
def admin(login_as):
    client = login_as("admin1")
    yield client
    client.put(ACCESS, json=LEARNER_ACCESS)


# --- the groups claim ------------------------------------------------------------------------


def test_sec03_the_token_names_the_groups_of_the_users_memberships(db_app):
    token = login(db_app, "learner4")
    assert claims_of(token)["groups"] == [ALPHA, BRAVO]
    assert me(db_app, token).json()["groups"] == [ALPHA, BRAVO]


def test_sec03_an_instructor_carries_the_group_they_instruct(db_app):
    assert claims_of(login(db_app, "instructor2"))["groups"] == [BRAVO]


def test_sec03_an_administrator_who_is_no_member_has_no_groups(db_app):
    token = login(db_app, "admin1")
    assert claims_of(token)["groups"] == []
    assert me(db_app, token).json()["groups"] == []


def test_sec03_a_refreshed_token_names_the_groups_too(db_app):
    old = login(db_app, "learner1")
    renewed = TestClient(db_app).post("/v1/auth/refresh", headers=bearer(old))
    assert renewed.status_code == 200
    assert claims_of(renewed.json()["access_token"])["groups"] == [ALPHA]


def test_sec03_a_token_without_the_groups_claim_has_no_groups(db_app):
    assert me(db_app, make_token(LEARNER_1, "learner")).json()["groups"] == []


@pytest.mark.parametrize("groups", ["grp-1", [1], {"grp-1": True}, [None]])
def test_sec03_a_malformed_groups_claim_is_a_401(db_app, groups):
    assert me(db_app, make_token(LEARNER_1, "learner", groups=groups)).status_code == 401


def test_sec03_an_lti_session_carries_the_group_of_its_context(configure, platform):
    client, _ = configure(platform)
    session = lti_helpers.session_of(client, launch(client, platform))
    group_id = session["launch"]["group_id"]
    assert group_id
    assert lti_helpers.token_claims(session)["groups"] == [group_id]


# --- the stamp: a changed access refuses older tokens ----------------------------------------


def test_sec19_a_clearance_change_refuses_a_token_issued_before_it(db_app, admin):
    old = login(db_app, "learner4")
    assert me(db_app, old).status_code == 200
    changed = admin.put(ACCESS, json={"roles": ["learner"], "clearance": "public"})
    assert changed.status_code == 200
    refused = me(db_app, old)
    assert refused.status_code == 401
    assert refused.json()["code"] == "token_stale"


def test_sec19_a_role_change_refuses_a_token_issued_before_it(db_app, admin):
    old = login(db_app, "learner4")
    admin.put(ACCESS, json={"roles": ["learner", "instructor"], "clearance": "internal"})
    assert me(db_app, old).json()["code"] == "token_stale"


def test_sec19_the_refresh_replaces_a_stale_token_with_the_new_access(db_app, admin):
    old = login(db_app, "learner4")
    admin.put(ACCESS, json={"roles": ["learner"], "clearance": "public"})
    renewed = TestClient(db_app).post("/v1/auth/refresh", headers=bearer(old))
    assert renewed.status_code == 200
    token = renewed.json()["access_token"]
    assert claims_of(token)["clearance"] == "public"
    assert claims_of(token)["groups"] == [ALPHA, BRAVO]
    assert me(db_app, token).status_code == 200


def test_sec19_a_new_sign_in_after_the_change_is_fresh_at_once(db_app, admin):
    admin.put(ACCESS, json={"roles": ["learner"], "clearance": "public"})
    token = login(db_app, "learner4")
    assert me(db_app, token).status_code == 200


def test_sec19_an_access_change_that_changes_nothing_keeps_the_tokens(db_app, admin):
    old = login(db_app, "learner4")
    assert admin.put(ACCESS, json=LEARNER_ACCESS).status_code == 200
    assert me(db_app, old).status_code == 200


def test_sec19_the_stale_check_runs_on_every_route_but_the_refresh(db_app, admin):
    old = login(db_app, "learner4")
    admin.put(ACCESS, json={"roles": ["learner"], "clearance": "public"})
    for path in ("/v1/groups", "/v1/catalog/courses", f"/v1/learners/{LEARNER_4}"):
        response = TestClient(db_app).get(path, headers=bearer(old))
        assert response.status_code == 401, path
        assert response.json()["code"] == "token_stale"


def test_sec19_a_deactivated_users_token_is_refused(db_app, core_engine):
    token = login(db_app, "learner1")
    with core_engine.begin() as conn:
        conn.execute(update(users).where(users.c.id == LEARNER_1).values(active=False))
    try:
        assert me(db_app, token).status_code == 401
    finally:
        with core_engine.begin() as conn:
            conn.execute(update(users).where(users.c.id == LEARNER_1).values(active=True))


def test_sec19_a_launch_that_adds_a_membership_refuses_the_older_session(
    db_app, configure, platform
):
    client, _ = configure(platform)
    first = lti_helpers.session_of(client, launch(client, platform))
    other = {"id": "context-2", "label": "C2", "title": "Course two"}
    second = lti_helpers.session_of(client, launch(client, platform, **{LTI + "context": other}))
    groups = sorted([first["launch"]["group_id"], second["launch"]["group_id"]])
    assert lti_helpers.token_claims(second)["groups"] == groups
    assert me(db_app, first["access_token"]).json()["code"] == "token_stale"
    assert me(db_app, second["access_token"]).status_code == 200


def test_sec19_a_launch_with_the_same_membership_keeps_the_session(db_app, configure, platform):
    client, _ = configure(platform)
    first = lti_helpers.session_of(client, launch(client, platform))
    lti_helpers.session_of(client, launch(client, platform))
    assert me(db_app, first["access_token"]).status_code == 200


# --- the stamp route, for knowledge ----------------------------------------------------------


def test_sec19_knowledge_reads_the_stamp_of_a_changed_user(db_app, admin):
    assert stamp_of(db_app, LEARNER_4).json()["access_changed_at"] is None
    admin.put(ACCESS, json={"roles": ["learner"], "clearance": "public"})
    response = stamp_of(db_app, LEARNER_4)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["user_id"] == LEARNER_4 and body["active"] is True
    assert body["access_changed_at"] is not None
    assert set(body) == {"user_id", "access_changed_at", "active"}


def test_sec19_the_stamp_says_when_a_user_is_deactivated(db_app, core_engine):
    with core_engine.begin() as conn:
        conn.execute(update(users).where(users.c.id == LEARNER_1).values(active=False))
    try:
        assert stamp_of(db_app, LEARNER_1).json()["active"] is False
    finally:
        with core_engine.begin() as conn:
            conn.execute(update(users).where(users.c.id == LEARNER_1).values(active=True))


def test_sec19_a_token_issued_before_the_served_stamp_is_stale(db_app, admin):
    old = claims_of(login(db_app, "learner4"))
    admin.put(ACCESS, json={"roles": ["learner"], "clearance": "public"})
    served = stamp_of(db_app, LEARNER_4).json()["access_changed_at"]
    assert old["iat"] < datetime.fromisoformat(served).timestamp()
    fresh = claims_of(login(db_app, "learner4"))
    assert fresh["iat"] >= datetime.fromisoformat(served).timestamp()


def test_sec19_an_unknown_user_has_no_stamp(db_app):
    assert stamp_of(db_app, "zs-nobody00").status_code == 404


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: make_token(LEARNER_1, "learner"), id="learner"),
        pytest.param(lambda: make_token("zs-r5q8w3t6", "admin"), id="admin"),
        pytest.param(lambda: service_token(sub="service:ai"), id="ai-service"),
        pytest.param(lambda: service_token(sub="service:other"), id="unlisted-service"),
    ],
)
def test_sec19_only_a_configured_service_reads_the_stamp(db_app, token):
    assert stamp_of(db_app, LEARNER_1, token()).status_code == 403


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: service_token(aud="core.audit"), id="other-audience"),
        pytest.param(lambda: service_token(ttl=3600), id="long-lived"),
        pytest.param(lambda: "not-a-jwt", id="garbage"),
    ],
)
def test_sec19_the_stamp_needs_a_short_token_for_its_audience(db_app, token):
    assert stamp_of(db_app, LEARNER_1, token()).status_code == 401


def test_sec19_the_stamp_services_come_from_configuration(db_app):
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, dev_user_password=PASSWORD, access_stamp_services="service:other"
    )
    assert stamp_of(db_app, LEARNER_1).status_code == 403
    assert stamp_of(db_app, LEARNER_1, service_token(sub="service:other")).status_code == 200


def test_sec19_a_stamp_token_works_nowhere_else(db_app):
    assert me(db_app, service_token()).status_code == 401


def test_sec19_the_stamp_never_moves_back(db_app, admin, core_engine):
    admin.put(ACCESS, json={"roles": ["learner"], "clearance": "public"})
    with core_engine.connect() as conn:
        first = conn.execute(
            select(users.c.access_changed_at).where(users.c.id == LEARNER_4)
        ).scalar_one()
    admin.put(ACCESS, json=LEARNER_ACCESS)
    with core_engine.connect() as conn:
        second = conn.execute(
            select(users.c.access_changed_at).where(users.c.id == LEARNER_4)
        ).scalar_one()
    assert second >= first


def test_sec19_a_launch_that_changes_the_role_refuses_the_older_session(
    db_app, configure, platform
):
    client, _ = configure(platform)
    first = lti_helpers.session_of(client, launch(client, platform))
    again = launch(client, platform, **{LTI + "roles": [INSTRUCTOR]})
    second = lti_helpers.session_of(client, again)
    assert lti_helpers.token_claims(second)["roles"] == ["instructor"]
    assert me(db_app, first["access_token"]).json()["code"] == "token_stale"
    assert me(db_app, second["access_token"]).status_code == 200
