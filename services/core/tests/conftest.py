import os
import time
from pathlib import Path

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import seed
from app.config import Settings, get_settings
from app.db import make_engine
from app.deps import get_conn, get_db
from app.main import app
from tests import pg as pg_helper

SECRET = "test-secret-test-secret-test-secret-0123"
PASSWORD = "test-password"

# Tests that build Settings from the environment run as a dev deployment.
os.environ.setdefault("CORE_ENV", "dev")


def make_token(sub: str, *roles: str, **claims) -> str:
    """A valid token: signed with the test secret, with iat and exp."""
    now = int(time.time())
    payload = {"sub": sub, "roles": list(roles), "iat": now, "exp": now + 300, **claims}
    return jwt.encode(payload, SECRET, algorithm="HS256")


@pytest.fixture(autouse=True)
def settings_override():
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, dev_user_password=PASSWORD
    )
    yield
    app.dependency_overrides.clear()


@pytest.fixture(scope="session")
def pg():
    """A provisioned Postgres with the real schemas and roles; shared by database tests."""
    with pg_helper.server_url() as admin_url:
        database = pg_helper.provision(admin_url)
        try:
            yield database
        finally:
            pg_helper.teardown(admin_url)


@pytest.fixture
def client_as():
    def factory(sub: str, *roles: str) -> TestClient:
        return TestClient(app, headers={"Authorization": f"Bearer {make_token(sub, *roles)}"})

    return factory


@pytest.fixture(scope="session")
def core_engine(pg):
    """The real schema with the demo seed, on the `core_app` role.

    `core_owner` runs the migrations, as the container start does; the seed and every request
    run as `core_app`.
    """
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    config.set_main_option("sqlalchemy.url", pg.url_for("core_owner").replace("%", "%%"))
    command.upgrade(config, "head")
    engine = make_engine(pg.url_for("core_app"))
    with engine.begin() as conn:
        seed.seed(conn, PASSWORD)
    yield engine
    engine.dispose()


@pytest.fixture
def db_app(core_engine):
    """Point the app's database dependency at the test database."""

    def connection():
        with core_engine.begin() as conn:
            yield conn

    app.dependency_overrides[get_conn] = connection
    app.dependency_overrides[get_db] = lambda: core_engine
    yield app
    # The database is shared by the suite. An access change stamps its user (#251), and a token
    # the next test mints within the same second would be stale; clear the stamps.
    with core_engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET access_changed_at = NULL WHERE access_changed_at IS NOT NULL")
        )


@pytest.fixture
def login_as(db_app):
    """Log in through the real endpoint and return a client carrying the issued token."""

    def factory(username: str) -> TestClient:
        response = TestClient(db_app).post(
            "/v1/auth/login", json={"username": username, "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        token = response.json()["access_token"]
        return TestClient(db_app, headers={"Authorization": f"Bearer {token}"})

    return factory
