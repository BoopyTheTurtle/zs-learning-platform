import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings, get_settings

SECRET = "test-secret-test-secret-test-secret-0123"

# Tests that build Settings from the environment run as a dev deployment.
os.environ.setdefault("GATEWAY_ENV", "dev")


def make_token(sub: str = "service:core", roles: tuple[str, ...] = ("service",), **claims) -> str:
    """A valid token of a listed service: signed with the test secret, with iat and exp."""
    now = int(time.time())
    payload = {"sub": sub, "roles": list(roles), "iat": now, "exp": now + 300, **claims}
    return jwt.encode(payload, SECRET, algorithm="HS256")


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
