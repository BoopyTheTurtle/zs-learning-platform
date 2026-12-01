"""Keys of the LTI 1.3 tool (#257): the platforms' public keys, and our own signing key.

A platform's key set comes from its registration: inline, or fetched from `key_set_url` through
a fetcher that tests and closed-mode proofs replace. Fetched sets are cached for a short time.

Our signing key is a deployment secret: PEM text in `CORE_LTI_PRIVATE_KEY` or a file named by
`CORE_LTI_PRIVATE_KEY_FILE`. `GET /v1/lti/jwks` shows its public half. A `dev` deployment with
neither generates a key that lives as long as the process.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import Settings
from app.lti_config import Registration

log = logging.getLogger(__name__)

KeySetFetcher = Callable[[str], dict]

KEY_SET_TTL_S = 300
# An unknown key ID triggers a fresh fetch (the platform may have rotated), at most this often.
REFETCH_AFTER_S = 30
FETCH_TIMEOUT_S = 5.0

_key_sets: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


def fetch_key_set(url: str) -> dict:
    """Read a platform's key set. The URL comes from the operator's registration only."""
    response = httpx.get(url, timeout=FETCH_TIMEOUT_S, follow_redirects=False)
    response.raise_for_status()
    return response.json()


def get_key_set_fetcher() -> KeySetFetcher:
    return fetch_key_set


def forget_key_sets() -> None:
    with _lock:
        _key_sets.clear()


def _find(keys: Any, kid: str) -> dict | None:
    if not isinstance(keys, list):
        return None
    for key in keys:
        if isinstance(key, dict) and key.get("kid") == kid and key.get("kty") == "RSA":
            return key
    return None


def _cached_key_set(url: str, fetcher: KeySetFetcher, kid: str) -> dict | None:
    now = time.monotonic()
    with _lock:
        cached = _key_sets.get(url)
    if cached is not None and now - cached[0] < KEY_SET_TTL_S:
        found = _find(cached[1].get("keys"), kid)
        if found is not None or now - cached[0] < REFETCH_AFTER_S:
            return found
    try:
        key_set = fetcher(url)
        if not isinstance(key_set, dict):
            raise ValueError("a key set must be a JSON object")
    except Exception as exc:  # any failure to fetch or parse refuses the launch
        log.warning("LTI key set unavailable at %s: %s", url, type(exc).__name__)
        return None
    with _lock:
        _key_sets[url] = (now, key_set)
    return _find(key_set.get("keys"), kid)


def platform_key(registration: Registration, kid: Any, fetcher: KeySetFetcher):
    """The platform's public key with this key ID, or None."""
    if not isinstance(kid, str) or not kid:
        return None
    jwk = _find(registration.keys, kid)
    if jwk is None and registration.key_set_url:
        jwk = _cached_key_set(registration.key_set_url, fetcher, kid)
    if jwk is None:
        return None
    try:
        return jwt.PyJWK({**jwk, "alg": "RS256"}).key
    except jwt.PyJWTError:
        return None


# --- our own key -----------------------------------------------------------------------------


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _uint(number: int) -> str:
    return _b64(number.to_bytes((number.bit_length() + 7) // 8, "big"))


def public_jwk(public_key: rsa.RSAPublicKey) -> dict[str, str]:
    """The public key as a JWK. The key ID is its RFC 7638 thumbprint, so it follows the key."""
    numbers = public_key.public_numbers()
    members = {"e": _uint(numbers.e), "kty": "RSA", "n": _uint(numbers.n)}
    canonical = json.dumps(members, sort_keys=True, separators=(",", ":")).encode()
    kid = _b64(hashlib.sha256(canonical).digest())
    return {"kty": "RSA", "kid": kid, "use": "sig", "alg": "RS256", **members}


@lru_cache(maxsize=4)
def _private_key_from_pem(pem: str) -> rsa.RSAPrivateKey:
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("the LTI signing key must be an RSA key")
    return key


@lru_cache(maxsize=1)
def _process_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def signing_key(settings: Settings) -> rsa.RSAPrivateKey:
    """Our private key, for what the tool signs (#259, #260, #261). Never logged, never stored."""
    if settings.lti_private_key:
        return _private_key_from_pem(settings.lti_private_key.replace("\\n", "\n"))
    if settings.lti_private_key_file:
        return _private_key_from_pem(
            Path(settings.lti_private_key_file).read_text(encoding="ascii")
        )
    if settings.env != "dev":
        raise RuntimeError("no LTI signing key is configured")
    return _process_key()


def _retired_public_keys(path: str) -> list[rsa.RSAPublicKey]:
    if not path:
        return []
    text = Path(path).read_text(encoding="ascii")
    end = "-----END PUBLIC KEY-----"
    blocks = [block + end for block in text.split(end) if "BEGIN PUBLIC KEY" in block]
    keys = [serialization.load_pem_public_key(block.strip().encode()) for block in blocks]
    return [key for key in keys if isinstance(key, rsa.RSAPublicKey)]


def our_key_set(settings: Settings) -> dict:
    """Our public keys: the one we sign with first, then the retired ones still in use."""
    keys = [public_jwk(signing_key(settings).public_key())]
    keys += [public_jwk(key) for key in _retired_public_keys(settings.lti_retired_public_keys_file)]
    return {"keys": keys}
