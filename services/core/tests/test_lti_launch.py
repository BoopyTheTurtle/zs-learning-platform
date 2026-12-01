"""INT-01, SEC-02, SEC-03, ADR-0006, ADR-0012: an LTI 1.3 platform launches core as a tool (#257).

The platform is the emulator in `tests/lti_platform.py`. Every test goes through core's HTTP
routes on the real schema.
"""

import datetime as dt
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select, text, update

from app import audit, lti_keys
from app.config import Settings, get_settings
from app.lti_tables import lti_identities, lti_launch_codes, lti_states
from app.main import app
from app.models import groups, memberships, users
from tests.conftest import PASSWORD, SECRET
from tests.lti_platform import (
    ADMINISTRATOR,
    CONTENT_DEVELOPER,
    DEEP_LINK_SETTINGS,
    INSTRUCTOR,
    LAUNCH_URL,
    LEARNER,
    LTI,
    TOOL_URL,
    WEB_URL,
    KeySets,
    Platform,
    code_of,
    launch,
    new_key,
    post_launch,
    start_login,
)

COURSE = "0b0e7c1e-7c58-4f0c-9c50-2b8f3b1f8a11"
MODULE = "5d2a9f64-3f3b-4c8e-8a57-6c1d2e9b7f22"


def lti_settings(registrations: list[dict], **more) -> Settings:
    return Settings(
        jwt_secret=SECRET,
        dev_user_password=PASSWORD,
        lti_registrations=registrations,
        lti_tool_url=TOOL_URL,
        lti_web_url=WEB_URL,
        **more,
    )


@pytest.fixture
def configure(db_app):
    """Register platforms with core and hand back a client and the key set fetcher."""

    def factory(*platforms: Platform, registrations: list[dict] | None = None, **more):
        if registrations is None:
            registrations = [platform.registration() for platform in platforms]
        settings = lti_settings(registrations, **more)
        key_sets = KeySets(*platforms)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[lti_keys.get_key_set_fetcher] = lambda: key_sets
        lti_keys.forget_key_sets()
        return TestClient(db_app), key_sets

    return factory


@pytest.fixture(autouse=True)
def leave_no_launched_rows(core_engine):
    """The database is shared by the whole suite: remove the users and groups launches made."""
    yield
    with core_engine.begin() as conn:
        conn.execute(text("DELETE FROM groups WHERE id IN (SELECT group_id FROM lti_contexts)"))
        conn.execute(text("DELETE FROM users WHERE id IN (SELECT user_id FROM lti_identities)"))
        conn.execute(text("DELETE FROM lti_states"))


@pytest.fixture
def platform() -> Platform:
    """A platform with its own issuer, so its users and contexts are new in the shared database."""
    tag = uuid.uuid4().hex[:8]
    return Platform(issuer=f"https://platform-{tag}.test", registration_id=f"platform-{tag}")


def tail(engine, count=1) -> list[dict]:
    with engine.connect() as conn:
        total = audit.verify(conn).entries
        return audit.read(conn, after=max(total - count, 0), limit=count)


def user_count(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(users)).scalar_one()


def exchange(client: TestClient, code: str):
    return client.post("/v1/lti/session", json={"code": code})


def session_of(client: TestClient, response) -> dict:
    answer = exchange(client, code_of(response))
    assert answer.status_code == 200, answer.text
    return answer.json()


def token_claims(session: dict) -> dict:
    return jwt.decode(session["access_token"], SECRET, algorithms=["HS256"])


def user_of(engine, platform: Platform, sub: str = "platform-user-1"):
    with engine.connect() as conn:
        return conn.execute(
            select(users)
            .join(lti_identities, lti_identities.c.user_id == users.c.id)
            .where(lti_identities.c.issuer == platform.issuer, lti_identities.c.subject == sub)
        ).first()


# --- off by default --------------------------------------------------------------------------


def test_int01_without_a_registration_every_lti_route_answers_404_and_writes_nothing(
    db_app, core_engine
):
    client = TestClient(db_app)
    with core_engine.connect() as conn:
        before = audit.verify(conn).entries
    answers = [
        client.get("/v1/lti/login", params={"iss": "x", "login_hint": "h", "target_link_uri": "u"}),
        client.post("/v1/lti/login", data={"iss": "x"}),
        client.post("/v1/lti/launch", data={"id_token": "t", "state": "s"}),
        client.post("/v1/lti/session", json={"code": "c" * 30}),
        client.get("/v1/lti/jwks"),
    ]
    for answer in answers:
        assert answer.status_code == 404, answer.text
        assert answer.json()["code"] == "lti_disabled"
    with core_engine.connect() as conn:
        assert audit.verify(conn).entries == before


