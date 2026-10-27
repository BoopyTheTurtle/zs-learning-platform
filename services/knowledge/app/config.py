from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that ship in the repo or in `.env.example`. Any deployment that is not `dev` refuses them.
KNOWN_DEFAULT_SECRETS = frozenset({"dev-only-secret-change-me-0123456789"})
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KNOWLEDGE_", env_file=".env", extra="ignore")

    # `prod` unless KNOWLEDGE_ENV says `dev`: a forgotten variable fails safe.
    env: Literal["dev", "prod"] = "prod"

    # Ingestion and approval connect read-write; the retrieval path connects read-only
    # (ADR-0003). Both URLs stay empty until the database layer lands.
    database_url_rw: str = ""
    database_url_ai_ro: str = ""

    gateway_url: str = "http://ai-gateway:8003"

    # Ingestion. Each adapter is chosen by name, so a ClamAV or S3-compatible adapter drops in
    # by configuration (principle 3).
    scanner: str = "eicar-stub"
    blob_store: str = "local"
    blob_dir: str = "/var/lib/knowledge/blobs"
    max_upload_bytes: int = 25 * 1024 * 1024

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
                "when KNOWLEDGE_ENV is not dev"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
