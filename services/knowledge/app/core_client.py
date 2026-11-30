"""Knowledge's one door to core (ADR-0002): audit events and the AI switch.

Knowledge never touches core's tables. It reports audit events to `POST /v1/audit/events` and asks
`GET /v1/ai/status` whether the AI is switched on. Both calls sign as `service:knowledge` with a
short-lived token whose audience is `core.audit`, so a token meant for the gateway cannot append
events and this one works nowhere else in core (contract: core.openapi.yaml, #86).
"""

import logging
import time
from collections.abc import Callable
from typing import Annotated, Protocol

import httpx
import jwt
from fastapi import Depends

from app.audit import AuditEvent
from app.config import Settings, get_settings
from app.errors import error

log = logging.getLogger("knowledge.core")

TOKEN_TTL_S = 300  # core refuses a service token that lives longer
AUDIT_AUDIENCE = "core.audit"
# Detail keys core's contract does not list yet. Core refuses an event that carries an unlisted
# key, so they stay out of the report until the contract names them; the `log` sink keeps them.
NOT_IN_CORE_CONTRACT = frozenset({"prompt_version"})


def _headers(settings: Settings, audience: str | None = None) -> dict[str, str]:
    """Only the audit endpoint takes a token with an audience; core's other routes refuse one."""
    now = int(time.time())
    claims = {
        "sub": "service:knowledge",
        "roles": ["service"],
        "iat": now,
        "exp": now + TOKEN_TTL_S,
    }
    if audience:
        claims["aud"] = audience
    token = jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


class CoreAuditSink:
    """Reports each event to core's hash-chained log. A failure raises; `emit_safely` logs it for
    replay, and the retry keeps `event_id`, so core records the event once."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def emit(self, event: AuditEvent) -> None:
        body = {
            "event_id": event.event_id,
            "action": event.action,
            "actor": event.actor,
            "target": event.target,
            "detail": {k: v for k, v in event.detail.items() if k not in NOT_IN_CORE_CONTRACT},
        }
        response = httpx.post(
            self.settings.core_url.rstrip("/") + "/v1/audit/events",
            json=body,
            headers=_headers(self.settings, audience=AUDIT_AUDIENCE),
            timeout=self.settings.core_timeout_s,
        )
        response.raise_for_status()


class AiSwitch(Protocol):
    def enabled(self) -> bool: ...


class CoreAiSwitch:
    """Asks core whether the AI is on. The answer is cached for a few seconds, and any failure
    reads as off: a switch that cannot be checked is not a licence to answer (SCN-06)."""

    def __init__(self, settings: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        self.settings = settings
        self._clock = clock
        self._checked_at: float | None = None
        self._enabled = False

    def enabled(self) -> bool:
        now = self._clock()
        if (
            self._checked_at is not None
            and now - self._checked_at < self.settings.ai_switch_cache_s
        ):
            return self._enabled
        try:
            response = httpx.get(
                self.settings.core_url.rstrip("/") + "/v1/ai/status",
                headers=_headers(self.settings),
                timeout=self.settings.core_timeout_s,
            )
            response.raise_for_status()
            self._enabled = response.json()["enabled"] is True
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.warning("AI switch unreadable, treating it as off: %s", type(exc).__name__)
            self._enabled = False
        self._checked_at = now
        return self._enabled


_switches: dict[str, CoreAiSwitch] = {}


def get_ai_switch(settings: Annotated[Settings, Depends(get_settings)]) -> AiSwitch:
    """One switch per core address, so the cache outlives a request."""
    key = settings.core_url
    if key not in _switches:
        _switches[key] = CoreAiSwitch(settings)
    return _switches[key]


def require_ai(switch: AiSwitch) -> None:
    if not switch.enabled():
        raise error(
            503,
            "ai_switched_off",
            "The AI is switched off. Lessons and tests keep working.",
        )
