"""Knowledge's one door to core (ADR-0002): audit events, the AI switch, and access stamps.

Knowledge never touches core's tables. It reports audit events to `POST /v1/audit/events`, asks
`GET /v1/ai/status` whether the AI is switched on, and reads a user's access-changed stamp at
`GET /v1/users/{user_id}/access-stamp` (#251, #252). Every call signs as `service:knowledge` with a
short-lived token. The audit call's token has the audience `core.audit` and the stamp call's
`core.access`, so each works at its own door only (contract: core.openapi.yaml, #86).
"""

import datetime as dt
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Protocol
from urllib.parse import quote

import httpx
import jwt
from fastapi import Depends, HTTPException

from app.audit import AuditEvent
from app.config import Settings, get_settings
from app.errors import error

log = logging.getLogger("knowledge.core")

TOKEN_TTL_S = 300  # core refuses a service token that lives longer
AUDIT_AUDIENCE = "core.audit"
ACCESS_AUDIENCE = "core.access"
# Detail keys core's contract does not list yet. Core refuses an event that carries an unlisted
# key, so they stay out of the report until the contract names them; the `log` sink keeps them.
NOT_IN_CORE_CONTRACT: frozenset[str] = frozenset()


def _headers(settings: Settings, audience: str | None = None) -> dict[str, str]:
    """Only the audit and the access-stamp doors take a token with an audience; core's other
    routes refuse one."""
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


@dataclass(frozen=True)
class Stamp:
    changed_at: float | None  # epoch seconds; None when the user's access never changed
    active: bool


class CoreAccessStamps:
    """Refuses a person's token that predates their access-changed stamp (SEC-03, SEC-19).

    A stamp is cached per user for `access_stamp_cache_s` (2 seconds by default), so a removed
    member loses access within that time. When core cannot be asked, or answers anything but the
    stamp or 404, the request fails closed: 503 `access_check_unavailable`. A failure is not
    cached. A `sub` core does not know (404) has no stamp, as in core itself: core issues tokens
    only to users, so such a token comes from a service or a test, and its claims are all it has.
    """

    MAX_ENTRIES = 10_000

    def __init__(self, settings: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        self.settings = settings
        self._clock = clock
        self._cache: dict[str, tuple[float, Stamp | None]] = {}

    def stamp(self, sub: str) -> Stamp | None:
        now = self._clock()
        held = self._cache.get(sub)
        if held is not None and now - held[0] < self.settings.access_stamp_cache_s:
            return held[1]
        found = self._ask(sub)
        if len(self._cache) >= self.MAX_ENTRIES:
            self._cache.clear()
        self._cache[sub] = (now, found)
        return found

    def _ask(self, sub: str) -> Stamp | None:
        url = self.settings.core_url.rstrip("/") + f"/v1/users/{quote(sub, safe='')}/access-stamp"
        try:
            response = httpx.get(
                url,
                headers=_headers(self.settings, audience=ACCESS_AUDIENCE),
                timeout=self.settings.core_timeout_s,
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            body = response.json()
            active = body["active"]
            changed = body["access_changed_at"]
            if not isinstance(active, bool) or not (changed is None or isinstance(changed, str)):
                raise ValueError("malformed stamp")
            at = None
            if changed is not None:
                parsed = dt.datetime.fromisoformat(changed)
                if parsed.tzinfo is None:
                    raise ValueError("stamp without a time zone")
                at = parsed.timestamp()
            return Stamp(at, active)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.warning("access stamp unreadable, refusing the request: %s", type(exc).__name__)
            raise error(
                503,
                "access_check_unavailable",
                "Access cannot be checked right now. Try again shortly.",
            ) from exc

    def refuse_stale(self, sub: str, issued_at: int | float) -> None:
        found = self.stamp(sub)
        if found is None:
            return
        if not found.active:
            raise HTTPException(status_code=401, detail="invalid token")
        if found.changed_at is not None and issued_at < found.changed_at:
            raise error(401, "token_stale", "The token predates a change of your access.")


_stamp_readers: dict[str, CoreAccessStamps] = {}


def access_stamps(settings: Settings) -> CoreAccessStamps:
    """One reader per core address, so the cache outlives a request."""
    key = settings.core_url
    if key not in _stamp_readers:
        _stamp_readers[key] = CoreAccessStamps(settings)
    return _stamp_readers[key]
