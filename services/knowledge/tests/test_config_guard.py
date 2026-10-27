"""SEC-03, SEC-24: outside dev, knowledge refuses to start with a known or weak secret."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import KNOWN_DEFAULT_SECRETS, Settings, get_settings
from app.main import app

GOOD_SECRET = "a-private-secret-of-more-than-32-characters"


def test_env_defaults_to_prod(monkeypatch):
    monkeypatch.delenv("KNOWLEDGE_ENV", raising=False)
    assert Settings(jwt_secret=GOOD_SECRET).env == "prod"


def test_a_private_secret_passes_in_prod():
    Settings(env="prod", jwt_secret=GOOD_SECRET)


@pytest.mark.parametrize("secret", sorted(KNOWN_DEFAULT_SECRETS) + ["short-secret", ""])
def test_prod_refuses_a_known_or_short_jwt_secret(secret):
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(env="prod", jwt_secret=secret)


def test_prod_refuses_the_shipped_default():
    with pytest.raises(ValidationError):
        Settings(env="prod")


def test_dev_accepts_the_shipped_default():
    assert Settings(env="dev").jwt_secret in KNOWN_DEFAULT_SECRETS


def test_the_environment_variable_selects_the_mode(monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_ENV", "prod")
    monkeypatch.setenv("JWT_SECRET", "dev-only-secret-change-me-0123456789")
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings()
    monkeypatch.setenv("KNOWLEDGE_ENV", "dev")
    Settings()


def test_the_service_refuses_to_start_with_the_shipped_defaults(monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_ENV", "prod")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError):
            with TestClient(app):
                pass
    finally:
        get_settings.cache_clear()
