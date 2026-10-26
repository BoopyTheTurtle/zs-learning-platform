from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CORE_", env_file=".env", extra="ignore")

    database_url: str = ""
    knowledge_url: str = "http://knowledge:8002"
    gateway_url: str = "http://ai-gateway:8003"

    token_ttl_s: int = 900

    # Dev identity provider only (ADR-0006). All seeded users share this password.
    dev_user_password: str = Field(default="change-me-dev", validation_alias="DEV_USER_PASSWORD")

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
