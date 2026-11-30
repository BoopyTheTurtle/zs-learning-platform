import ipaddress
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that ship in the repo or in `.env.example`. Any deployment that is not `dev` refuses them.
KNOWN_DEFAULT_SECRETS = frozenset({"dev-only-secret-change-me-0123456789"})
MIN_SECRET_LENGTH = 32


def is_local_host(host: str | None) -> bool:
    """True for hosts that stay inside the machine or the compose network: localhost, loopback
    and private addresses, and single-label service names such as `ollama`."""
    if not host:
        return False
    if host == "localhost" or host.endswith((".local", ".internal")) or "." not in host:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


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

    # Hosted showcase exception (ADR-0014): a hosted provider is refused unless this flag is set,
    # the host is on the allow-list, and an API key exists. Public content only, enforced by the
    # classification policy. Never in prod.
    hosted_showcase: bool = False
    external_hosts: str = ""  # comma-separated allow-list, for example "api.mistral.ai"

    # Default reasoning effort for providers that support it; a caller may override per request.
    # Which values a provider accepts varies by model (some reject `none`, some reject `low`):
    # the provider's HTTP 400 comes back in the gateway's 502 detail.
    reasoning_effort: Literal["none", "low", "medium", "high"] | None = None

    # Ceiling on a request's `max_tokens` and the default when a caller sets none (NFR-10). A
    # reasoning model spends part of it on thinking before the answer, so it is generous.
    max_tokens_per_request: int = 16000
    # Read provider answers as a stream and fold them into one completion, so a long generation is
    # not cut by a provider's idle-connection limit. Off only for a server that mishandles streams.
    stream_upstream: bool = True
    request_timeout_s: float = 300.0  # CPU inference loads and runs slowly

    # The services the gateway answers (SEC-08): comma-separated token subjects. A caller needs the
    # `service` role and a `sub` equal to one entry; a new service gets access here, on purpose.
    allowed_callers: str = "service:core,service:knowledge"

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )

    @property
    def caller_list(self) -> frozenset[str]:
        return frozenset(c.strip() for c in self.allowed_callers.split(",") if c.strip())

    @field_validator("reasoning_effort", mode="before")
    @classmethod
    def _empty_effort_means_unset(cls, value):
        """An empty variable (as compose passes when none is configured) means no default."""
        return None if isinstance(value, str) and not value.strip() else value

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

    @model_validator(mode="after")
    def _keep_data_inside_its_locality(self) -> "Settings":
        """A provider URL must match its locality; hosted use needs the showcase gate."""
        if self.provider == "mock":
            return self
        host = urlparse(self.base_url).hostname
        if self.provider_locality == "local":
            if not is_local_host(host):
                raise ValueError(
                    f"GATEWAY_PROVIDER_LOCALITY is local but GATEWAY_BASE_URL points at '{host}': "
                    "data would leave the machine"
                )
            return self
        if self.env == "prod":
            raise ValueError(
                "hosted providers are not allowed when GATEWAY_ENV is prod (ADR-0014): "
                "production runs on local or private infrastructure"
            )
        if not self.hosted_showcase:
            raise ValueError(
                f"GATEWAY_PROVIDER_LOCALITY={self.provider_locality} needs "
                "GATEWAY_HOSTED_SHOWCASE=true (the labeled showcase exception, ADR-0014)"
            )
        allowed = {h.strip().lower() for h in self.external_hosts.split(",") if h.strip()}
        if (host or "").lower() not in allowed:
            raise ValueError(
                f"GATEWAY_BASE_URL host '{host}' is not in GATEWAY_EXTERNAL_HOSTS; "
                "hosted calls go only to listed hosts"
            )
        if not self.api_key:
            raise ValueError("a hosted provider needs GATEWAY_API_KEY")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
