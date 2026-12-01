"""Platform registrations for the LTI 1.3 tool (#257, ADR-0006, PRN-01).

A registration is configuration, not data: the operator writes it, core reads it at start. It
names no product. Any platform that speaks LTI 1.3 registers the same way, and several may sit
side by side. With none configured the tool is off.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LIS_MEMBERSHIP = "http://purl.imsglobal.org/vocab/lis/v2/membership#"

# A table that leaves `roles` out maps the two course roles and nothing else. Content owners and
# administrators come from a launch only when the operator writes that line.
DEFAULT_ROLES = {
    LIS_MEMBERSHIP + "Learner": "learner",
    LIS_MEMBERSHIP + "Instructor": "instructor",
}

HOST_PATTERN = r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?(:[0-9]{1,5})?$"

# `medical_reviewer` is absent on purpose: a launch never grants it.
MappedRole = Literal["learner", "instructor", "content_owner", "admin"]


def is_http_url(value: str) -> bool:
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc) and " " not in value


class Registration(BaseModel):
    """One platform that may launch core. Keyed by `issuer` and `client_id`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Our own short name for the registration. Users, groups, and audit entries carry it.
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")
    issuer: str = Field(min_length=1, max_length=500)
    client_id: str = Field(min_length=1, max_length=200)
    deployment_ids: list[str] = Field(min_length=1)
    auth_login_url: str
    # The platform's public keys: fetched from `key_set_url`, or given inline in `keys` (JWKs),
    # which needs no call at all.
    key_set_url: str | None = None
    keys: list[dict[str, Any]] = []
    # The platform's access-token endpoint, for grade return and roster sync (#260, #261).
    token_url: str | None = None
    # Further hosts (`host` or `host:port`) of the platform's grade and roster services, when
    # they sit on another host than the issuer and the three URLs above. Core calls no service
    # endpoint outside these hosts (`app.lti_services.allowed_hosts`).
    service_hosts: list[Annotated[str, Field(pattern=HOST_PATTERN)]] = []
    roles: dict[str, MappedRole] = DEFAULT_ROLES
    presentation: Literal["frame", "new_tab"] = "frame"

    @field_validator("auth_login_url", "key_set_url", "token_url")
    @classmethod
    def _is_a_url(cls, value: str | None) -> str | None:
        if value is not None and not is_http_url(value):
            raise ValueError("must be an http or https URL")
        return value

    @model_validator(mode="after")
    def _has_keys(self) -> Registration:
        if not self.key_set_url and not self.keys:
            raise ValueError("a registration needs key_set_url or keys")
        return self


def decode(value: Any) -> Any:
    """The environment gives JSON text; an empty variable means no registration."""
    if isinstance(value, str):
        return json.loads(value) if value.strip() else []
    return value


def with_file(registrations: list[Registration], path: str) -> list[Registration]:
    """Add the registrations of a JSON file (a list) to those of the environment."""
    if not path:
        return registrations
    loaded = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(loaded, list):
        raise ValueError("CORE_LTI_REGISTRATIONS_FILE must hold a JSON list")
    return [*registrations, *(Registration.model_validate(item) for item in loaded)]


def check(
    registrations: list[Registration], *, tool_url: str, web_url: str, env: str, has_key: bool
) -> None:
    """Refuse a set of registrations that could not work, at start and not at the first launch."""
    if not registrations:
        return
    ids = [registration.id for registration in registrations]
    pairs = [(registration.issuer, registration.client_id) for registration in registrations]
    if len(set(ids)) != len(ids):
        raise ValueError("two LTI registrations share an id")
    if len(set(pairs)) != len(pairs):
        raise ValueError("two LTI registrations share an issuer and client_id")
    if not is_http_url(tool_url):
        raise ValueError("CORE_LTI_TOOL_URL must be the public URL of core when LTI is on")
    if not is_http_url(web_url):
        raise ValueError("CORE_LTI_WEB_URL must be the public URL of the web app when LTI is on")
    if env != "dev" and not has_key:
        raise ValueError(
            "CORE_LTI_PRIVATE_KEY or CORE_LTI_PRIVATE_KEY_FILE must supply the signing key "
            "when LTI is on and CORE_ENV is not dev"
        )


def find(
    registrations: list[Registration], issuer: str, client_id: str | None
) -> Registration | None:
    """The registration of an issuer; `client_id` chooses when the issuer has several."""
    matches = [registration for registration in registrations if registration.issuer == issuer]
    if client_id is not None:
        matches = [registration for registration in matches if registration.client_id == client_id]
    return matches[0] if len(matches) == 1 else None
