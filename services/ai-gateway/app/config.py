from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that ship in the repo or in `.env.example`. Any deployment that is not `dev` refuses them.
KNOWN_DEFAULT_SECRETS = frozenset({"dev-only-secret-change-me-0123456789"})
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATEWAY_", env_file=".env", extra="ignore")

    # `prod` unless GATEWAY_ENV says `dev`: a forgotten variable fails safe.
    env: Literal["dev", "prod"] = "prod"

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
    request_timeout_s: float = 300.0  # CPU inference loads and runs slowly

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )

    @model_validator(mode="after")
    def _refuse_known_secrets_outside_dev(self) -> "Settings":
        if self.env != "dev" and (
            self.jwt_secret in KNOWN_DEFAULT_SECRETS or len(self.jwt_secret) < MIN_SECRET_LENGTH
        ):
            raise ValueError(
                f"JWT_SECRET must be a private value of {MIN_SECRET_LENGTH}+ characters "
                "when GATEWAY_ENV is not dev"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
