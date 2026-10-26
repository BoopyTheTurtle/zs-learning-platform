import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from tests import pg as pg_helper

SECRET = "test-secret-test-secret-test-secret-0123"
PASSWORD = "test-password"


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
        token = jwt.encode({"sub": sub, "roles": list(roles)}, SECRET, algorithm="HS256")
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})

    return factory
