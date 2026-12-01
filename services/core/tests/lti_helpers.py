"""Shared fixtures and helpers for the tests of the LTI services (#259, #260, #261).

A test module takes the fixtures by assignment, as the course tests do:
`configure = lti_helpers.configure`.
"""

import uuid

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import audit, lti_keys
from app.config import Settings, get_settings
from app.lti_tables import lti_identities
from app.main import app
from app.models import users
from tests.conftest import PASSWORD, SECRET, make_token
from tests.lti_platform import (
    DEEP_LINK_SETTINGS,
    INSTRUCTOR,
    LTI,
    TOOL_URL,
    WEB_URL,
    KeySets,
    Platform,
    code_of,
    launch,
)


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


def audit_count(engine) -> int:
    with engine.connect() as conn:
        return audit.verify(conn).entries


def session_of(client: TestClient, response) -> dict:
    answer = client.post("/v1/lti/session", json={"code": code_of(response)})
    assert answer.status_code == 200, answer.text
    return answer.json()


def token_claims(session: dict) -> dict:
    return jwt.decode(session["access_token"], SECRET, algorithms=["HS256"])


def as_session(db_app, session: dict) -> TestClient:
    """A client that carries the session a launch opened."""
    return TestClient(db_app, headers={"Authorization": f"Bearer {session['access_token']}"})


def launched(db_app, client: TestClient, platform: Platform, **claims):
    """One launch, traded for its session: the session's client and the launch context."""
    session = session_of(client, launch(client, platform, **claims))
    return as_session(db_app, session), session["launch"]


def user_of(engine, platform: Platform, sub: str = "platform-user-1"):
    with engine.connect() as conn:
        return conn.execute(
            select(users)
            .join(lti_identities, lti_identities.c.user_id == users.c.id)
            .where(lti_identities.c.issuer == platform.issuer, lti_identities.c.subject == sub)
        ).first()


def own_course(db_app, client: TestClient, platform: Platform, engine, course_id: str, sub: str):
    """Make the platform's instructor `sub` the course's owner (#305): a launch at a tool creates
    the user, and a content owner transfers the course to them. Only the owner's launch assigns
    the course to the context's group."""
    launch(client, platform, sub=sub, **{LTI + "roles": [INSTRUCTOR], LTI + "custom": TOOL})
    teacher = user_of(engine, platform, sub)
    owner = TestClient(
        db_app, headers={"Authorization": f"Bearer {make_token('zs-owner', 'content_owner')}"}
    )
    moved = owner.put(f"/v1/courses/{course_id}/owner", json={"owner_id": teacher.id})
    assert moved.status_code == 200, moved.text
    return teacher


TOOL = {"target": "dashboard"}


def deep_link_claims(platform: Platform, **settings) -> dict:
    """The claims that turn a launch into a deep-linking request by an instructor."""
    return {
        LTI + "message_type": "LtiDeepLinkingRequest",
        LTI + "roles": [INSTRUCTOR],
        LTI + "custom": None,
        LTI + "resource_link": None,
        DEEP_LINK_SETTINGS: {
            "deep_link_return_url": f"{platform.issuer}/deep-link-return",
            "accept_types": ["ltiResourceLink"],
            "accept_multiple": True,
            "data": "opaque-1",
            **settings,
        },
    }
