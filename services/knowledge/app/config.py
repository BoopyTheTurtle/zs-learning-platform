from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ingestion.zipguard import ZipBudget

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
    # One budget for every ZIP container: total unpacked size, member count, compression ratio.
    zip_max_uncompressed_bytes: int = 200 * 1024 * 1024
    zip_max_members: int = 2000
    zip_max_ratio: float = 200.0
    # Extraction runs in a child process under a wall-clock limit, so a hostile file cannot
    # stall the service. Zero disables the child (tests and debugging only).
    extract_timeout_s: float = 30.0
    extract_memory_mb: int = 1024  # address-space cap for the child, where the OS supports it
    max_units: int = 50_000  # headings and paragraphs per document

    def zip_budget(self) -> ZipBudget:
        return ZipBudget(self.zip_max_uncompressed_bytes, self.zip_max_members, self.zip_max_ratio)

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
