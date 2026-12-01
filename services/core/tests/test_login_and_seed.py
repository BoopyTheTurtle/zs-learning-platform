"""SEC-03, SEC-18: database-backed login, argon2 hashes, pseudonymous IDs, and an honest seed."""

import re

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, text

from app import seed
from app.models import groups, memberships, users
from tests.conftest import PASSWORD, SECRET

LEARNER_1, LEARNER_2, INSTRUCTOR_1, OWNER_1, ADMIN_1 = (
    "zs-k4m7q2x9",
    "zs-t8w3b6n5",
    "zs-g3y8s2a7",
    "zs-c7n2x5k8",
    "zs-r5q8w3t6",
)


def claims_of(response) -> dict:
    return jwt.decode(response.json()["access_token"], SECRET, algorithms=["HS256"])


@pytest.mark.parametrize(
    ("username", "sub", "roles", "clearance"),
    [
        ("learner1", LEARNER_1, ["learner"], "internal"),
        ("instructor1", INSTRUCTOR_1, ["instructor"], "internal"),
        ("owner1", OWNER_1, ["content_owner"], "restricted"),
        ("admin1", ADMIN_1, ["admin"], "restricted"),
        ("medic1", "zs-m6d2k9w4", ["medical_reviewer"], "internal"),
    ],
)
def test_sec03_login_token_carries_pseudonymous_sub_roles_and_clearance(
    db_app, username, sub, roles, clearance
):
    response = TestClient(db_app).post(
        "/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200
    claims = claims_of(response)
    assert claims["sub"] == sub
    assert claims["sub"] != username
    assert claims["roles"] == roles
    assert claims["clearance"] == clearance
    assert claims["exp"] > claims["iat"]


@pytest.mark.parametrize(
    ("username", "password"),
    [("learner1", "wrong"), ("nobody", PASSWORD), ("", ""), ("learner1", PASSWORD + " ")],
)
def test_sec03_login_rejects_bad_credentials(db_app, username, password):
    response = TestClient(db_app).post(
        "/v1/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "bad credentials"}


def test_sec03_login_rejects_an_inactive_user(db_app, core_engine):
    with core_engine.begin() as conn:
        conn.execute(text("UPDATE core.users SET active = false WHERE username = 'learner2'"))
    try:
        response = TestClient(db_app).post(
            "/v1/auth/login", json={"username": "learner2", "password": PASSWORD}
        )
    finally:
        with core_engine.begin() as conn:
            conn.execute(text("UPDATE core.users SET active = true WHERE username = 'learner2'"))
    assert response.status_code == 401


def test_sec03_me_reports_what_the_token_carries(login_as):
    body = login_as("admin1").get("/v1/me").json()
    assert body == {"sub": ADMIN_1, "roles": ["admin"], "clearance": "restricted", "groups": []}


def test_sec03_passwords_are_stored_as_argon2_hashes(core_engine):
    with core_engine.connect() as conn:
        hashes = conn.execute(select(users.c.password_hash)).scalars().all()
    assert hashes
    assert all(h.startswith("$argon2") for h in hashes)
    assert all(PASSWORD not in h for h in hashes)


def test_sec03_the_database_rejects_unknown_roles_and_empty_role_lists(core_engine):
    row = {"username": "probe", "password_hash": "x", "clearance": "public"}
    for roles in (["superuser"], []):
        with pytest.raises(Exception, match="users_roles_known"):
            with core_engine.begin() as conn:
                conn.execute(insert(users).values(id="zs-probe", roles=roles, **row))


def test_sec18_users_table_has_no_name_columns(core_engine):
    assert set(users.c.keys()) == {
        "id",
        "username",
        "password_hash",
        "roles",
        "clearance",
        "active",
        "demo",
        "created_at",
        "access_changed_at",
    }


def test_sec18_seed_data_is_pseudonymous_and_obviously_fake(core_engine):
    with core_engine.connect() as conn:
        user_rows = conn.execute(select(users.c.id, users.c.username)).all()
        labels = conn.execute(select(groups.c.id, groups.c.label)).all()
    assert {u.id for u in user_rows} >= {u.id for u in seed.DEMO_USERS}
    for user in seed.DEMO_USERS:
        assert re.fullmatch(r"zs-[a-z0-9]{8}", user.id)
        assert re.fullmatch(r"(learner|instructor|owner|admin|medic)\d+", user.username)
    for group_id, label in labels:
        assert re.fullmatch(r"grp-[a-z0-9]{6}", group_id)
        assert label.startswith("Demo group ")


def test_sec18_seed_is_idempotent(core_engine):
    def snapshot(conn):
        return (
            conn.execute(select(users).order_by(users.c.id)).all(),
            conn.execute(select(groups).order_by(groups.c.id)).all(),
            conn.execute(select(func.count()).select_from(memberships)).scalar(),
        )

    with core_engine.begin() as conn:
        before = snapshot(conn)
        seed.seed(conn, PASSWORD)
        seed.seed(conn, PASSWORD)
        after = snapshot(conn)
    assert after == before


def test_sec03_seed_applies_a_changed_dev_password(db_app, core_engine):
    try:
        with core_engine.begin() as conn:
            seed.seed(conn, "another-dev-password")
        response = TestClient(db_app).post(
            "/v1/auth/login", json={"username": "learner1", "password": "another-dev-password"}
        )
        assert response.status_code == 200
    finally:
        with core_engine.begin() as conn:
            seed.seed(conn, PASSWORD)
