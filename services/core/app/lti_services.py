"""Calls core makes to an LTI platform's services (#260, #261, spec #216).

Grade return and roster sync are the only calls core starts towards a platform. Each goes
through one seam, `PlatformHttp`, which tests and closed-mode proofs replace, and each passes two
checks first:

- The URL's host is one the operator wrote into the registration (`allowed_hosts`). A launch
  names the service endpoints in its claims; this check keeps a forged or mistaken claim from
  pointing core at any other address.
- The call carries an access token from the registration's `token_url`, asked for by a
  client-credentials grant with a JWT that our key signs (RFC 7523, as LTI 1.3 security asks).
  A token is cached until shortly before it expires.

Nothing here follows a redirect, and nothing here logs a token.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
import jwt

from app import lti_keys
from app.config import Settings
from app.lti_config import Registration, is_http_url

log = logging.getLogger(__name__)

TIMEOUT_S = 10.0
ASSERTION_TTL_S = 60
TOKEN_MARGIN_S = 30
MAX_URL_LENGTH = 2000
ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"


@dataclass(frozen=True)
class Reply:
    """What a platform answered: the status, the JSON body (None when it is none), the headers."""

    status: int
    body: Any = None
    headers: dict[str, str] | None = None


# (method, url, headers, form fields or None, JSON body or None) -> Reply. It raises
# `PlatformUnreachable` when no answer came.
PlatformHttp = Callable[[str, str, dict[str, str], dict[str, str] | None, Any], Reply]


class PlatformUnreachable(Exception):
    """No answer: the connection failed or timed out."""


class TokenRefused(Exception):
    """The platform's token endpoint gave no access token."""


class HostNotAllowed(Exception):
    """The URL is not on a host of the registration: core does not call it."""


def send(
    method: str, url: str, headers: dict[str, str], form: dict[str, str] | None, body: Any
) -> Reply:
    """The real call. Tests never reach it."""
    try:
        response = httpx.request(
            method,
            url,
            headers=headers,
            data=form,
            json=body,
            timeout=TIMEOUT_S,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise PlatformUnreachable(type(exc).__name__) from exc
    try:
        parsed = response.json() if response.content else None
    except ValueError:
        parsed = None
    return Reply(response.status_code, parsed, dict(response.headers))


def get_platform_http() -> PlatformHttp:
    return send


# --- the allowed hosts -----------------------------------------------------------------------


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower()


def allowed_hosts(registration: Registration) -> frozenset[str]:
    """The hosts (with port, when the URL names one) core may call for this registration: those
    of its issuer, its three endpoint URLs, and the extra `service_hosts` the operator listed."""
    urls = (
        registration.issuer,
        registration.auth_login_url,
        registration.key_set_url,
        registration.token_url,
    )
    hosts = {_host(url) for url in urls if url and is_http_url(url)}
    hosts |= {host.lower() for host in registration.service_hosts}
    return frozenset(hosts)


def is_allowed(registration: Registration, url: Any) -> bool:
    """Whether a service URL from a launch claim, or from a platform's answer, may be called."""
    if not isinstance(url, str) or len(url) > MAX_URL_LENGTH or not is_http_url(url):
        return False
    parts = urlsplit(url)
    if parts.username is not None or parts.password is not None:
        return False  # `https://allowed.host@elsewhere/` names another host
    return parts.netloc.lower() in allowed_hosts(registration)


def require_allowed(registration: Registration, url: Any) -> str:
    if not is_allowed(registration, url):
        raise HostNotAllowed
    return url


# --- the access token ------------------------------------------------------------------------

_tokens: dict[tuple[str, str], tuple[float, str]] = {}
_lock = threading.Lock()


def forget_tokens(registration_id: str | None = None) -> None:
    with _lock:
        for key in [k for k in _tokens if registration_id in (None, k[0])]:
            del _tokens[key]


def _client_assertion(settings: Settings, registration: Registration) -> str:
    now = int(time.time())
    key = lti_keys.signing_key(settings)
    claims = {
        "iss": registration.client_id,
        "sub": registration.client_id,
        "aud": registration.token_url,
        "iat": now,
        "exp": now + ASSERTION_TTL_S,
        "jti": uuid.uuid4().hex,
    }
    kid = lti_keys.public_jwk(key.public_key())["kid"]
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def access_token(
    settings: Settings, registration: Registration, scopes: list[str], http: PlatformHttp
) -> str:
    """A bearer token of the platform for these scopes, from the cache or freshly asked for.

    Raises `TokenRefused` when the registration has no `token_url` or the platform says no, and
    `PlatformUnreachable` when it does not answer."""
    if not registration.token_url:
        raise TokenRefused
    scope = " ".join(sorted(set(scopes)))
    cache_key = (registration.id, scope)
    with _lock:
        cached = _tokens.get(cache_key)
    if cached is not None and time.monotonic() < cached[0]:
        return cached[1]
    form = {
        "grant_type": "client_credentials",
        "client_assertion_type": ASSERTION_TYPE,
        "client_assertion": _client_assertion(settings, registration),
        "scope": scope,
    }
    reply = http("POST", registration.token_url, {"Accept": "application/json"}, form, None)
    body = reply.body if isinstance(reply.body, dict) else {}
    token = body.get("access_token")
    if reply.status != 200 or not isinstance(token, str) or not token:
        log.warning("LTI token endpoint of %s answered %s", registration.id, reply.status)
        raise TokenRefused
    lifetime = body.get("expires_in")
    lifetime = lifetime if isinstance(lifetime, int | float) and lifetime > 0 else 0
    with _lock:
        _tokens[cache_key] = (time.monotonic() + max(lifetime - TOKEN_MARGIN_S, 0), token)
    return token


def call(
    settings: Settings,
    registration: Registration,
    http: PlatformHttp,
    method: str,
    url: str,
    scopes: list[str],
    *,
    headers: dict[str, str] | None = None,
    body: Any = None,
) -> Reply:
    """One authorized service call. A 401 drops the cached token and tries once more with a
    fresh one, since a platform may revoke a token before its time."""
    require_allowed(registration, url)
    reply = Reply(401)
    for _ in range(2):
        token = access_token(settings, registration, scopes, http)
        reply = http(
            method, url, {**(headers or {}), "Authorization": f"Bearer {token}"}, None, body
        )
        if reply.status != 401:
            return reply
        forget_tokens(registration.id)
    return reply
