import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from tests import pg as pg_helper

SECRET = "test-secret-test-secret-test-secret-0123"

# Tests that build Settings from the environment run as a dev deployment.
os.environ.setdefault("KNOWLEDGE_ENV", "dev")


def make_token(sub: str, *roles: str, **claims) -> str:
    """A valid token: signed with the test secret, with iat and exp."""
    now = int(time.time())
    payload = {"sub": sub, "roles": list(roles), "iat": now, "exp": now + 300, **claims}
    return jwt.encode(payload, SECRET, algorithm="HS256")


@pytest.fixture(autouse=True)
def settings_override():
    app.dependency_overrides[get_settings] = lambda: Settings(jwt_secret=SECRET)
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
