"""INT-01, SEC-02: a dev deployment's stand-in platform runs a real launch, only there (#258)."""

import re
from html import unescape
from urllib.parse import urlsplit

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text

from app import lti_dev_platform
from app.config import Settings, get_settings
from app.main import app
from tests.conftest import PASSWORD, SECRET
from tests.lti_platform import TOOL_URL, WEB_URL, code_of

BASE = "/v1/dev/lti-platform"
MODULE = "5d2a9f64-3f3b-4c8e-8a57-6c1d2e9b7f22"


def settings(**more) -> Settings:
    values = {
        "env": "dev",
        "jwt_secret": SECRET,
        "dev_user_password": PASSWORD,
        "lti_tool_url": TOOL_URL,
        "lti_web_url": WEB_URL,
        "lti_dev_platform": True,
        **more,
    }
    return Settings(**values)


@pytest.fixture
def client(db_app, core_engine):
    configured = settings()
    app.dependency_overrides[get_settings] = lambda: configured
    yield TestClient(db_app)
    with core_engine.begin() as conn:
        conn.execute(text("DELETE FROM groups WHERE id IN (SELECT group_id FROM lti_contexts)"))
        conn.execute(text("DELETE FROM users WHERE id IN (SELECT user_id FROM lti_identities)"))
        conn.execute(text("DELETE FROM lti_states"))


def path_of(url: str) -> str:
    """The path core serves for a public URL of the tool."""
    assert url.startswith(TOOL_URL), url
    parts = urlsplit(url[len(TOOL_URL) :])
    return parts.path + ("?" + parts.query if parts.query else "")


def run_launch(client: TestClient, **link):
    """Click a launch link and follow the browser through login, authorization, and launch."""
    started = client.get(f"{BASE}/start", params=link, follow_redirects=False)
    assert started.status_code == 302, started.text
    login = client.get(path_of(started.headers["location"]), follow_redirects=False)
    assert login.status_code == 302, login.text
    cookie = login.headers["set-cookie"].split(";")[0]
    form = client.get(path_of(login.headers["location"]))
    assert form.status_code == 200, form.text
    action = unescape(re.search(r'action="([^"]+)"', form.text).group(1))
    fields = {
        name: unescape(value)
        for name, value in re.findall(r'name="(\w+)" value="([^"]*)"', form.text)
    }
    return client.post(
        path_of(action), data=fields, headers={"cookie": cookie}, follow_redirects=False
    )


def test_int01_a_link_of_the_stand_in_platform_lands_a_learner_in_a_session(client):
    launched = run_launch(client, target="module", module_id=MODULE, role="learner", locale="en")
    session = client.post("/v1/lti/session", json={"code": code_of(launched)}).json()
    claims = jwt.decode(session["access_token"], SECRET, algorithms=["HS256"])
    assert claims["roles"] == ["learner"]
    assert claims["clearance"] == "public"
    assert session["launch"]["target"] == {"target": "module", "module_id": MODULE}
    assert session["launch"]["locale"] == "en"
    assert session["launch"]["group_id"].startswith("grp-")


@pytest.mark.parametrize("role", ["instructor", "content_owner"])
def test_int01_the_stand_in_platform_launches_staff_roles(client, role):
    launched = run_launch(client, target="course_admin", role=role)
    session = client.post("/v1/lti/session", json={"code": code_of(launched)}).json()
    claims = jwt.decode(session["access_token"], SECRET, algorithms=["HS256"])
    assert claims["roles"] == [role]


def test_sec02_the_stand_in_platform_never_launches_an_administrator(client):
    assert (
        client.get(f"{BASE}/start", params={"target": "dashboard", "role": "admin"}).status_code
        == 400
    )
    registration = lti_dev_platform.registration(TOOL_URL)
    assert set(registration.roles.values()) == {"learner", "instructor", "content_owner"}


def test_int01_the_course_page_lists_launch_links(client):
    page = client.get(f"{BASE}/course")
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert "start?role=instructor&amp;target=dashboard" in page.text
    assert "start?role=learner&amp;target=search" in page.text
    assert "<iframe" not in page.text
    framed = client.get(f"{BASE}/course", params={"frame": 1})
    assert '<iframe name="tool"' in framed.text
    assert 'target="tool"' in framed.text


