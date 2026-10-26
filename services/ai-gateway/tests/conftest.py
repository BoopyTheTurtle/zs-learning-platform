import jwt
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings, get_settings

SECRET = "test-secret-test-secret-test-secret-0123"


def make_token(sub: str = "service:core", roles: tuple[str, ...] = ("ai_service",)) -> str:
    return jwt.encode({"sub": sub, "roles": list(roles)}, SECRET, algorithm="HS256")


@pytest.fixture
def make_client():
    def factory(**overrides) -> TestClient:
        settings = Settings(jwt_secret=SECRET, provider="mock", **overrides)
        main.app.dependency_overrides[get_settings] = lambda: settings
        main._provider = None
        return TestClient(main.app, headers={"Authorization": f"Bearer {make_token()}"})

    yield factory
    main.app.dependency_overrides.clear()
    main._provider = None
