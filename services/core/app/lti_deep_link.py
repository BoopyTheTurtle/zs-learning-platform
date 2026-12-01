"""The deep-linking response of the LTI 1.3 tool (#259, spec #216; Deep Linking 2.0).

An instructor in the platform's course asks to add content. The launch stored the request
(`lti_deep_link_requests`); the web app shows the picker and posts the choice here. Core answers
a JWT signed with our key that names one resource link per item. The platform stores the links,
and each later launch of one carries its `target` back in the custom parameters.

A request is answered once. A response links only what the caller may see.
"""

from __future__ import annotations

import datetime as dt
import secrets
import time
from typing import Any

import jwt
from fastapi import HTTPException
from sqlalchemy import Connection, select, update

from app import audit, courses_service, lti, lti_keys
from app.config import Settings
from app.errors import DomainError
from app.identity import Principal
from app.lti_tables import lti_deep_link_requests

DL_CLAIM = "https://purl.imsglobal.org/spec/lti-dl/claim/"
REQUEST_TTL = dt.timedelta(hours=1)
RESPONSE_TTL_S = 300
SCORE_MAXIMUM = 100

# The pages a learner opens: they exist for a learner only once the course is published.
LEARNER_PAGES = frozenset({"course", "module", "module_test", "final_test", "practice"})
GRADED = frozenset({"module_test", "final_test"})

# Default titles of the links, Latvian first (LNG-01). The web app sends its own in the
# language of the launch; these serve a caller that sends none.
TOOL_TITLES = {
    "assistant": "AI palīgs",
    "search": "Meklēšana",
    "review_queue": "Pārskatīšanas rinda",
    "dashboard": "Grupas panelis",
    "course_admin": "Kursu pārvaldība",
}
TITLE_SUFFIX = {
    "module_test": ": tests",
    "final_test": ": noslēguma tests",
    "practice": ": treniņš",
    "assistant": ": AI palīgs",
    "course_admin": ": kursa pārvaldība",
}
MAX_TITLE = 200
TARGET_KEYS = frozenset({"target", "course_id", "module_id"})


def _unknown() -> DomainError:
    return DomainError(404, "lti_deep_link_unknown", "no such deep-linking request")


def _invalid(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def _text(title: Any) -> str:
    if not isinstance(title, dict):
        return ""
    return str(title.get("lv") or title.get("en") or "")


def _checked_item(conn: Connection, principal: Principal, item: dict) -> dict:
    """One item as a target and a title, after the checks a launch of it would also meet."""
    if not item["target"].keys() <= TARGET_KEYS:
        raise _invalid("a target holds target, course_id, and module_id only")
    try:
        target = lti.parse_target(item["target"])
    except ValueError as exc:
        raise _invalid(f"invalid target: {exc}") from exc
    name = target["target"]
    base = ""
    course = None
    if "module_id" in target:
        try:
            module, course = courses_service.require_module(conn, principal, target["module_id"])
        except HTTPException as exc:
            raise _invalid("unknown module") from exc
        base = _text(module.title)
    elif "course_id" in target:
        course = courses_service.visible_course(conn, principal, target["course_id"])
        if course is None:
            raise _invalid("unknown course")
        base = _text(course.title)
    if course is not None and name in LEARNER_PAGES and course.status != "published":
        raise _invalid("the course is not published")
    default = base + TITLE_SUFFIX.get(name, "") if base else TOOL_TITLES.get(name, name)
    return {"target": target, "title": (item.get("title") or default)[:MAX_TITLE]}


def _content_item(settings: Settings, item: dict) -> dict:
    content = {
        "type": "ltiResourceLink",
        "url": lti.launch_url(settings),
        "title": item["title"],
        "custom": item["target"],
    }
    if item["target"]["target"] in GRADED:
        # The platform makes the gradebook column that grade return posts to (#260).
        content["lineItem"] = {"scoreMaximum": SCORE_MAXIMUM, "label": item["title"]}
    return content


def respond(
    conn: Connection, settings: Settings, principal: Principal, deep_link_id: str, items: list[dict]
) -> dict[str, str]:
    """Build the signed response for the caller's own request and close the request."""
    now = dt.datetime.now(dt.UTC)
    mine = (lti_deep_link_requests.c.id == deep_link_id) & (
        lti_deep_link_requests.c.user_id == principal.sub
    )
    request = conn.execute(select(lti_deep_link_requests).where(mine).with_for_update()).first()
    if request is None or request.created_at < now - REQUEST_TTL:
        raise _unknown()
    registration = next(
        (r for r in settings.lti_registrations if r.id == request.registration_id), None
    )
    if registration is None:  # the registration left the configuration after the launch
        raise _unknown()
    if request.used_at is not None:
        raise DomainError(409, "lti_deep_link_used", "this request has its response")
    if len(items) > 1 and not request.accept_multiple:
        raise _invalid("the platform takes one item")
    checked = [_checked_item(conn, principal, item) for item in items]

    conn.execute(update(lti_deep_link_requests).where(mine).values(used_at=now))
    issued = int(time.time())
    claims: dict[str, Any] = {
        "iss": registration.client_id,
        "aud": registration.issuer,
        "iat": issued,
        "exp": issued + RESPONSE_TTL_S,
        "nonce": secrets.token_urlsafe(24),
        lti.CLAIM + "message_type": "LtiDeepLinkingResponse",
        lti.CLAIM + "version": lti.LTI_VERSION,
        lti.CLAIM + "deployment_id": request.deployment_id,
        DL_CLAIM + "content_items": [_content_item(settings, item) for item in checked],
    }
    if request.data is not None:
        claims[DL_CLAIM + "data"] = request.data
    key = lti_keys.signing_key(settings)
    kid = lti_keys.public_jwk(key.public_key())["kid"]
    token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})
    audit.append(
        conn,
        principal.sub,
        "lti.deep_link",
        registration.id,
        {
            "deployment": request.deployment_id,
            "items": [
                {
                    "launch_target": item["target"]["target"],
                    "course_id": item["target"].get("course_id"),
                    "module_id": item["target"].get("module_id"),
                }
                for item in checked
            ],
        },
    )
    return {"return_url": request.return_url, "jwt": token}
