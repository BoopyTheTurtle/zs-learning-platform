"""A stand-in learning platform for demos on a dev deployment (#258, spec #216).

It shows "open from the platform" without a platform: a page that looks like a platform's course
lists launch links, and each link runs a real LTI 1.3 launch against core's own routes. The
stand-in signs its id tokens with a key that lives as long as the process, and core verifies
them like any platform's.

It exists only when `CORE_ENV=dev` and `CORE_LTI_DEV_PLATFORM=1`. Settings refuse the switch
outside dev, and every route here answers 404 without it. It hands out sessions for made-up
learners and instructors, as the dev sign-in does with its shared password; it never maps an
administrator.

It also plays the platform's side of deep linking (#259): a link sends an instructor to the
content picker, and the stand-in reads the tool's signed response, as a platform would, and shows
the links it would store.

And it plays a gradebook (#260): a launch of a test names a line item at the stand-in, core's
worker asks the stand-in for a token and posts the score, and the course page shows what
arrived. The gradebook lives in the process's memory and holds the made-up subjects only.
"""

from __future__ import annotations

import base64
import html
import json
import secrets
import time
from functools import lru_cache
from typing import Annotated
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, select

from app import lti, lti_deep_link, lti_grades, lti_keys, lti_services
from app.config import Settings, get_settings
from app.course_tables import learning_courses, learning_modules
from app.deps import get_conn
from app.lti_config import LIS_MEMBERSHIP, Registration
from app.routes_lti import form_fields

PATH = "/v1/dev/lti-platform"
REGISTRATION_ID = "dev-platform"
CLIENT_ID = "dev-tool"
DEPLOYMENT_ID = "dev-deployment"
CONTEXT = {"id": "demo-course", "label": "DEMO", "title": "Demo kurss (platforma)"}
ROLES = {
    "learner": LIS_MEMBERSHIP + "Learner",
    "instructor": LIS_MEMBERSHIP + "Instructor",
    "content_owner": LIS_MEMBERSHIP + "ContentDeveloper",
}

router = APIRouter(include_in_schema=False)


@lru_cache(maxsize=1)
def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def issuer(tool_url: str) -> str:
    return tool_url + PATH


def internal(settings: Settings) -> str:
    """The stand-in's base URL as core's own worker reaches it."""
    return settings.lti_dev_platform_internal_url.rstrip("/") + PATH


def registration(tool_url: str, internal_url: str = "http://127.0.0.1:8001") -> Registration:
    """The stand-in's registration, with its public key inline: core fetches no key. Its token
    endpoint is core itself, so a returned score stays inside the process's own host."""
    return Registration(
        id=REGISTRATION_ID,
        issuer=issuer(tool_url),
        client_id=CLIENT_ID,
        deployment_ids=[DEPLOYMENT_ID],
        auth_login_url=issuer(tool_url) + "/auth",
        keys=[lti_keys.public_jwk(_key().public_key())],
        token_url=internal_url + PATH + "/token",
        roles={uri: role for role, uri in ROLES.items()},
    )


def dev_settings(settings: Annotated[Settings, Depends(get_settings)]) -> Settings:
    if settings.env != "dev" or not settings.lti_dev_platform:
        raise HTTPException(status_code=404, detail="Not Found")
    return settings


DevSettings = Annotated[Settings, Depends(dev_settings)]


