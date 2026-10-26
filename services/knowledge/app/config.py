from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KNOWLEDGE_", env_file=".env", extra="ignore")

    # Ingestion and approval connect read-write; the retrieval path connects read-only
    # (ADR-0003). Both URLs stay empty until the database layer lands.
    database_url_rw: str = ""
    database_url_ai_ro: str = ""

    gateway_url: str = "http://ai-gateway:8003"

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
