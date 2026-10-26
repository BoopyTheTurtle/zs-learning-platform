from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATEWAY_", env_file=".env", extra="ignore")

    # Provider selection. "mock" serves tests and offline demos; "openai_compatible" speaks
    # to Ollama, llama.cpp, vLLM, or any hosted API with the same wire format.
    provider: str = "mock"
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    chat_model: str = "chat-default"
    embedding_model: str = "embed-default"
    config_version: str = "dev-1"

    # Where the provider runs decides which data classifications may reach it.
    provider_locality: str = "local"  # local | private_cloud | public_cloud

    max_tokens_per_request: int = 4096
    request_timeout_s: float = 120.0

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
