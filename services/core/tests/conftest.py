import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app

SECRET = "test-secret-test-secret-test-secret-0123"
PASSWORD = "test-password"


@pytest.fixture(autouse=True)
def settings_override():
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, dev_user_password=PASSWORD
    )
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client_as():
    def factory(sub: str, *roles: str) -> TestClient:
        token = jwt.encode({"sub": sub, "roles": list(roles)}, SECRET, algorithm="HS256")
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})

    return factory