# --- login initiation ------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["get", "post"])
def test_sec02_login_redirects_to_the_platform_with_state_nonce_and_a_bound_cookie(
    configure, platform, method
):
    client, _ = configure(platform)
    params = platform.login_params()
    if method == "get":
        response = client.get("/v1/lti/login", params=params, follow_redirects=False)
    else:
        response = client.post("/v1/lti/login", data=params, follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"].startswith(platform.auth_login_url + "?")
    login = start_login(client, platform, method=method)
    assert login.params["scope"] == "openid"
    assert login.params["response_type"] == "id_token"
    assert login.params["response_mode"] == "form_post"
    assert login.params["prompt"] == "none"
    assert login.params["client_id"] == platform.client_id
    assert login.params["redirect_uri"] == LAUNCH_URL
    assert login.params["login_hint"] == "hint-1"
    assert login.params["lti_message_hint"] == "message-1"
    assert len(login.state) >= 32 and len(login.nonce) >= 32
    assert login.state != login.nonce
    cookie = response.headers["set-cookie"]
    for attribute in ("Secure", "HttpOnly", "SameSite=None", "Partitioned", "Max-Age=300"):
        assert attribute.lower() in cookie.lower()


def test_sec02_two_logins_never_share_a_state_or_a_nonce(configure, platform):
    client, _ = configure(platform)
    first, second = start_login(client, platform), start_login(client, platform)
    assert first.state != second.state
    assert first.nonce != second.nonce


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"iss": None}, "lti_invalid_request"),
        ({"login_hint": None}, "lti_invalid_request"),
        ({"target_link_uri": None}, "lti_invalid_request"),
        ({"iss": "https://stranger.test"}, "lti_platform_unknown"),
        ({"client_id": "another-client"}, "lti_platform_unknown"),
        ({"lti_deployment_id": "another-deployment"}, "lti_platform_unknown"),
        ({"target_link_uri": "https://elsewhere.test/v1/lti/launch"}, "lti_target_invalid"),
        ({"target_link_uri": "not a url"}, "lti_target_invalid"),
    ],
)
def test_sec02_login_refuses_a_bad_initiation_and_audits_it(
    configure, platform, core_engine, overrides, code
):
    client, _ = configure(platform)
    response = client.get(
        "/v1/lti/login", params=platform.login_params(**overrides), follow_redirects=False
    )
    assert response.status_code == 400, response.text
    assert response.json()["code"] == code
    assert "location" not in response.headers
    entry = tail(core_engine)[0]
    assert entry["action"] == "lti.launch_refused"
    assert entry["detail"]["code"] == code


# --- a valid launch --------------------------------------------------------------------------


