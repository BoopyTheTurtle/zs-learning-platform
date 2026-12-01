from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app import lti_config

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
    # The tutor's answer waits for knowledge, which waits for the local model (#229).
    tutor_answer_timeout_s: float = Field(default=300.0, gt=0)
    # Core deletes a tutor conversation not asked in for this many days (open point with the
    # customer, #211). Only the learner reads a conversation.
    tutor_retention_days: int = Field(default=180, ge=1)
    # The most characters a written (free-text) answer may hold (LRN-14, #232). The submit route
    # refuses a longer one and the attempt tells the web the value (`answer_max_chars`).
    answer_max_chars: int = Field(default=6000, ge=1)

    token_ttl_s: int = 900
    # A refresh never carries a session past this age, counted from the password sign-in.
    session_max_s: int = Field(default=8 * 3600, ge=1)

    # Services that may report audit events (`POST /v1/audit/events`), comma-separated. Their
    # tokens must expire within `service_token_max_ttl_s` of issue.
    audit_services: str = "service:knowledge"
    service_token_max_ttl_s: int = Field(default=300, ge=1)

    def audit_service_set(self) -> frozenset[str]:
        return frozenset(s.strip() for s in self.audit_services.split(",") if s.strip())

    # Services that may read a user's access-changed stamp (`GET /v1/users/{id}/access-stamp`,
    # #251), comma-separated, with tokens of audience `core.access` and the same short lifetime.
    access_stamp_services: str = "service:knowledge"

    def access_stamp_service_set(self) -> frozenset[str]:
        return frozenset(s.strip() for s in self.access_stamp_services.split(",") if s.strip())

    # Default pass mark of a module test (LRN-09). A test with a stored pass mark uses its own
    # (`PATCH /v1/tests/{test_id}`, #109).
    module_pass_mark_percent: int = Field(default=80, ge=0, le=100)

    # AI question drafting (#102, AUT-02). The model and provider are the gateway's configuration;
    # core names neither. The number per module is a setting, split into choice and free text.
    question_draft_count: int = Field(default=8, ge=1, le=20)
    question_draft_free_text: int = Field(default=2, ge=0)
    question_prompt_version: str = (
        "v5"  # the newest; a test keeps it equal to question_prompts.NEWEST
    )
    # AI summary and key terms of a module (#243, AUT-03). The prompt version is a setting; the
    # model and provider are the gateway's.
    summary_prompt_version: str = "v1"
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

    # Practice (#225): how many questions a session draws when the learner names no count.
    practice_question_count: int = Field(default=5, ge=1, le=20)
    # The level rule (#226, LRN-05): this many right answers in a row at the learner's level
    # raise it by one, and this many wrong ones in a row lower it by one.
    practice_level_up_run: int = Field(default=3, ge=1)
    practice_level_down_run: int = Field(default=3, ge=1)
    # The model-written nudge of hint step 1 (#227): one sentence, so the budget is small. A
    # reasoning model spends part of it on thinking.
    hint_max_tokens: int = Field(default=400, ge=50)

    # Dev identity provider only (ADR-0006). All seeded users share this password.
    dev_user_password: str = Field(default="change-me-dev", validation_alias="DEV_USER_PASSWORD")

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )

    # LTI 1.3 tool (#257, ADR-0006): the platforms that may launch core, as a JSON list in the
    # variable, in a file, or both. Empty means off: every `/v1/lti` route answers 404. The shape
    # of one registration is `app.lti_config.Registration`; the operator's guide is
    # docs/integration/lti-tool-setup.md.
    lti_registrations: Annotated[list[lti_config.Registration], NoDecode] = []
    lti_registrations_file: str = ""
    # Where browsers reach core and the web app from outside, without a trailing slash.
    lti_tool_url: str = ""
    lti_web_url: str = ""
    # Our RSA signing key as PEM text, or the path of a PEM file. A deployment secret, never in
    # git. `dev` generates one per process when both are empty.
    lti_private_key: str = ""
    lti_private_key_file: str = ""
    # Public keys we no longer sign with, as a PEM file: they stay in our key set after a rotation.
    lti_retired_public_keys_file: str = ""
    # A stand-in platform for demos (#258, `app.lti_dev_platform`): a page of launch links and
    # its own registration. `dev` only; any other deployment refuses to start with it.
    lti_dev_platform: bool = False
    # Where core reaches itself, for the stand-in's token and score endpoints (#260): core's
    # worker posts scores to its own process, never through the browser's address.
    lti_dev_platform_internal_url: str = "http://127.0.0.1:8001"
    # The worker of the LTI services (#260, `app.lti_worker`): every so many seconds core sends
    # the scores that wait in the outbox. 0 turns the loop off; `python -m app.lti_worker` then
    # runs one pass by hand. The loop starts only when a registration exists.
    lti_worker_interval_s: int = Field(default=60, ge=0)
    # After this many failed tries a score post is `failed` and waits for no further retry.
    lti_grade_max_tries: int = Field(default=6, ge=1, le=20)
    # The roster sync (#261, `app.lti_roster`): the worker reads a course's members again once
    # its last try is this many seconds old, and at its next pass after an instructor's launch.
    # 0: only an instructor's launch, or `python -m app.lti_worker rosters --every`, syncs.
    lti_roster_interval_s: int = Field(default=900, ge=0)

    # Learning events as xAPI statements (#263, `app.xapi`). Off while the endpoint is empty:
    # nothing is queued and nothing is sent. The store is outside core's networks, so the
    # operator opens a route to it by hand; closed mode has none. The key and secret are the
    # store's Basic credentials. The salt keys the learner pseudonym in every statement: keep
    # it private and never change it, or one learner becomes two. The worker is `app.lti_worker`.
    xapi_endpoint: str = ""
    xapi_key: str = ""
    xapi_secret: str = ""
    xapi_actor_salt: str = ""
    xapi_actor_homepage: str = "urn:zs:learner"
    # After this many failed tries a statement is `failed` and waits for no further retry.
    xapi_max_tries: int = Field(default=6, ge=1, le=20)

    # Suggestions of what to fix (#248, ANA-03). The job raises one when a number passes its
    # threshold with at least the minimum sample, never below it. A person decides every one.
    suggestion_min_answers: int = Field(default=20, ge=1)
    suggestion_miss_rate_percent: int = Field(default=60, ge=1, le=100)
    suggestion_min_ai_grades: int = Field(default=10, ge=1)
    suggestion_override_rate_percent: int = Field(default=30, ge=1, le=100)
    suggestion_dead_min_answers: int = Field(default=50, ge=1)
    suggestion_dead_share_percent: int = Field(default=2, ge=1, le=100)  # chosen in under this
    suggestion_topic_min_refusals: int = Field(default=5, ge=1)
    suggestion_topic_window_days: int = Field(default=30, ge=1)
    # The job's loop: every so many seconds core raises suggestions. 0 turns the loop off;
    # `python -m app.suggestions_job` then runs one pass by hand.
    suggestion_job_interval_s: int = Field(default=3600, ge=0)

    @field_validator("lti_registrations", mode="before")
    @classmethod
    def _registrations_from_json(cls, value):
        return lti_config.decode(value)

    @model_validator(mode="after")
    def _xapi_is_complete(self) -> "Settings":
        self.xapi_endpoint = self.xapi_endpoint.strip().rstrip("/")
        if self.xapi_endpoint:
            if not lti_config.is_http_url(self.xapi_endpoint):
                raise ValueError("CORE_XAPI_ENDPOINT must be an http(s) URL")
            if len(self.xapi_actor_salt) < 16:
                raise ValueError("CORE_XAPI_ACTOR_SALT must hold 16+ characters with an endpoint")
        return self

    @model_validator(mode="after")
    def _lti_is_complete(self) -> "Settings":
        self.lti_registrations = lti_config.with_file(
            self.lti_registrations, self.lti_registrations_file
        )
        self.lti_tool_url = self.lti_tool_url.rstrip("/")
        self.lti_web_url = self.lti_web_url.rstrip("/")
        if self.lti_dev_platform:
            if self.env != "dev":
                raise ValueError("CORE_LTI_DEV_PLATFORM is allowed only when CORE_ENV is dev")
            if not lti_config.is_http_url(self.lti_tool_url):
                raise ValueError("CORE_LTI_TOOL_URL must be set with CORE_LTI_DEV_PLATFORM")
            from app import lti_dev_platform  # late: that module reads this one

            self.lti_registrations = [
                *self.lti_registrations,
                lti_dev_platform.registration(
                    self.lti_tool_url, self.lti_dev_platform_internal_url.rstrip("/")
                ),
            ]
        lti_config.check(
            self.lti_registrations,
            tool_url=self.lti_tool_url,
            web_url=self.lti_web_url,
            env=self.env,
            has_key=bool(self.lti_private_key or self.lti_private_key_file),
        )
        return self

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
