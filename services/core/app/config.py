from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that ship in the repo or in `.env.example`. Any deployment that is not `dev` refuses them.
KNOWN_DEFAULT_SECRETS = frozenset({"dev-only-secret-change-me-0123456789"})
KNOWN_DEFAULT_PASSWORDS = frozenset({"change-me-dev", "dev-user-password"})
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CORE_", env_file=".env", extra="ignore")

    # `prod` unless CORE_ENV says `dev`: a forgotten variable fails safe.
    env: Literal["dev", "prod"] = "prod"

    # The serving connection, as `core_app`.
    database_url: str = ""
    # The migration connection, as `core_owner`, which owns the schema. Only `alembic` reads it;
    # the serving process never opens it (SEC-25).
    migration_database_url: str = ""
    knowledge_url: str = "http://knowledge:8002"
    gateway_url: str = "http://ai-gateway:8003"
    knowledge_timeout_s: float = Field(default=5.0, gt=0)
    # Local CPU inference loads and runs slowly, so the wait is long.
    gateway_timeout_s: float = Field(default=300.0, gt=0)
    ai_grading_max_tokens: int = Field(default=600, ge=100)

    token_ttl_s: int = 900
    # A refresh never carries a session past this age, counted from the password sign-in.
    session_max_s: int = Field(default=8 * 3600, ge=1)

    # Services that may report audit events (`POST /v1/audit/events`), comma-separated. Their
    # tokens must expire within `service_token_max_ttl_s` of issue.
    audit_services: str = "service:knowledge"
    service_token_max_ttl_s: int = Field(default=300, ge=1)

    def audit_service_set(self) -> frozenset[str]:
        return frozenset(s.strip() for s in self.audit_services.split(",") if s.strip())

    # Where the content loader reads course files (ADR-0010). Compose mounts ./content here.
    content_dir: str = "/content"

    # Lesson test rules R1 and R2 (spec 7, LRN-09). Configuration, not constants.
    quiz_pass_mark_percent: int = Field(default=80, ge=0, le=100)
    quiz_critical_must_pass: bool = True  # R1: every critical question right
    quiz_retry_questions: int = Field(default=3, ge=1)  # R2: new questions after a fail
    # Pass mark of a retry. Lower than the first attempt's, so three questions need two right.
    quiz_retry_pass_mark_percent: int = Field(default=67, ge=0, le=100)
    # Questions in a first attempt. Every critical question is in, even past this number.
    quiz_test_size: int = Field(default=6, ge=1)

    # Default pass mark of a module test (LRN-09). A test with a stored pass mark uses its own
    # (`PATCH /v1/tests/{test_id}`, #109).
    module_pass_mark_percent: int = Field(default=80, ge=0, le=100)

    # AI question drafting (#102, AUT-02). The model and provider are the gateway's configuration;
    # core names neither. The number per module is a setting, split into choice and free text.
    question_draft_count: int = Field(default=8, ge=1, le=20)
    question_draft_free_text: int = Field(default=2, ge=0)
    question_prompt_version: str = "v1"
    # A reasoning model spends part of the budget on thinking before the answer; 4096 ran out on a
    # module of eight questions. The gateway's own ceiling (GATEWAY_MAX_TOKENS_PER_REQUEST) must be
    # at least this.
    question_draft_max_tokens: int = Field(default=12000, ge=256)
    # Characters of deck text sent in one prompt. Pages beyond the budget are left out.
    question_draft_max_chars: int = Field(default=24000, ge=1000)
    # Unset by default: a local model that cannot think rejects the option (HTTP 400). Which values
    # a hosted reasoning model accepts varies; the showcase overlay sets `low`.
    question_draft_reasoning_effort: Literal["none", "low", "medium", "high"] | None = None

    # Rule R7 (spec 7, LRN-03): wrong answers on one topic that put it on the weak list.
    weak_topic_misses: int = Field(default=2, ge=1)

    # Dev identity provider only (ADR-0006). All seeded users share this password.
    dev_user_password: str = Field(default="change-me-dev", validation_alias="DEV_USER_PASSWORD")

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )

    @field_validator("question_draft_reasoning_effort", mode="before")
    @classmethod
    def _empty_effort_means_unset(cls, value):
        """An empty variable (as compose passes when none is configured) means no effort."""
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _draft_split_fits(self) -> "Settings":
        if self.question_draft_free_text > self.question_draft_count:
            raise ValueError("CORE_QUESTION_DRAFT_FREE_TEXT may not exceed the draft count")
        return self

    @model_validator(mode="after")
    def _refuse_known_secrets_outside_dev(self) -> "Settings":
        if self.env == "dev":
            return self
        if self.jwt_secret in KNOWN_DEFAULT_SECRETS or len(self.jwt_secret) < MIN_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET must be a private value of {MIN_SECRET_LENGTH}+ characters "
                "when CORE_ENV is not dev"
            )
        if self.dev_user_password in KNOWN_DEFAULT_PASSWORDS:
            raise ValueError(
                "DEV_USER_PASSWORD must not be a known default when CORE_ENV is not dev"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