def _encode(value: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode()


def _decode(value: str) -> dict:
    try:
        decoded = json.loads(base64.urlsafe_b64decode(value.encode()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="bad login hint") from exc
    if not isinstance(decoded, dict):
        raise HTTPException(status_code=400, detail="bad login hint")
    return decoded


def _link(label: str, role: str, frame: bool, **target: str) -> str:
    query = urlencode({"role": role, **target})
    where = ' target="tool"' if frame else ""
    return f'<a href="start?{html.escape(query)}"{where}>{html.escape(label)}</a>'


def _item(title: str, frame: bool, roles: tuple[str, ...], **target: str) -> str:
    names = {
        "learner": "audzēknis",
        "instructor": "instruktors",
        "content_owner": "satura īpašnieks",
    }
    links = " · ".join(_link(names[role], role, frame, **target) for role in roles)
    return f"<li>{html.escape(title)} <small>({links})</small></li>"


@router.get(PATH + "/course", response_class=HTMLResponse)
def course_page(
    _: DevSettings, conn: Annotated[Connection, Depends(get_conn)], frame: bool = False
) -> str:
    """The stand-in's course page: one launch link per published course, module, and tool."""
    learner, staff = ("learner",), ("instructor", "content_owner")
    items: list[str] = []
    labels: dict[str, str] = {}  # resource link ID -> what the gradebook calls the column
    courses = conn.execute(
        select(learning_courses.c.id, learning_courses.c.title)
        .where(learning_courses.c.status == "published")
        .order_by(learning_courses.c.created_at)
    ).all()
    for course in courses:
        name = course.title.get("lv") or course.title.get("en") or str(course.id)
        course_id = str(course.id)
        items.append(_item(f"Kurss: {name}", frame, learner, target="course", course_id=course_id))
        modules = conn.execute(
            select(learning_modules.c.id, learning_modules.c.title, learning_modules.c.position)
            .where(learning_modules.c.course_id == course.id)
            .order_by(learning_modules.c.position)
        ).all()
        for module in modules:
            title = module.title.get("lv") or module.title.get("en") or str(module.id)
            label = f"{module.position}. modulis: {title}"
            module_id = str(module.id)
            items.append(_item(label, frame, learner, target="module", module_id=module_id))
            items.append(
                _item(f"{label}, tests", frame, learner, target="module_test", module_id=module_id)
            )
            labels[_link_id({"target": "module_test", "module_id": module_id})] = f"{label}, tests"
        items.append(
            _item(
                f"Noslēguma tests: {name}", frame, learner, target="final_test", course_id=course_id
            )
        )
        labels[_link_id({"target": "final_test", "course_id": course_id})] = (
            f"Noslēguma tests: {name}"
        )
        items.append(
            _item(
                f"Kursa pārvaldība: {name}",
                frame,
                staff,
                target="course_admin",
                course_id=course_id,
            )
        )
    items.append(_item("Jautā doktrīnai (AI palīgs)", frame, learner + staff, target="assistant"))
    items.append(_item("Meklēšana", frame, learner + staff, target="search"))
    items.append(_item("Vērtējamie darbi", frame, ("instructor",), target="review_queue"))
    items.append(_item("Grupas panelis", frame, ("instructor",), target="dashboard"))
    items.append(_item("Kursu pārvaldība", frame, staff, target="course_admin"))
    where = ' target="tool"' if frame else ""
    add = f'<p><a href="start?deep_link=1&amp;role=instructor"{where}>Pievienot saturu</a> '
    add += "<small>(instruktors izvēlas rīka saturu, un platforma saglabā saiti)</small></p>"
    grades = "".join(
        f"<li>{html.escape(labels.get(link, link))} · {html.escape(user)}: "
        f"{html.escape(_shown(score))}</li>"
        for (link, user), score in sorted(_gradebook.items())
    )
    add += "<h2>Vērtējumu žurnāls</h2>" + (
        f"<ul>{grades}</ul>" if grades else "<p><small>Vēl nav neviena vērtējuma.</small></p>"
    )
    switch = (
        '<a href="course">Atvērt saites šajā cilnē</a>'
        if frame
        else '<a href="course?frame=1">Atvērt saites ietvarā šajā lapā</a>'
    )
    tool = (
        '<iframe name="tool" title="Rīks" style="width:100%;height:70vh"></iframe>' if frame else ""
    )
    return (
        '<!doctype html><html lang="lv"><head><meta charset="utf-8">'
        "<title>Mācību platforma (demo)</title></head>"
        '<body style="font-family:sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem">'
        "<h1>Mācību platforma (demo)</h1>"
        "<p>Šī lapa atdarina mācību platformas kursu. Katra saite palaiž rīku ar LTI 1.3, "
        "it kā to atvērtu platformas lietotājs. Tā pastāv tikai izstrādes vidē.</p>"
        f"<p>{switch}</p><h2>{html.escape(CONTEXT['title'])}</h2>"
        f"<ul>{''.join(items)}</ul>{add}{tool}</body></html>"
    )


@router.get(PATH + "/start")
def start(
    settings: DevSettings,
    target: Annotated[str | None, Query(max_length=40)] = None,
    role: Annotated[str, Query(max_length=40)] = "learner",
    course_id: Annotated[str | None, Query(max_length=60)] = None,
    module_id: Annotated[str | None, Query(max_length=60)] = None,
    locale: Annotated[str, Query(max_length=10)] = "lv",
    deep_link: bool = False,
) -> RedirectResponse:
    """A click on a launch link: the platform starts the login at the tool (step 1)."""
    if role not in ROLES:
        raise HTTPException(status_code=400, detail="unknown role")
    if not deep_link and not target:
        raise HTTPException(status_code=400, detail="a link names a target")
    custom = {"target": target, "course_id": course_id, "module_id": module_id}
    hint = {
        "sub": f"demo-{role}-1",
        "role": role,
        "locale": locale,
        "custom": {key: value for key, value in custom.items() if value},
        "deep_link": deep_link,
    }
    query = {
        "iss": issuer(settings.lti_tool_url),
        "login_hint": _encode(hint),
        "target_link_uri": lti.launch_url(settings),
        "client_id": CLIENT_ID,
        "lti_deployment_id": DEPLOYMENT_ID,
    }
    return RedirectResponse(
        f"{settings.lti_tool_url}/v1/lti/login?{urlencode(query)}", status_code=302
    )


@router.get(PATH + "/auth", response_class=HTMLResponse)
def authorize(
    settings: DevSettings,
    client_id: str,
    redirect_uri: str,
    login_hint: str,
    state: str,
    nonce: str,
) -> str:
    """The platform's authorization endpoint: it signs the id token and posts it to the tool."""
    if client_id != CLIENT_ID or redirect_uri != lti.launch_url(settings):
        raise HTTPException(status_code=400, detail="unknown client or redirect")
    hint = _decode(login_hint)
    role = hint.get("role")
    if role not in ROLES:
        raise HTTPException(status_code=400, detail="unknown role")
    now = int(time.time())
    custom = hint.get("custom") if isinstance(hint.get("custom"), dict) else {}
    claims = {
        "iss": issuer(settings.lti_tool_url),
        "aud": CLIENT_ID,
        "sub": str(hint.get("sub"))[:100],
        "iat": now,
        "exp": now + 120,
        "nonce": nonce,
        lti.CLAIM + "message_type": "LtiResourceLinkRequest",
        lti.CLAIM + "version": lti.LTI_VERSION,
        lti.CLAIM + "deployment_id": DEPLOYMENT_ID,
        lti.CLAIM + "target_link_uri": redirect_uri,
        lti.CLAIM + "resource_link": {"id": _link_id(custom)},
        lti.CLAIM + "roles": [ROLES[role]],
        lti.CLAIM + "context": CONTEXT,
        lti.CLAIM + "custom": hint.get("custom"),
        lti.CLAIM + "launch_presentation": {"locale": str(hint.get("locale"))[:10]},
    }
    if custom.get("target") in ("module_test", "final_test"):
        # A test has a gradebook column: the tool posts the score to this line item (#260).
        claims[lti_grades.ENDPOINT_CLAIM] = {
            "scope": [lti_grades.SCOPE_SCORE],
            "lineitem": f"{internal(settings)}/lineitems/{_link_id(custom)}",
        }
    if hint.get("deep_link") is True:
        # The instructor asks to add content: the tool shows its picker and answers the
        # return URL below.
        claims[lti.CLAIM + "message_type"] = "LtiDeepLinkingRequest"
        del claims[lti.CLAIM + "resource_link"], claims[lti.CLAIM + "custom"]
        claims[lti.DEEP_LINK_SETTINGS] = {
            "deep_link_return_url": issuer(settings.lti_tool_url) + "/deep-link-return",
            "accept_types": ["ltiResourceLink"],
            "accept_presentation_document_targets": ["iframe", "window"],
            "accept_multiple": True,
            "data": "demo",
        }
    kid = lti_keys.public_jwk(_key().public_key())["kid"]
    token = jwt.encode(claims, _key(), algorithm="RS256", headers={"kid": kid})
    return (
        '<!doctype html><html lang="lv"><head><meta charset="utf-8"><title>…</title></head>'
        '<body onload="document.forms[0].submit()">'
        f'<form method="post" action="{html.escape(redirect_uri)}">'
        f'<input type="hidden" name="id_token" value="{html.escape(token)}">'
        f'<input type="hidden" name="state" value="{html.escape(state)}">'
        '<noscript><button type="submit">Turpināt</button></noscript>'
        "</form></body></html>"
    )


@router.post(PATH + "/deep-link-return", response_class=HTMLResponse)
async def deep_link_return(settings: DevSettings, request: Request) -> str:
    """The platform's deep-link return URL: verify the tool's response and show its links.

    A platform would store the links in its course. The stand-in keeps nothing: it lists them
    once, each with a launch link, so the round trip is visible.
    """
    token = (await form_fields(request)).get("JWT", "")
    try:
        claims = jwt.decode(
            token,
            lti_keys.signing_key(settings).public_key(),
            algorithms=["RS256"],
            audience=issuer(settings.lti_tool_url),
            issuer=CLIENT_ID,
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=400, detail="bad deep-linking response") from exc
    links: list[str] = []
    content_items = claims.get(lti_deep_link.DL_CLAIM + "content_items")
    for content in content_items if isinstance(content_items, list) else []:
        custom = content.get("custom") if isinstance(content, dict) else None
        if not isinstance(custom, dict) or content.get("type") != "ltiResourceLink":
            continue
        target = {key: str(value) for key, value in custom.items() if isinstance(value, str)}
        column = " · vērtējumu žurnāla aile" if "lineItem" in content else ""
        links.append(_item(str(content.get("title")) + column, False, tuple(ROLES), **target))
    return (
        '<!doctype html><html lang="lv"><head><meta charset="utf-8">'
        "<title>Mācību platforma (demo)</title></head>"
        '<body style="font-family:sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem">'
        "<h1>Mācību platforma (demo)</h1>"
        "<p>Rīks atbildēja ar parakstītu satura izvēli. Īsta platforma šīs saites saglabātu "
        f"kursā.</p><ul>{''.join(links)}</ul>"
        '<p><a href="course">Atpakaļ uz kursu</a></p></body></html>'
    )


# --- the gradebook (#260) --------------------------------------------------------------------

TOKEN_TTL_S = 600
MAX_GRADES = 500

_tokens: dict[str, float] = {}  # token -> when it expires (monotonic)
_gradebook: dict[tuple[str, str], dict] = {}  # (resource link ID, subject) -> the last score


def _link_id(custom: dict) -> str:
    """One resource link per page: the same link every time, as a platform's stored link is."""
    parts = [str(custom.get(key) or "") for key in ("target", "course_id", "module_id")]
    return "-".join(part for part in parts if part)[:200] or "link"


def _shown(score: dict) -> str:
    if score.get("gradingProgress") != "FullyGraded":
        return "gaida vērtējumu"
    return f"{score.get('scoreGiven')} no {score.get('scoreMaximum')}"


@router.post(PATH + "/token")
async def token(settings: DevSettings, request: Request) -> dict:
    """The platform's token endpoint: a client-credentials grant that the tool's key signed."""
    form = await form_fields(request)
    try:
        jwt.decode(
            form.get("client_assertion", ""),
            lti_keys.signing_key(settings).public_key(),
            algorithms=["RS256"],
            audience=internal(settings) + "/token",
            issuer=CLIENT_ID,
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="invalid_client") from exc
    if form.get("grant_type") != "client_credentials":
        raise HTTPException(status_code=400, detail="unsupported_grant_type")
    if form.get("client_assertion_type") != lti_services.ASSERTION_TYPE:
        raise HTTPException(status_code=400, detail="invalid_request")
    now = time.monotonic()
    for old in [value for value, expires in _tokens.items() if expires < now]:
        del _tokens[old]
    issued = secrets.token_urlsafe(32)
    _tokens[issued] = now + TOKEN_TTL_S
    return {
        "access_token": issued,
        "token_type": "Bearer",
        "expires_in": TOKEN_TTL_S,
        "scope": form.get("scope", ""),
    }


@router.post(PATH + "/lineitems/{link_id}/scores", status_code=204)
async def scores(link_id: str, _: DevSettings, request: Request) -> None:
    """The platform's score endpoint: keep the last score of a subject in the link's column."""
    bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
    if _tokens.get(bearer, 0) < time.monotonic():
        raise HTTPException(status_code=401, detail="invalid_token")
    try:
        score = json.loads(await request.body())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="bad score") from exc
    if not isinstance(score, dict) or not isinstance(score.get("userId"), str):
        raise HTTPException(status_code=400, detail="bad score")
    if len(_gradebook) >= MAX_GRADES:
        _gradebook.clear()
    kept = ("scoreGiven", "scoreMaximum", "gradingProgress", "activityProgress", "timestamp")
    _gradebook[(link_id[:200], score["userId"][:100])] = {key: score.get(key) for key in kept}
