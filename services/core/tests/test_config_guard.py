"""SEC-03, SEC-24: outside dev, core refuses to start with a known or weak secret."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import KNOWN_DEFAULT_PASSWORDS, KNOWN_DEFAULT_SECRETS, Settings, get_settings
from app.main import app

GOOD_SECRET = "a-private-secret-of-more-than-32-characters"
GOOD_PASSWORD = "a-private-demo-password"


def test_env_defaults_to_prod(monkeypatch):
    monkeypatch.delenv("CORE_ENV", raising=False)
    assert Settings(jwt_secret=GOOD_SECRET, dev_user_password=GOOD_PASSWORD).env == "prod"


def test_a_private_secret_and_password_pass_in_prod():
    Settings(env="prod", jwt_secret=GOOD_SECRET, dev_user_password=GOOD_PASSWORD)


@pytest.mark.parametrize("secret", sorted(KNOWN_DEFAULT_SECRETS) + ["short-secret", ""])
def test_prod_refuses_a_known_or_short_jwt_secret(secret):
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(env="prod", jwt_secret=secret, dev_user_password=GOOD_PASSWORD)


@pytest.mark.parametrize("password", sorted(KNOWN_DEFAULT_PASSWORDS))
def test_prod_refuses_a_known_dev_user_password(password):
    with pytest.raises(ValidationError, match="DEV_USER_PASSWORD"):
        Settings(env="prod", jwt_secret=GOOD_SECRET, dev_user_password=password)


def test_prod_refuses_the_shipped_defaults():
    with pytest.raises(ValidationError):
        Settings(env="prod")


def test_dev_accepts_the_shipped_defaults():
    assert Settings(env="dev").jwt_secret in KNOWN_DEFAULT_SECRETS


def test_the_environment_variable_selects_the_mode(monkeypatch):
    monkeypatch.setenv("CORE_ENV", "prod")
    monkeypatch.setenv("JWT_SECRET", "dev-only-secret-change-me-0123456789")
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings()
    monkeypatch.setenv("CORE_ENV", "dev")
    Settings()


def test_an_unknown_env_value_is_an_error():
    with pytest.raises(ValidationError):
        Settings(env="staging", jwt_secret=GOOD_SECRET)


def test_the_service_refuses_to_start_with_the_shipped_defaults(monkeypatch):
    monkeypatch.setenv("CORE_ENV", "prod")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError):
            with TestClient(app):
                pass
    finally:
        get_settings.cache_clear()


def test_aut02_an_empty_draft_effort_means_unset_and_the_budget_fits_a_reasoning_model():
    settings = Settings(env="dev", question_draft_reasoning_effort="")
    assert settings.question_draft_reasoning_effort is None
    assert settings.question_draft_max_tokens >= 12000
    low = Settings(env="dev", question_draft_reasoning_effort="low")
    assert low.question_draft_reasoning_effort == "low"