def test_sec02_the_authorization_endpoint_posts_to_the_tool_only(client):
    answer = client.get(
        f"{BASE}/auth",
        params={
            "client_id": lti_dev_platform.CLIENT_ID,
            "redirect_uri": "https://elsewhere.test/collect",
            "login_hint": "e30=",
            "state": "s",
            "nonce": "n",
        },
    )
    assert answer.status_code == 400


@pytest.mark.parametrize("path", ["/course", "/start?target=dashboard", "/auth"])
def test_sec02_without_the_switch_the_stand_in_platform_does_not_exist(db_app, path):
    off = Settings(env="dev", jwt_secret=SECRET, dev_user_password=PASSWORD)
    app.dependency_overrides[get_settings] = lambda: off
    client = TestClient(db_app)
    assert client.get(BASE + path).status_code == 404
    assert client.get("/v1/lti/jwks").json()["code"] == "lti_disabled"


def test_sec02_the_switch_is_refused_outside_dev():
    with pytest.raises(ValidationError, match="CORE_LTI_DEV_PLATFORM"):
        settings(
            env="prod",
            jwt_secret="a-private-secret-of-more-than-32-characters",
            dev_user_password="a-private-demo-password",
        )


def test_int01_the_stand_in_platform_sits_beside_configured_registrations():
    from tests.lti_platform import Platform

    configured = settings(lti_registrations=[Platform().registration()])
    assert [r.id for r in configured.lti_registrations] == ["platform-a", "dev-platform"]


def test_int01_the_routes_of_the_stand_in_platform_stay_out_of_the_contract():
    assert not [path for path in app.openapi()["paths"] if path.startswith(BASE)]


# --- deep linking (#259) ---------------------------------------------------------------------


def test_int02_the_stand_in_platform_sends_an_instructor_to_the_picker_and_reads_the_answer(
    client, db_app
):
    page = client.get(f"{BASE}/course")
    assert "start?deep_link=1&amp;role=instructor" in page.text
    launched = run_launch(client, deep_link=1, role="instructor")
    session = client.post("/v1/lti/session", json={"code": code_of(launched)}).json()
    context = session["launch"]
    assert context["message_type"] == "LtiDeepLinkingRequest"
    assert context["target"] is None
    assert context["deep_link"]["accept_multiple"] is True

    instructor = TestClient(db_app, headers={"Authorization": f"Bearer {session['access_token']}"})
    answer = instructor.post(
        "/v1/lti/deep-link-response",
        json={
            "deep_link_id": context["deep_link"]["deep_link_id"],
            "items": [
                {"target": {"target": "search"}, "title": "Meklēt <doktrīnā>"},
                {"target": {"target": "dashboard"}},
            ],
        },
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["return_url"] == f"{TOOL_URL}{BASE}/deep-link-return"

    stored = client.post(path_of(answer.json()["return_url"]), data={"JWT": answer.json()["jwt"]})
    assert stored.status_code == 200, stored.text
    assert "Meklēt &lt;doktrīnā&gt;" in stored.text
    assert "start?role=learner&amp;target=search" in stored.text
    assert "start?role=instructor&amp;target=dashboard" in stored.text


def test_sec02_the_stand_in_platform_refuses_a_response_the_tool_did_not_sign(client):
    forged = jwt.encode({"iss": lti_dev_platform.CLIENT_ID}, SECRET, algorithm="HS256")
    for token in (forged, "", "not-a-token"):
        answer = client.post(f"{BASE}/deep-link-return", data={"JWT": token})
        assert answer.status_code == 400


def test_sec02_without_the_switch_the_return_url_does_not_exist(db_app):
    off = Settings(env="dev", jwt_secret=SECRET, dev_user_password=PASSWORD)
    app.dependency_overrides[get_settings] = lambda: off
    assert TestClient(db_app).post(f"{BASE}/deep-link-return", data={"JWT": "x"}).status_code == 404
