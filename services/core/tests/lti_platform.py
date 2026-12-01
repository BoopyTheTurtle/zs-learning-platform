"""An LTI 1.3 platform that lives in the test process (INT-01, #257).

It holds an RSA key pair, serves its key set to core's injected fetcher, starts logins, and signs
id tokens. A test can make any claim wrong, sign with another key, or replay a launch, so the
suite needs no real platform and no network.
"""

from __future__ import annotations

import base64
import time
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

LTI = "https://purl.imsglobal.org/spec/lti/claim/"
DEEP_LINK_SETTINGS = "https://purl.imsglobal.org/spec/lti-dl/claim/deep_linking_settings"
MEMBERSHIP = "http://purl.imsglobal.org/vocab/lis/v2/membership#"
LEARNER = MEMBERSHIP + "Learner"
INSTRUCTOR = MEMBERSHIP + "Instructor"
CONTENT_DEVELOPER = MEMBERSHIP + "ContentDeveloper"
ADMINISTRATOR = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator"

TOOL_URL = "https://learn.test/api/core"
WEB_URL = "https://learn.test"
LAUNCH_URL = TOOL_URL + "/v1/lti/launch"

UNSET: Any = object()


def new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _b64(number: int) -> str:
    raw = number.to_bytes((number.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@dataclass
class Platform:
    issuer: str = "https://platform.test"
    client_id: str = "tool-client-1"
    deployment_id: str = "deployment-1"
    registration_id: str = "platform-a"
    key: rsa.RSAPrivateKey = field(default_factory=new_key)
    kid: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def key_set_url(self) -> str:
        return f"{self.issuer}/keys"

    @property
    def auth_login_url(self) -> str:
        return f"{self.issuer}/auth"

    def jwks(self) -> dict:
        numbers = self.key.public_key().public_numbers()
        return {
            "keys": [
                {
                    "kty": "RSA",
                    "kid": self.kid,
                    "use": "sig",
                    "alg": "RS256",
                    "n": _b64(numbers.n),
                    "e": _b64(numbers.e),
                }
            ]
        }

    def registration(self, **overrides) -> dict:
        """The registration an operator would configure for this platform."""
        return {
            "id": self.registration_id,
            "issuer": self.issuer,
            "client_id": self.client_id,
            "deployment_ids": [self.deployment_id],
            "auth_login_url": self.auth_login_url,
            "key_set_url": self.key_set_url,
            "token_url": f"{self.issuer}/token",
            "roles": {LEARNER: "learner", INSTRUCTOR: "instructor"},
            **overrides,
        }

    def login_params(self, **overrides) -> dict:
        params = {
            "iss": self.issuer,
            "login_hint": "hint-1",
            "target_link_uri": LAUNCH_URL,
            "lti_message_hint": "message-1",
            "client_id": self.client_id,
            "lti_deployment_id": self.deployment_id,
            **overrides,
        }
        return {key: value for key, value in params.items() if value is not None}

    def claims(self, nonce: str, sub: str = "platform-user-1", **overrides) -> dict:
        """The claims of a resource-link launch. An override of None removes the claim."""
        now = int(time.time())
        claims = {
            "iss": self.issuer,
            "aud": self.client_id,
            "sub": sub,
            "iat": now,
            "exp": now + 300,
            "nonce": nonce,
            # A platform may send these. Core must drop them (ADR-0012).
            "name": "Anna Paraudzina",
            "given_name": "Anna",
            "family_name": "Paraudzina",
            "email": "anna.paraudzina@platform.test",
            LTI + "message_type": "LtiResourceLinkRequest",
            LTI + "version": "1.3.0",
            LTI + "deployment_id": self.deployment_id,
            LTI + "target_link_uri": LAUNCH_URL,
            LTI + "resource_link": {"id": "link-1"},
            LTI + "roles": [LEARNER],
            LTI + "context": {"id": "context-1", "label": "C1", "title": "Course one"},
            LTI + "custom": {"target": "dashboard"},
            LTI + "launch_presentation": {"locale": "lv"},
            **overrides,
        }
        return {key: value for key, value in claims.items() if value is not None}

    def sign(self, claims: dict, key: rsa.RSAPrivateKey | None = None, kid: Any = UNSET) -> str:
        headers = {"kid": self.kid if kid is UNSET else kid}
        return jwt.encode(claims, key or self.key, algorithm="RS256", headers=headers)

    DL = "https://purl.imsglobal.org/spec/lti-dl/claim/"

    def read_deep_link_response(self, client: TestClient, token: str) -> tuple[dict, dict]:
        """Read a deep-linking response as a platform does (#259): find the tool's key by the
        token's `kid` in the key set the tool serves, and verify signature, audience, and times.
        Returns the header and the claims."""
        header = jwt.get_unverified_header(token)
        keys = client.get("/v1/lti/jwks").json()["keys"]
        jwk = next(key for key in keys if key["kid"] == header["kid"])
        claims = jwt.decode(token, jwt.PyJWK(jwk).key, algorithms=["RS256"], audience=self.issuer)
        return header, claims


class KeySets:
    """Stands in for core's key set fetcher: answers from the platforms it knows, counts calls."""

    def __init__(self, *platforms: Platform) -> None:
        self.by_url = {platform.key_set_url: platform for platform in platforms}
        self.calls: list[str] = []

    def __call__(self, url: str) -> dict:
        self.calls.append(url)
        return self.by_url[url].jwks()


@dataclass
class Login:
    """What the login initiation answered: where the browser goes, and the state cookie."""

    state: str
    nonce: str
    params: dict[str, str]
    location: str
    cookie: str  # `name=value`, as the browser sends it back


def start_login(client: TestClient, platform: Platform, method: str = "get", **overrides) -> Login:
    params = platform.login_params(**overrides)
    if method == "get":
        response = client.get("/v1/lti/login", params=params, follow_redirects=False)
    else:
        response = client.post("/v1/lti/login", data=params, follow_redirects=False)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    query = {key: values[0] for key, values in parse_qs(urlsplit(location).query).items()}
    cookie = response.headers["set-cookie"].split(";")[0]
    return Login(query["state"], query["nonce"], query, location, cookie)


def post_launch(client: TestClient, login: Login, id_token: str, cookie: Any = UNSET, **form):
    """The platform's form post to core. The test client drops `Secure` cookies, so pass it."""
    cookie = login.cookie if cookie is UNSET else cookie
    return client.post(
        "/v1/lti/launch",
        data={"id_token": id_token, "state": login.state, **form},
        headers={"cookie": cookie} if cookie else {},
        follow_redirects=False,
    )


def launch(client: TestClient, platform: Platform, **claim_overrides):
    """One whole launch: login initiation, a signed token, the form post."""
    login = start_login(client, platform)
    token = platform.sign(platform.claims(login.nonce, **claim_overrides))
    return post_launch(client, login, token)


def code_of(response) -> str:
    """The single-use code in the fragment of a successful launch's redirect."""
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    assert location.startswith(WEB_URL + "/lti/launched#code="), location
    return location.split("#code=", 1)[1]
