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


# --- the platform's services (#260, #261) ----------------------------------------------------

AGS = "https://purl.imsglobal.org/spec/lti-ags/"
AGS_ENDPOINT = AGS + "claim/endpoint"
SCOPE_SCORE = AGS + "scope/score"
SCOPE_LINEITEM = AGS + "scope/lineitem"
SCORE_TYPE = "application/vnd.ims.lis.v1.score+json"
LINEITEM_TYPE = "application/vnd.ims.lis.v2.lineitem+json"
NRPS = "https://purl.imsglobal.org/spec/lti-nrps/"
NRPS_CLAIM = NRPS + "claim/namesroleservice"
SCOPE_NRPS = NRPS + "scope/contextmembership.readonly"
MEMBERS_TYPE = "application/vnd.ims.lti-nrps.v2.membershipcontainer+json"


@dataclass
class Call:
    method: str
    url: str
    headers: dict[str, str]
    form: dict[str, str] | None
    body: Any


class Services:
    """The platform's side of the services core calls: the token endpoint, the line items and
    scores of Assignment and Grade Services 2.0, and the course rosters of Names and Role
    Provisioning Services 2.0. It stands in for core's `PlatformHttp`, so no call leaves the
    process. A test can take the platform down, make the token, score, or roster endpoint answer
    any status, and read everything core sent.
    """

    def __init__(self, platform: Platform, client: TestClient) -> None:
        self.platform = platform
        self.client = client  # reads the tool's key set, as a platform does
        self.calls: list[Call] = []
        self.tokens: dict[str, str] = {}  # token -> scope
        self.line_items: dict[str, dict] = {}  # line item URL -> line item
        self.scores: list[tuple[str, dict]] = []  # (line item URL, score)
        self.down = False
        self.token_status = 200
        self.score_status: int | None = None
        self.expires_in = 3600
        self.members: dict[str, list] = {}  # context -> the roster, as the platform sends it
        self.page_size: int | None = None  # None: the whole roster on one page
        self.fail_page: int | None = None  # this page (from 1) answers 500
        self.next_link: str | None = None  # the `next` link of page 1, in place of page 2's
        self.roster_status: int | None = None

    # -- what a launch tells the tool --

    @property
    def token_url(self) -> str:
        return f"{self.platform.issuer}/token"

    def lineitems_url(self, context: str = "context-1") -> str:
        return f"{self.platform.issuer}/ags/{context}/lineitems"

    def lineitem_url(self, link: str = "link-1", context: str = "context-1") -> str:
        return f"{self.lineitems_url(context)}/{link}/lineitem"

    def ags_claim(self, link: str = "link-1", own_item: bool = True, **overrides) -> dict:
        """The grade-service claim of a launch of `link`, whose line item the platform made."""
        claim = {"scope": [SCOPE_SCORE, SCOPE_LINEITEM], "lineitems": self.lineitems_url()}
        if own_item:
            url = self.lineitem_url(link)
            self.line_items.setdefault(
                url, {"id": url, "scoreMaximum": 100, "label": link, "resourceLinkId": link}
            )
            claim["lineitem"] = url
        return {**claim, **overrides}

    def memberships_url(self, context: str = "context-1") -> str:
        return f"{self.platform.issuer}/nrps/{context}/memberships"

    def nrps_claim(self, context: str = "context-1") -> dict:
        return {
            "context_memberships_url": self.memberships_url(context),
            "service_versions": ["2.0"],
        }

    def enrol(self, sub: str, *roles: str, status: str = "Active", context: str = "context-1"):
        """Put a member on the course's roster, or replace their entry. The platform sends a
        name, an e-mail address, and a picture with each, as real ones do (ADR-0012)."""
        self.drop(sub, context)
        self.members.setdefault(context, []).append(
            {
                "status": status,
                "name": f"Jānis Bērziņš {sub}",
                "given_name": "Jānis",
                "family_name": "Bērziņš",
                "email": f"{sub}@platform.test",
                "picture": f"{self.platform.issuer}/avatar/{sub}.png",
                "lis_person_sourcedid": f"lis-person-{sub}",
                "user_id": sub,
                "roles": list(roles),
            }
        )

    def drop(self, sub: str, context: str = "context-1") -> None:
        roster = self.members.get(context, [])
        roster[:] = [m for m in roster if not (isinstance(m, dict) and m.get("user_id") == sub)]

    # -- what core reads back in a test --

    def of(self, method: str, suffix: str) -> list[Call]:
        return [
            c for c in self.calls if c.method == method and c.url.split("?")[0].endswith(suffix)
        ]

    @property
    def token_requests(self) -> list[Call]:
        return self.of("POST", "/token")

    # -- the seam --

    def __call__(self, method, url, headers, form, body):
        from app.lti_services import PlatformUnreachable, Reply

        self.calls.append(Call(method, url, dict(headers), form, body))
        if self.down:
            raise PlatformUnreachable("ConnectError")
        assert url.startswith(self.platform.issuer + "/"), f"core called another host: {url}"
        path, _, query = url.partition("?")
        if path == self.token_url:
            return self._token(form or {}, Reply)
        scope = self.tokens.get(headers.get("Authorization", "").removeprefix("Bearer "))
        if scope is None:
            return Reply(401, {"error": "invalid_token"})
        if path.endswith("/scores") and method == "POST":
            return self._score(path.removesuffix("/scores"), headers, body, scope, Reply)
        if path.endswith("/lineitems"):
            return self._line_items(method, path, query, headers, body, scope, Reply)
        if path.endswith("/memberships") and method == "GET":
            return self._roster(path, query, headers, scope, Reply)
        return Reply(404, None)

    def _token(self, form, Reply):
        if self.token_status != 200:
            return Reply(self.token_status, {"error": "invalid_client"})
        assert form["grant_type"] == "client_credentials"
        assert form["client_assertion_type"] == (
            "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
        )
        assertion = form["client_assertion"]
        header = jwt.get_unverified_header(assertion)
        keys = self.client.get("/v1/lti/jwks").json()["keys"]
        jwk = next(key for key in keys if key["kid"] == header["kid"])
        try:
            claims = jwt.decode(
                assertion,
                jwt.PyJWK(jwk).key,
                algorithms=["RS256"],
                audience=self.token_url,
                options={"require": ["iss", "sub", "aud", "iat", "exp", "jti"]},
            )
        except jwt.PyJWTError:
            return Reply(401, {"error": "invalid_client"})
        if claims["iss"] != self.platform.client_id or claims["sub"] != self.platform.client_id:
            return Reply(401, {"error": "invalid_client"})
        token = uuid.uuid4().hex
        self.tokens[token] = form["scope"]
        return Reply(
            200,
            {
                "access_token": token,
                "token_type": "Bearer",
                "expires_in": self.expires_in,
                "scope": form["scope"],
            },
        )

    def _score(self, line_item, headers, body, scope, Reply):
        if self.score_status is not None:
            return Reply(self.score_status, {"detail": "Anna Paraudzina cannot be graded"})
        if SCOPE_SCORE not in scope.split():
            return Reply(403, None)
        if line_item not in self.line_items:
            return Reply(404, None)
        assert headers["Content-Type"] == SCORE_TYPE
        self.scores.append((line_item, body))
        return Reply(204, None)

    def _roster(self, path, query, headers, scope, Reply):
        if self.roster_status is not None:
            return Reply(self.roster_status, {"detail": "Jānis Bērziņš is not listed"})
        if SCOPE_NRPS not in scope.split():
            return Reply(403, None)
        assert headers["Accept"] == MEMBERS_TYPE
        context = path.removesuffix("/memberships").rsplit("/", 1)[1]
        roster = self.members.get(context, [])
        page = int(parse_qs(query).get("page", ["1"])[0])
        if page == self.fail_page:
            return Reply(500, None)
        size = self.page_size or max(len(roster), 1)
        body = {
            "id": path,
            "context": {"id": context, "label": "C1", "title": "Course one"},
            "members": roster[(page - 1) * size : page * size],
        }
        following = None
        if page * size < len(roster):
            following = (
                self.next_link if page == 1 and self.next_link else f"{path}?page={page + 1}"
            )
        links = {"Link": f'<{following}>; rel="next"'} if following else {}
        return Reply(200, body, {"Content-Type": MEMBERS_TYPE, **links})

    def _line_items(self, method, path, query, headers, body, scope, Reply):
        if SCOPE_LINEITEM not in scope.split():
            return Reply(403, None)
        if method == "GET":
            link = dict(pair.split("=", 1) for pair in query.split("&") if "=" in pair).get(
                "resource_link_id"
            )
            found = [
                item
                for url, item in self.line_items.items()
                if url.startswith(path + "/") and link in (None, item.get("resourceLinkId"))
            ]
            return Reply(200, found)
        if method == "POST":
            assert headers["Content-Type"] == LINEITEM_TYPE
            url = f"{path}/{uuid.uuid4().hex}/lineitem"
            self.line_items[url] = {**body, "id": url}
            return Reply(201, self.line_items[url])
        return Reply(405, None)