def test_int01_a_valid_launch_yields_a_session_for_a_pseudonymous_learner(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    response = launch(
        client, platform, **{LTI + "custom": {"target": "module", "module_id": MODULE}}
    )
    session = session_of(client, response)

    claims = token_claims(session)
    assert claims["sub"].startswith("zs-")
    assert claims["roles"] == ["learner"]
    assert claims["clearance"] == "public"
    assert session["token_type"] == "bearer"
    assert 0 < session["expires_in"] <= session["session_expires_in"]
    assert session["launch"] == {
        "message_type": "LtiResourceLinkRequest",
        "target": {"target": "module", "module_id": MODULE},
        "locale": "lv",
        "presentation": "frame",
        "group_id": session["launch"]["group_id"],
        "deep_link": None,
    }
    assert session["launch"]["group_id"].startswith("grp-")

    me = client.get("/v1/me", headers={"Authorization": f"Bearer {session['access_token']}"})
    assert me.json() == {
        "sub": claims["sub"],
        "roles": ["learner"],
        "clearance": "public",
        "groups": [session["launch"]["group_id"]],
    }


def test_int01_a_successful_launch_writes_its_audit_event(configure, platform, core_engine):
    client, _ = configure(platform)
    response = launch(
        client, platform, **{LTI + "custom": {"target": "course", "course_id": COURSE}}
    )
    assert response.status_code == 303
    user = user_of(core_engine, platform)
    entry = tail(core_engine)[0]
    assert entry["action"] == "lti.launch"
    assert entry["actor"] == user.id
    assert entry["target"] == platform.registration_id
    assert entry["detail"]["deployment"] == platform.deployment_id
    assert entry["detail"]["message_type"] == "LtiResourceLinkRequest"
    assert entry["detail"]["launch_target"] == "course"
    assert entry["detail"]["course_id"] == COURSE
    assert entry["detail"]["created"] is True
    assert entry["detail"]["roles"] == ["learner"]
    with core_engine.connect() as conn:
        assert audit.verify(conn).valid


def test_sec03_the_session_from_a_launch_renews_through_the_refresh_route(configure, platform):
    client, _ = configure(platform)
    session = session_of(client, launch(client, platform))
    renewed = client.post(
        "/v1/auth/refresh", headers={"Authorization": f"Bearer {session['access_token']}"}
    )
    assert renewed.status_code == 200, renewed.text
    old, new = token_claims(session), token_claims(renewed.json())
    assert (new["sub"], new["roles"], new["auth_time"]) == (
        old["sub"],
        old["roles"],
        old["auth_time"],
    )


@pytest.mark.parametrize(("locale", "expected"), [("en-GB", "en"), ("en", "en"), ("de", "lv")])
def test_int01_the_launch_locale_is_english_or_latvian(configure, platform, locale, expected):
    client, _ = configure(platform)
    response = launch(client, platform, **{LTI + "launch_presentation": {"locale": locale}})
    assert session_of(client, response)["launch"]["locale"] == expected


def test_int01_a_launch_without_a_locale_or_a_context_still_lands(configure, platform):
    client, _ = configure(platform)
    response = launch(
        client, platform, **{LTI + "launch_presentation": None, LTI + "context": None}
    )
    context = session_of(client, response)["launch"]
    assert context["locale"] == "lv"
    assert context["group_id"] is None


def test_int01_the_presentation_comes_from_the_registration(configure, platform):
    client, _ = configure(platform, registrations=[platform.registration(presentation="new_tab")])
    assert session_of(client, launch(client, platform))["launch"]["presentation"] == "new_tab"


def test_int01_a_deep_linking_request_passes_through_with_no_target(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    settings = {
        "deep_link_return_url": f"{platform.issuer}/deep-link-return",
        "accept_types": ["ltiResourceLink"],
        "accept_multiple": True,
        "data": "opaque-1",
    }
    response = launch(
        client,
        platform,
        **{
            LTI + "message_type": "LtiDeepLinkingRequest",
            LTI + "roles": [INSTRUCTOR],
            LTI + "custom": None,
            LTI + "resource_link": None,
            DEEP_LINK_SETTINGS: settings,
        },
    )
    context = session_of(client, response)["launch"]
    assert context["message_type"] == "LtiDeepLinkingRequest"
    assert context["target"] is None
    assert context["deep_link"]["accept_multiple"] is True
    uuid.UUID(context["deep_link"]["deep_link_id"])
    with core_engine.connect() as conn:
        stored = conn.execute(
            text("SELECT return_url, data FROM core.lti_deep_link_requests WHERE id = :id"),
            {"id": context["deep_link"]["deep_link_id"]},
        ).one()
    assert stored.return_url == settings["deep_link_return_url"]
    assert stored.data == "opaque-1"


# --- refusals --------------------------------------------------------------------------------

PAST = int(time.time()) - 3600


def _other_key_token(platform: Platform, nonce: str) -> str:
    return platform.sign(platform.claims(nonce), key=new_key())


def _hs256_token(platform: Platform, nonce: str) -> str:
    return jwt.encode(
        platform.claims(nonce), "a-shared-secret-of-enough-length-0123456789", algorithm="HS256"
    )


def _unsigned_token(platform: Platform, nonce: str) -> str:
    return jwt.encode(platform.claims(nonce), None, algorithm="none")


TOKEN_REFUSALS = [
    ("signed by another key", _other_key_token, 401, "lti_signature_invalid"),
    ("signed with a shared secret", _hs256_token, 401, "lti_signature_invalid"),
    ("unsigned", _unsigned_token, 401, "lti_signature_invalid"),
    ("no token at all", lambda p, n: "not.a.token", 401, "lti_signature_invalid"),
    (
        "an unknown key ID",
        lambda p, n: p.sign(p.claims(n), kid="unknown-kid"),
        401,
        "lti_signature_invalid",
    ),
    (
        "another issuer",
        lambda p, n: p.sign(p.claims(n, iss="https://stranger.test")),
        401,
        "lti_issuer_unknown",
    ),
    (
        "another audience",
        lambda p, n: p.sign(p.claims(n, aud="another-client")),
        401,
        "lti_audience_invalid",
    ),
    (
        "several audiences and a foreign azp",
        lambda p, n: p.sign(p.claims(n, aud=[p.client_id, "other"], azp="other")),
        401,
        "lti_audience_invalid",
    ),
    (
        "several audiences and no azp",
        lambda p, n: p.sign(p.claims(n, aud=[p.client_id, "other"])),
        401,
        "lti_audience_invalid",
    ),
    (
        "expired",
        lambda p, n: p.sign(p.claims(n, iat=PAST - 300, exp=PAST)),
        401,
        "lti_token_expired",
    ),
    (
        "issued long ago",
        lambda p, n: p.sign(p.claims(n, iat=PAST, exp=int(time.time()) + 300)),
        401,
        "lti_token_expired",
    ),
    ("no expiry", lambda p, n: p.sign(p.claims(n, exp=None)), 401, "lti_token_expired"),
    (
        "another nonce",
        lambda p, n: p.sign(p.claims("a-nonce-core-never-issued")),
        401,
        "lti_nonce_replayed",
    ),
    (
        "another deployment",
        lambda p, n: p.sign(p.claims(n, **{LTI + "deployment_id": "another-deployment"})),
        401,
        "lti_deployment_unknown",
    ),
    (
        "an unsupported message type",
        lambda p, n: p.sign(p.claims(n, **{LTI + "message_type": "LtiSubmissionReviewRequest"})),
        401,
        "lti_message_unsupported",
    ),
    (
        "another LTI version",
        lambda p, n: p.sign(p.claims(n, **{LTI + "version": "1.1.0"})),
        401,
        "lti_message_unsupported",
    ),
    (
        "no subject",
        lambda p, n: p.sign(p.claims(n, sub=None)),
        400,
        "lti_invalid_request",
    ),
    (
        "no role in the table",
        lambda p, n: p.sign(p.claims(n, **{LTI + "roles": [CONTENT_DEVELOPER]})),
        403,
        "lti_no_role",
    ),
    (
        "no roles",
        lambda p, n: p.sign(p.claims(n, **{LTI + "roles": None})),
        403,
        "lti_no_role",
    ),
    (
        "an unknown target",
        lambda p, n: p.sign(p.claims(n, **{LTI + "custom": {"target": "gradebook"}})),
        422,
        "lti_target_invalid",
    ),
    (
        "no target",
        lambda p, n: p.sign(p.claims(n, **{LTI + "custom": None})),
        422,
        "lti_target_invalid",
    ),
    (
        "a target without its ID",
        lambda p, n: p.sign(p.claims(n, **{LTI + "custom": {"target": "module"}})),
        422,
        "lti_target_invalid",
    ),
    (
        "a target whose ID is no UUID",
        lambda p, n: p.sign(
            p.claims(n, **{LTI + "custom": {"target": "course", "course_id": "42"}})
        ),
        422,
        "lti_target_invalid",
    ),
    (
        "practice with both IDs",
        lambda p, n: p.sign(
            p.claims(
                n,
                **{
                    LTI + "custom": {"target": "practice", "course_id": COURSE, "module_id": MODULE}
                },
            )
        ),
        422,
        "lti_target_invalid",
    ),
]


@pytest.mark.parametrize(
    ("build", "status", "code"),
    [pytest.param(*case[1:], id=case[0]) for case in TOKEN_REFUSALS],
)
def test_sec02_a_bad_token_is_refused_audited_and_creates_no_user(
    configure, platform, core_engine, build, status, code
):
    client, _ = configure(platform)
    users_before = user_count(core_engine)
    login = start_login(client, platform)
    token = build(platform, login.nonce)
    response = post_launch(client, login, token)
    assert response.status_code == status, response.text
    assert response.json()["code"] == code
    assert token not in response.text
    assert "location" not in response.headers
    entry = tail(core_engine)[0]
    assert entry["action"] == "lti.launch_refused"
    assert entry["detail"]["code"] == code
    assert user_count(core_engine) == users_before


@pytest.mark.parametrize("missing", ["id_token", "state"])
def test_sec02_a_launch_without_token_or_state_is_refused(
    configure, platform, core_engine, missing
):
    client, _ = configure(platform)
    login = start_login(client, platform)
    form = {"id_token": platform.sign(platform.claims(login.nonce)), "state": login.state}
    del form[missing]
    response = client.post("/v1/lti/launch", data=form, headers={"cookie": login.cookie})
    assert response.status_code == 400
    assert response.json()["code"] == "lti_invalid_request"
    assert tail(core_engine)[0]["detail"]["code"] == "lti_invalid_request"


def test_sec02_a_state_core_never_issued_is_refused(configure, platform, core_engine):
    client, _ = configure(platform)
    login = start_login(client, platform)
    token = platform.sign(platform.claims(login.nonce))
    response = client.post(
        "/v1/lti/launch",
        data={"id_token": token, "state": "a-state-core-never-issued"},
        headers={"cookie": login.cookie},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "lti_state_invalid"
    assert tail(core_engine)[0]["detail"]["code"] == "lti_state_invalid"


def test_sec02_a_state_without_its_cookie_is_refused(configure, platform, core_engine):
    client, _ = configure(platform)
    login = start_login(client, platform)
    token = platform.sign(platform.claims(login.nonce))
    response = post_launch(client, login, token, cookie=None)
    assert response.status_code == 400
    assert response.json()["code"] == "lti_state_invalid"


def test_sec02_a_state_with_another_browsers_cookie_is_refused(configure, platform):
    client, _ = configure(platform)
    mine, theirs = start_login(client, platform), start_login(client, platform)
    token = platform.sign(platform.claims(mine.nonce))
    response = post_launch(client, mine, token, cookie=theirs.cookie)
    assert response.status_code == 400
    assert response.json()["code"] == "lti_state_invalid"


def test_sec02_a_state_older_than_five_minutes_is_refused(configure, platform, core_engine):
    client, _ = configure(platform)
    login = start_login(client, platform)
    with core_engine.begin() as conn:
        conn.execute(
            update(lti_states).values(expires_at=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1))
        )
    response = post_launch(client, login, platform.sign(platform.claims(login.nonce)))
    assert response.status_code == 400
    assert response.json()["code"] == "lti_state_invalid"


def test_sec02_a_replayed_launch_is_refused_and_audited(configure, platform, core_engine):
    client, _ = configure(platform)
    login = start_login(client, platform)
    token = platform.sign(platform.claims(login.nonce))
    assert post_launch(client, login, token).status_code == 303
    replay = post_launch(client, login, token)
    assert replay.status_code == 401
    assert replay.json()["code"] == "lti_nonce_replayed"
    entry = tail(core_engine)[0]
    assert entry["action"] == "lti.launch_refused"
    assert entry["detail"] == {
        "code": "lti_nonce_replayed",
        "issuer": platform.issuer,
        "registration": platform.registration_id,
    }


def test_sec02_a_token_within_the_clock_tolerance_is_accepted(configure, platform):
    client, _ = configure(platform)
    now = int(time.time())
    assert launch(client, platform, iat=now + 30, exp=now + 300).status_code == 303
    assert launch(client, platform, iat=now - 300, exp=now - 30).status_code == 303


def test_sec02_several_audiences_pass_when_azp_is_ours(configure, platform):
    client, _ = configure(platform)
    response = launch(client, platform, aud=[platform.client_id, "other"], azp=platform.client_id)
    assert response.status_code == 303


def test_sec02_an_issuer_that_looks_like_personal_data_stays_out_of_the_audit_log(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    login = start_login(client, platform)
    token = platform.sign(platform.claims(login.nonce, iss="anna.paraudzina@platform.test"))
    response = post_launch(client, login, token)
    assert response.json()["code"] == "lti_issuer_unknown"
    assert "issuer" not in tail(core_engine)[0]["detail"]


def test_sec02_a_deactivated_user_is_refused(configure, platform, core_engine):
    client, _ = configure(platform)
    assert launch(client, platform).status_code == 303
    user = user_of(core_engine, platform)
    with core_engine.begin() as conn:
        conn.execute(update(users).where(users.c.id == user.id).values(active=False))
    response = launch(client, platform)
    assert response.status_code == 403
    assert response.json()["code"] == "lti_user_inactive"
    entry = tail(core_engine)[0]
    assert entry["action"] == "lti.launch_refused"
    assert entry["detail"]["code"] == "lti_user_inactive"


# --- the pseudonymous user -------------------------------------------------------------------


def test_adr0012_the_first_launch_creates_a_user_and_the_second_finds_it(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    before = user_count(core_engine)
    first = token_claims(session_of(client, launch(client, platform)))
    assert user_count(core_engine) == before + 1
    second = token_claims(session_of(client, launch(client, platform)))
    assert user_count(core_engine) == before + 1
    assert first["sub"] == second["sub"]
    assert tail(core_engine)[0]["detail"]["created"] is False

    other = token_claims(session_of(client, launch(client, platform, sub="platform-user-2")))
    assert other["sub"] != first["sub"]
    assert user_count(core_engine) == before + 2


def test_adr0012_a_launched_user_is_pseudonymous_and_marked_with_its_registration(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    assert launch(client, platform).status_code == 303
    user = user_of(core_engine, platform)
    assert user.id.startswith("zs-") and len(user.id) == 11
    assert user.demo is False
    assert user.active is True
    with core_engine.connect() as conn:
        identity = conn.execute(
            select(lti_identities).where(lti_identities.c.user_id == user.id)
        ).one()
    assert identity.registration_id == platform.registration_id
    assert identity.issuer == platform.issuer
    assert identity.subject == "platform-user-1"


def test_adr0012_no_name_and_no_email_of_the_launch_reaches_a_table_or_the_audit_log(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    session = session_of(client, launch(client, platform))
    assert "paraudzina" not in str(session).lower()
    assert "paraudzina" not in str(token_claims(session)).lower()
    tables = (
        "users",
        "groups",
        "memberships",
        "audit_log",
        "lti_identities",
        "lti_contexts",
        "lti_states",
        "lti_launch_codes",
        "lti_deep_link_requests",
    )
    with core_engine.connect() as conn:
        for table in tables:
            dump = conn.execute(
                text(f"SELECT coalesce(string_agg(t::text, ' '), '') FROM {table} t")
            )
            content = dump.scalar_one().lower()
            assert "paraudzina" not in content, table
            assert "anna" not in content, table


def test_sec03_a_launched_user_has_no_password_and_cannot_use_the_login_route(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    assert launch(client, platform).status_code == 303
    user = user_of(core_engine, platform)
    for password in ("", "!", PASSWORD, user.password_hash):
        answer = client.post(
            "/v1/auth/login", json={"username": user.username, "password": password}
        )
        assert answer.status_code == 401


# --- roles and clearance ---------------------------------------------------------------------


def test_sec03_the_role_follows_the_registrations_role_table(configure, platform, core_engine):
    table = {LEARNER: "learner", INSTRUCTOR: "instructor", ADMINISTRATOR: "admin"}
    client, _ = configure(platform, registrations=[platform.registration(roles=table)])
    as_instructor = launch(
        client, platform, sub="teacher", **{LTI + "roles": [INSTRUCTOR, CONTENT_DEVELOPER]}
    )
    assert token_claims(session_of(client, as_instructor))["roles"] == ["instructor"]
    as_admin = launch(client, platform, sub="boss", **{LTI + "roles": [ADMINISTRATOR, LEARNER]})
    assert token_claims(session_of(client, as_admin))["roles"] == ["admin", "learner"]


def test_sec03_a_later_launch_with_another_role_changes_it_and_audits_the_change(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    first = token_claims(session_of(client, launch(client, platform)))
    again = launch(client, platform, **{LTI + "roles": [INSTRUCTOR]})
    assert token_claims(session_of(client, again))["roles"] == ["instructor"]
    access, launched = tail(core_engine, 2)
    assert launched["action"] == "lti.launch"
    assert access["action"] == "user.access"
    assert access["target"] == first["sub"]
    assert access["detail"] == {
        "old_roles": ["learner"],
        "new_roles": ["instructor"],
        "old_clearance": "public",
        "new_clearance": "public",
        "via": "lti",
    }
    same = launch(client, platform, **{LTI + "roles": [INSTRUCTOR]})
    assert same.status_code == 303
    assert [entry["action"] for entry in tail(core_engine, 2)] == ["lti.launch", "lti.launch"]


@pytest.mark.parametrize("role", ["medical_reviewer", "ai_service", "owner"])
def test_sec03_a_role_table_cannot_map_to_the_medical_reviewer_or_an_unknown_role(role):
    platform = Platform()
    with pytest.raises(ValidationError):
        lti_settings([platform.registration(roles={INSTRUCTOR: role})])


def test_sec03_clearance_never_comes_from_a_launch(configure, platform, core_engine):
    client, _ = configure(platform)
    loud = {
        "clearance": "restricted",
        LTI + "custom": {"target": "dashboard", "clearance": "restricted"},
        LTI + "roles": [INSTRUCTOR],
    }
    first = token_claims(session_of(client, launch(client, platform, **loud)))
    assert first["clearance"] == "public"

    with core_engine.begin() as conn:  # an administrator of ours raises it
        conn.execute(update(users).where(users.c.id == first["sub"]).values(clearance="internal"))
    second = token_claims(session_of(client, launch(client, platform, **loud)))
    assert second["clearance"] == "internal"
    assert user_of(core_engine, platform).clearance == "internal"


# --- groups ----------------------------------------------------------------------------------


def test_int01_the_context_maps_to_one_group_and_the_user_joins_with_the_launch_role(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    learner = session_of(client, launch(client, platform, sub="learner-a"))
    teacher = session_of(
        client, launch(client, platform, sub="teacher-a", **{LTI + "roles": [INSTRUCTOR]})
    )
    elsewhere = session_of(
        client,
        launch(client, platform, sub="learner-a", **{LTI + "context": {"id": "context-2"}}),
    )
    group_id = learner["launch"]["group_id"]
    assert teacher["launch"]["group_id"] == group_id
    assert elsewhere["launch"]["group_id"] != group_id
    with core_engine.connect() as conn:
        label = conn.execute(select(groups.c.label).where(groups.c.id == group_id)).scalar_one()
        members = conn.execute(
            select(memberships.c.user_id, memberships.c.member_role).where(
                memberships.c.group_id == group_id
            )
        ).all()
    assert label == "Course one"
    assert sorted(members) == sorted(
        [
            (token_claims(learner)["sub"], "learner"),
            (token_claims(teacher)["sub"], "instructor"),
        ]
    )
    listed = client.get(
        "/v1/groups", headers={"Authorization": f"Bearer {teacher['access_token']}"}
    )
    assert {"id": group_id, "label": "Course one", "member_role": "instructor"} in listed.json()


# --- several registrations -------------------------------------------------------------------


def test_int01_two_platforms_work_side_by_side_with_their_own_keys_and_users(
    configure, core_engine
):
    tag = uuid.uuid4().hex[:8]
    first = Platform(issuer=f"https://one-{tag}.test", registration_id="one")
    second = Platform(
        issuer=f"https://two-{tag}.test",
        registration_id="two",
        client_id="tool-at-two",
        deployment_id="d-two",
    )
    client, _ = configure(first, second)
    at_first = token_claims(session_of(client, launch(client, first, sub="same-subject")))
    at_second = token_claims(session_of(client, launch(client, second, sub="same-subject")))
    assert at_first["sub"] != at_second["sub"]
    assert tail(core_engine)[0]["target"] == "two"

    # A token of one platform never passes in a launch that the other started.
    login = start_login(client, second)
    response = post_launch(client, login, first.sign(first.claims(login.nonce)))
    assert response.json()["code"] == "lti_issuer_unknown"
    forged = second.claims(login.nonce)
    response = post_launch(client, login, first.sign(forged, kid=second.kid))
    assert response.json()["code"] == "lti_signature_invalid"


def test_int01_one_issuer_with_two_clients_needs_the_client_id(configure, core_engine):
    issuer = f"https://shared-{uuid.uuid4().hex[:8]}.test"
    first = Platform(issuer=issuer, registration_id="shared-a", client_id="client-a")
    second = Platform(
        issuer=issuer,
        registration_id="shared-b",
        client_id="client-b",
        key=first.key,
        kid=first.kid,
    )
    client, _ = configure(first, registrations=[first.registration(), second.registration()])
    answer = client.get(
        "/v1/lti/login", params=first.login_params(client_id=None), follow_redirects=False
    )
    assert answer.status_code == 400
    assert answer.json()["code"] == "lti_platform_unknown"
    assert start_login(client, second).params["client_id"] == "client-b"
    a = token_claims(session_of(client, launch(client, first)))
    b = token_claims(session_of(client, launch(client, second)))
    assert a["sub"] == b["sub"]  # one issuer, one subject, one user


# --- the session exchange --------------------------------------------------------------------


def test_sec02_the_code_works_once(configure, platform, core_engine):
    client, _ = configure(platform)
    code = code_of(launch(client, platform))
    assert exchange(client, code).status_code == 200
    again = exchange(client, code)
    assert again.status_code == 401
    assert again.json()["code"] == "lti_code_invalid"
    entry = tail(core_engine)[0]
    assert entry["action"] == "lti.launch_refused"
    assert entry["detail"] == {"code": "lti_code_invalid"}


def test_sec02_the_code_expires_after_sixty_seconds(configure, platform, core_engine):
    client, _ = configure(platform)
    code = code_of(launch(client, platform))
    with core_engine.connect() as conn:
        row = conn.execute(
            select(lti_launch_codes).order_by(lti_launch_codes.c.created_at.desc()).limit(1)
        ).one()
    lifetime = (row.expires_at - row.created_at).total_seconds()
    assert 59 <= lifetime <= 61
    assert code not in str(row)  # only a hash of the code is stored
    with core_engine.begin() as conn:
        conn.execute(
            update(lti_launch_codes).values(
                expires_at=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
            )
        )
    answer = exchange(client, code)
    assert answer.status_code == 401
    assert answer.json()["code"] == "lti_code_invalid"


def test_sec02_an_unknown_code_is_refused_and_a_malformed_body_is_unprocessable(
    configure, platform
):
    client, _ = configure(platform)
    answer = exchange(client, "a-code-core-never-issued-0123456789")
    assert answer.status_code == 401
    assert answer.json()["code"] == "lti_code_invalid"
    assert exchange(client, "short").status_code == 422
    assert client.post("/v1/lti/session", json={"code": "c" * 30, "x": 1}).status_code == 422


def test_sec02_a_user_deactivated_after_the_launch_gets_no_session(
    configure, platform, core_engine
):
    client, _ = configure(platform)
    code = code_of(launch(client, platform))
    with core_engine.begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == user_of(core_engine, platform).id)
            .values(active=False)
        )
    assert exchange(client, code).json()["code"] == "lti_code_invalid"


# --- keys ------------------------------------------------------------------------------------


def test_adr0006_the_platforms_key_set_is_fetched_once_and_cached(configure, platform):
    client, key_sets = configure(platform)
    assert launch(client, platform).status_code == 303
    assert launch(client, platform).status_code == 303
    assert key_sets.calls == [platform.key_set_url]


def test_adr0006_a_rotated_platform_key_is_found_by_a_fresh_fetch(configure, platform, monkeypatch):
    monkeypatch.setattr(lti_keys, "REFETCH_AFTER_S", 0)
    client, key_sets = configure(platform)
    assert launch(client, platform).status_code == 303
    platform.key, platform.kid = new_key(), "rotated"
    assert launch(client, platform).status_code == 303
    assert len(key_sets.calls) == 2


def test_adr0006_inline_keys_need_no_fetch(configure, platform):
    registration = platform.registration(key_set_url=None, keys=platform.jwks()["keys"])
    client, key_sets = configure(platform, registrations=[registration])
    assert launch(client, platform).status_code == 303
    assert key_sets.calls == []


def test_adr0006_an_unreachable_key_set_refuses_the_launch(configure, platform, core_engine):
    client, _ = configure(platform)

    def unreachable(url: str) -> dict:
        raise OSError("no route")

    app.dependency_overrides[lti_keys.get_key_set_fetcher] = lambda: unreachable
    response = launch(client, platform)
    assert response.status_code == 401
    assert response.json()["code"] == "lti_signature_invalid"


def test_adr0006_our_key_set_shows_the_public_half_of_the_configured_key(configure, platform):
    key = new_key()
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    client, _ = configure(platform, lti_private_key=pem)
    answer = client.get("/v1/lti/jwks")
    assert answer.status_code == 200
    assert answer.headers["cache-control"] == "public, max-age=300"
    (jwk,) = answer.json()["keys"]
    assert set(jwk) == {"kty", "kid", "use", "alg", "n", "e"}
    assert (jwk["kty"], jwk["use"], jwk["alg"]) == ("RSA", "sig", "RS256")
    signed = jwt.encode({"x": 1}, key, algorithm="RS256")
    assert jwt.decode(signed, jwt.PyJWK(jwk).key, algorithms=["RS256"]) == {"x": 1}
    assert client.get("/v1/lti/jwks").json()["keys"][0]["kid"] == jwk["kid"]


def test_adr0006_a_key_file_supplies_the_signing_key(configure, platform, tmp_path):
    key = new_key()
    path = tmp_path / "lti-key.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    client, _ = configure(platform, lti_private_key_file=str(path))
    (jwk,) = client.get("/v1/lti/jwks").json()["keys"]
    signed = jwt.encode({"x": 1}, key, algorithm="RS256")
    assert jwt.decode(signed, jwt.PyJWK(jwk).key, algorithms=["RS256"]) == {"x": 1}


def test_adr0006_dev_without_a_key_serves_a_generated_one(configure, platform):
    client, _ = configure(platform)
    (jwk,) = client.get("/v1/lti/jwks").json()["keys"]
    assert jwk["kid"]


# --- configuration ---------------------------------------------------------------------------

PROD = {
    "env": "prod",
    "jwt_secret": "a-private-secret-of-more-than-32-characters",
    "dev_user_password": "a-private-demo-password",
}


def test_sec02_prod_refuses_registrations_without_a_signing_key_or_public_urls():
    registration = Platform().registration()
    with pytest.raises(ValidationError, match="CORE_LTI_PRIVATE_KEY"):
        Settings(
            **PROD, lti_registrations=[registration], lti_tool_url=TOOL_URL, lti_web_url=WEB_URL
        )
    with pytest.raises(ValidationError, match="CORE_LTI_TOOL_URL"):
        Settings(env="dev", lti_registrations=[registration])
    Settings(**PROD)  # no registration, nothing to supply


def test_int01_registrations_load_from_the_environment_or_a_file(monkeypatch, tmp_path):
    import json

    first = Platform(registration_id="from-env")
    second = Platform(issuer="https://file.test", registration_id="from-file")
    path = tmp_path / "registrations.json"
    path.write_text(json.dumps([second.registration()]), encoding="utf-8")
    monkeypatch.setenv("CORE_LTI_REGISTRATIONS", json.dumps([first.registration()]))
    monkeypatch.setenv("CORE_LTI_REGISTRATIONS_FILE", str(path))
    monkeypatch.setenv("CORE_LTI_TOOL_URL", TOOL_URL)
    monkeypatch.setenv("CORE_LTI_WEB_URL", WEB_URL)
    settings = Settings()
    assert [r.id for r in settings.lti_registrations] == ["from-env", "from-file"]


@pytest.mark.parametrize(
    "broken",
    [
        {"presentation": "popup"},
        {"deployment_ids": []},
        {"key_set_url": None},
        {"auth_login_url": "not a url"},
        {"id": "Has Spaces"},
    ],
)
def test_int01_a_broken_registration_stops_the_start(broken):
    with pytest.raises(ValidationError):
        lti_settings([Platform().registration(**broken)])


def test_int01_two_registrations_cannot_share_an_id_or_an_issuer_and_client():
    one = Platform()
    with pytest.raises(ValidationError):
        lti_settings([one.registration(), one.registration(id="other")])
    with pytest.raises(ValidationError):
        lti_settings([one.registration(), Platform(issuer="https://b.test").registration()])


def test_adr0006_a_retired_public_key_stays_in_our_key_set(configure, platform, tmp_path):
    retired = new_key()
    path = tmp_path / "retired.pem"
    path.write_bytes(
        retired.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    client, _ = configure(platform, lti_retired_public_keys_file=str(path))
    current, old = client.get("/v1/lti/jwks").json()["keys"]
    assert current["kid"] != old["kid"]
    signed = jwt.encode({"x": 1}, retired, algorithm="RS256")
    assert jwt.decode(signed, jwt.PyJWK(old).key, algorithms=["RS256"]) == {"x": 1}
