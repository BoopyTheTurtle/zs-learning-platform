"""The LTI 1.3 launch adapter behind the identity port (#257, ADR-0006, ADR-0012).

A platform owns the sign-in. Core verifies the platform's signed launch and then issues its own
session token, the same one a local sign-in gets, so every route keeps reading a `Principal`.

Three steps: `start_login` answers the platform's login initiation with a state and a nonce;
`accept_launch` verifies the id token and maps it to a user, roles, and a group; `open_session`
trades the launch's single-use code for the session. A step that refuses raises `Refusal`; the
route writes the audit entry and answers the code, nothing more.

Core keeps the platform's issuer and subject. It reads no name and no e-mail claim.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

import jwt
from sqlalchemy import Connection, delete, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app import access, audit, dev_idp, lti_config, lti_grades, lti_keys, lti_services
from app.config import Settings
from app.course_tables import learning_course_groups, learning_courses, learning_modules
from app.lti_config import Registration
from app.lti_tables import (
    lti_contexts,
    lti_deep_link_requests,
    lti_identities,
    lti_launch_codes,
    lti_states,
)
from app.models import groups, memberships, users

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
DEEP_LINK_SETTINGS = "https://purl.imsglobal.org/spec/lti-dl/claim/deep_linking_settings"
NRPS_CLAIM = "https://purl.imsglobal.org/spec/lti-nrps/claim/namesroleservice"
MESSAGE_TYPES = ("LtiResourceLinkRequest", "LtiDeepLinkingRequest")
LTI_VERSION = "1.3.0"

STATE_TTL_S = 300
CODE_TTL_S = 60
MAX_TOKEN_AGE_S = 300
CLOCK_TOLERANCE_S = 60
MAX_ID_LENGTH = 255
MAX_LABEL_LENGTH = 200

COOKIE_PREFIX = "lti_state_"
AUDIT_ACTOR = "service:core"

# What each target needs: (required IDs, optional IDs). `practice` takes exactly one of its two.
TARGET_IDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "course": (("course_id",), ()),
    "module": (("module_id",), ()),
    "module_test": (("module_id",), ()),
    "final_test": (("course_id",), ()),
    "practice": ((), ("module_id", "course_id")),
    "assistant": ((), ("course_id",)),
    "search": ((), ()),
    "review_queue": ((), ()),
    "dashboard": ((), ()),
    "course_admin": ((), ("course_id",)),
}

ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"


class Refusal(Exception):
    """A launch step said no. `code` is the contract's `lti_` code; the rest feeds the audit log."""

    def __init__(
        self,
        status_code: int,
        code: str,
        *,
        issuer: Any = None,
        registration: Registration | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.issuer = issuer
        self.registration = registration


def record_refusal(conn: Connection, refusal: Refusal) -> None:
    """Write `lti.launch_refused`: the code, and the issuer when it is a clean coded value."""
    detail: dict[str, Any] = {"code": refusal.code}
    if isinstance(refusal.issuer, str) and refusal.issuer:
        try:
            audit.scrub({"issuer": refusal.issuer})
            detail["issuer"] = refusal.issuer
        except ValueError:
            pass  # too long, or shaped like personal data: the log goes without it
    target = "lti"
    if refusal.registration is not None:
        detail["registration"] = target = refusal.registration.id
    audit.append(conn, AUDIT_ACTOR, "lti.launch_refused", target, detail)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def state_cookie_name(state: str) -> str:
    """One cookie per login, so two launches in two frames do not overwrite each other."""
    return COOKIE_PREFIX + _hash(state)[:16]


def launch_url(settings: Settings) -> str:
    return f"{settings.lti_tool_url}/v1/lti/launch"


# --- step 1: login initiation ----------------------------------------------------------------


@dataclass(frozen=True)
class LoginRedirect:
    location: str
    state: str


def _same_origin(url: str, *bases: str) -> bool:
    if not lti_config.is_http_url(url):
        return False
    origin = urlsplit(url)[:2]
    return any(origin == urlsplit(base)[:2] for base in bases)


def start_login(conn: Connection, settings: Settings, params: dict[str, str]) -> LoginRedirect:
    issuer = params.get("iss")
    login_hint = params.get("login_hint")
    target_link_uri = params.get("target_link_uri")
    if not issuer or not login_hint or not target_link_uri:
        raise Refusal(400, "lti_invalid_request", issuer=issuer)
    registration = lti_config.find(settings.lti_registrations, issuer, params.get("client_id"))
    if registration is None:
        raise Refusal(400, "lti_platform_unknown", issuer=issuer)
    deployment = params.get("lti_deployment_id")
    if deployment and deployment not in registration.deployment_ids:
        raise Refusal(400, "lti_platform_unknown", issuer=issuer, registration=registration)
    if not _same_origin(target_link_uri, settings.lti_tool_url, settings.lti_web_url):
        raise Refusal(400, "lti_target_invalid", issuer=issuer, registration=registration)

    now = _now()
    # Old states and codes leave here, so the tables stay as small as the traffic.
    conn.execute(delete(lti_states).where(lti_states.c.expires_at < now))
    conn.execute(delete(lti_launch_codes).where(lti_launch_codes.c.expires_at < now))
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    conn.execute(
        insert(lti_states).values(
            state_hash=_hash(state),
            nonce=nonce,
            registration_id=registration.id,
            expires_at=now + dt.timedelta(seconds=STATE_TTL_S),
        )
    )
    query = {
        "scope": "openid",
        "response_type": "id_token",
        "response_mode": "form_post",
        "prompt": "none",
        "client_id": registration.client_id,
        "redirect_uri": launch_url(settings),
        "login_hint": login_hint,
        "state": state,
        "nonce": nonce,
    }
    if params.get("lti_message_hint"):
        query["lti_message_hint"] = params["lti_message_hint"]
    separator = "&" if "?" in registration.auth_login_url else "?"
    return LoginRedirect(registration.auth_login_url + separator + urlencode(query), state)


# --- step 2: the launch ----------------------------------------------------------------------


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _verified_claims(
    token: str, registration: Registration, fetcher: lti_keys.KeySetFetcher
) -> dict:
    """Check the signature, issuer, audience, and times. Each failure has its own code."""

    def refuse(code: str, issuer: Any = None) -> Refusal:
        return Refusal(401, code, issuer=issuer, registration=registration)

    try:
        header = jwt.get_unverified_header(token)
        unverified = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise refuse("lti_signature_invalid") from exc
    issuer = unverified.get("iss")
    if header.get("alg") != "RS256":
        raise refuse("lti_signature_invalid", issuer)
    if issuer != registration.issuer:
        raise refuse("lti_issuer_unknown", issuer)
    key = lti_keys.platform_key(registration, header.get("kid"), fetcher)
    if key is None:
        raise refuse("lti_signature_invalid", issuer)
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            options={
                # The signature only: the checks below give each failure its own code.
                "verify_exp": False,
                "verify_iat": False,
                "verify_nbf": False,
                "verify_aud": False,
                "verify_iss": False,
                "verify_sub": False,
                "verify_jti": False,
            },
        )
    except jwt.PyJWTError as exc:
        raise refuse("lti_signature_invalid", issuer) from exc

    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    authorized = claims.get("azp")
    if registration.client_id not in audiences:
        raise refuse("lti_audience_invalid", issuer)
    if len(audiences) > 1 and authorized != registration.client_id:
        raise refuse("lti_audience_invalid", issuer)
    if authorized is not None and authorized != registration.client_id:
        raise refuse("lti_audience_invalid", issuer)

    now = int(time.time())
    expires, issued = claims.get("exp"), claims.get("iat")
    if not _is_int(expires) or not _is_int(issued):
        raise refuse("lti_token_expired", issuer)
    if now >= expires + CLOCK_TOLERANCE_S:
        raise refuse("lti_token_expired", issuer)
    if issued > now + CLOCK_TOLERANCE_S or now - issued > MAX_TOKEN_AGE_S + CLOCK_TOLERANCE_S:
        raise refuse("lti_token_expired", issuer)
    return claims


def _uuid(value: Any) -> str | None:
    """The canonical form of a UUID, None for an absent value; raises ValueError otherwise."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("an ID must be text")
    return str(uuid.UUID(value))


def parse_target(custom: Any) -> dict[str, str]:
    """The contract's `LtiTarget` from a link's custom parameters; raises ValueError if invalid."""
    if not isinstance(custom, dict):
        raise ValueError("no custom parameters")
    name = custom.get("target")
    if not isinstance(name, str) or name not in TARGET_IDS:
        raise ValueError("missing or unknown target")
    ids = {key: _uuid(custom.get(key)) for key in ("course_id", "module_id")}
    required, optional = TARGET_IDS[name]
    if any(ids[key] is None for key in required):
        raise ValueError("a needed ID is missing")
    if name == "practice" and (ids["course_id"] is None) == (ids["module_id"] is None):
        raise ValueError("practice takes a module or a course, not both")
    target = {"target": name}
    for key in required + optional:
        if ids[key] is not None:
            target[key] = ids[key]
    return target


def _locale(claims: dict) -> str:
    presentation = claims.get(CLAIM + "launch_presentation")
    locale = presentation.get("locale") if isinstance(presentation, dict) else None
    if not isinstance(locale, str):
        locale = claims.get("locale")
    return "en" if isinstance(locale, str) and locale.lower().startswith("en") else "lv"


def _mapped_roles(claims: dict, registration: Registration) -> list[str]:
    roles = claims.get(CLAIM + "roles")
    if not isinstance(roles, list):
        return []
    return sorted(
        {registration.roles[r] for r in roles if isinstance(r, str) and r in registration.roles}
    )


def _new_id(conn: Connection, prefix: str, length: int, column) -> str:
    """An opaque ID in the shape the seed uses (`zs-k4m7q2x9`, `grp-4k9x2m`), not yet taken."""
    while True:
        candidate = prefix + "".join(secrets.choice(ID_ALPHABET) for _ in range(length))
        taken = conn.execute(select(column).where(column == candidate)).first()
        if taken is None:
            return candidate


def _lock(conn: Connection, *parts: str) -> None:
    """Serialize first sight of one subject or one context, so two launches create one row."""
    digest = hashlib.sha256("\x1f".join(parts).encode()).digest()
    key = int.from_bytes(digest[:8], "big", signed=True)
    conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})


def lock_user(conn: Connection, registration: Registration, subject: str) -> None:
    _lock(conn, "lti-user", registration.issuer, subject)


def lock_context(conn: Connection, registration: Registration, context_id: str) -> None:
    """A launch takes this lock before its user's, and the roster sync before it changes the
    group, so neither waits for the other in the opposite order."""
    _lock(conn, "lti-context", registration.id, context_id)


def create_user(
    conn: Connection, registration: Registration, subject: str, roles: list[str]
) -> str:
    """A new pseudonymous user for an issuer and subject core has not seen. The caller holds
    `lock_user` and has looked the subject up. A launch and the roster sync (#261) call it."""
    user_id = _new_id(conn, "zs-", 8, users.c.id)
    conn.execute(
        insert(users).values(
            id=user_id,
            # No one signs in with these: the handle is opaque and the hash matches nothing.
            username=f"lti-{user_id}",
            password_hash="!",
            roles=roles,
            clearance="public",
            demo=False,
        )
    )
    conn.execute(
        insert(lti_identities).values(
            user_id=user_id,
            registration_id=registration.id,
            issuer=registration.issuer,
            subject=subject,
        )
    )
    return user_id


def _find_or_create_user(
    conn: Connection, registration: Registration, subject: str, roles: list[str]
) -> tuple[str, bool]:
    """Map issuer and subject to a user. Returns the user's ID and whether this launch made it."""
    lock_user(conn, registration, subject)
    user = conn.execute(
        select(users.c.id, users.c.active, users.c.roles, users.c.clearance)
        .join(lti_identities, lti_identities.c.user_id == users.c.id)
        .where(lti_identities.c.issuer == registration.issuer, lti_identities.c.subject == subject)
        .with_for_update(of=users)
    ).first()
    if user is None:
        return create_user(conn, registration, subject, roles), True
    if not user.active:
        raise Refusal(
            403, "lti_user_inactive", issuer=registration.issuer, registration=registration
        )
    if sorted(user.roles) != roles:
        conn.execute(update(users).where(users.c.id == user.id).values(roles=roles))
        access.stamp(conn, user.id)
        audit.append(
            conn,
            AUDIT_ACTOR,
            "user.access",
            user.id,
            {
                "old_roles": sorted(user.roles),
                "new_roles": roles,
                "old_clearance": user.clearance,
                "new_clearance": user.clearance,
                "via": "lti",
            },
        )
    return user.id, False


def _context_id(context: Any) -> str | None:
    context_id = context.get("id") if isinstance(context, dict) else None
    if not isinstance(context_id, str) or not 0 < len(context_id) <= MAX_ID_LENGTH:
        return None
    return context_id


def _join_group(
    conn: Connection, registration: Registration, context: Any, user_id: str, roles: list[str]
) -> tuple[str | None, bool]:
    """Map the platform's course to a group, made at first sight, and put the user in it.

    Returns the group and whether the user's membership changed. This is the launch's own
    membership only. Members who never launch, and members the platform removed, are the roster
    sync's work (#261, `app.lti_roster`).
    """
    context_id = _context_id(context)
    if context_id is None:
        return None, False
    lock_context(conn, registration, context_id)
    group_id = conn.execute(
        select(lti_contexts.c.group_id).where(
            lti_contexts.c.registration_id == registration.id,
            lti_contexts.c.context_id == context_id,
        )
    ).scalar_one_or_none()
    if group_id is None:
        group_id = _new_id(conn, "grp-", 6, groups.c.id)
        title = context.get("title") or context.get("label")
        label = title.strip()[:MAX_LABEL_LENGTH] if isinstance(title, str) else ""
        conn.execute(insert(groups).values(id=group_id, label=label or group_id))
        conn.execute(
            insert(lti_contexts).values(
                group_id=group_id, registration_id=registration.id, context_id=context_id
            )
        )
    member_role = (
        "instructor" if "instructor" in roles else "learner" if "learner" in roles else None
    )
    if member_role is None:  # a content owner or an administrator is no member of a course
        return group_id, False
    mine = (memberships.c.group_id == group_id) & (memberships.c.user_id == user_id)
    left = conn.execute(
        delete(memberships)
        .where(mine, memberships.c.member_role != member_role)
        .returning(memberships.c.member_role)
    ).all()
    joined = conn.execute(
        pg_insert(memberships)
        .values(group_id=group_id, user_id=user_id, member_role=member_role)
        .on_conflict_do_nothing()
        .returning(memberships.c.member_role)
    ).all()
    return group_id, bool(left or joined)


def _remember_roster(
    conn: Connection, registration: Registration, claim: Any, group_id: str, instructor: bool
) -> None:
    """Keep the roster service a launch named for its course (#261), and mark the course due
    when an instructor launched: the worker (`app.lti_worker`) syncs it at its next pass. A URL
    on a host outside the registration is refused and audited; the launch goes on."""
    url = claim.get("context_memberships_url") if isinstance(claim, dict) else None
    values: dict[str, Any] = {}
    if url is not None:
        if lti_services.is_allowed(registration, url):
            values["memberships_url"] = url
        else:
            audit.append(
                conn,
                AUDIT_ACTOR,
                "lti.service_refused",
                registration.id,
                {"service": "nrps", "code": "lti_service_host"},
            )
    if instructor:
        values["sync_requested"] = True
    if values:
        conn.execute(
            update(lti_contexts).where(lti_contexts.c.group_id == group_id).values(**values)
        )


def _assign_course(conn: Connection, target: dict[str, str], group_id: str, user_id: str) -> None:
    """Assign the course a link names, directly or through a module, to the context's group.

    Only an instructor's launch comes here. The instructor put the link into the platform's
    course, so the members of that course are its learners: this has the effect of the
    instructor naming the group on the course (`PATCH /v1/courses/{course_id}`), so only the
    course's owner assigns it (#305); another instructor's launch assigns nothing. A learner's
    launch assigns nothing.
    """
    course_id: Any = target.get("course_id")
    if "module_id" in target:
        course_id = conn.execute(
            select(learning_modules.c.course_id).where(learning_modules.c.id == target["module_id"])
        ).scalar_one_or_none()
    elif course_id is not None:
        course_id = conn.execute(
            select(learning_courses.c.id).where(learning_courses.c.id == course_id)
        ).scalar_one_or_none()
    if course_id is None:
        return
    owner_id = conn.execute(
        select(learning_courses.c.owner_id).where(learning_courses.c.id == course_id)
    ).scalar_one()
    if owner_id != user_id:
        return
    added = conn.execute(
        pg_insert(learning_course_groups)
        .values(course_id=course_id, group_id=group_id)
        .on_conflict_do_nothing()
        .returning(learning_course_groups.c.course_id)
    ).first()
    if added is not None:
        audit.append(
            conn,
            user_id,
            "course.assign_group",
            str(course_id),
            {"group_id": group_id, "via": "lti"},
        )


def accept_launch(
    conn: Connection,
    settings: Settings,
    fetcher: lti_keys.KeySetFetcher,
    *,
    id_token: str | None,
    state: str | None,
    cookies: dict[str, str],
) -> str:
    """Verify a launch and return the web app's URL with the single-use code in its fragment."""
    if not id_token or not state:
        raise Refusal(400, "lti_invalid_request")
    now = _now()
    issued = conn.execute(select(lti_states).where(lti_states.c.state_hash == _hash(state))).first()
    cookie = cookies.get(state_cookie_name(state), "")
    if issued is None or issued.expires_at <= now or not hmac.compare_digest(cookie, state):
        raise Refusal(400, "lti_state_invalid")
    registration = next(
        (r for r in settings.lti_registrations if r.id == issued.registration_id), None
    )
    if registration is None:  # the registration left the configuration after the login began
        raise Refusal(400, "lti_state_invalid")

    claims = _verified_claims(id_token, registration, fetcher)

    def refuse(status_code: int, code: str) -> Refusal:
        return Refusal(status_code, code, issuer=registration.issuer, registration=registration)

    nonce = claims.get("nonce")
    if not isinstance(nonce, str) or not hmac.compare_digest(nonce, issued.nonce):
        raise refuse(401, "lti_nonce_replayed")
    first_use = conn.execute(
        update(lti_states)
        .where(lti_states.c.state_hash == issued.state_hash, lti_states.c.used_at.is_(None))
        .values(used_at=now)
    )
    if first_use.rowcount != 1:
        raise refuse(401, "lti_nonce_replayed")

    subject = claims.get("sub")
    if not isinstance(subject, str) or not 0 < len(subject) <= MAX_ID_LENGTH:
        raise refuse(400, "lti_invalid_request")  # an anonymous launch has no user to map
    deployment = claims.get(CLAIM + "deployment_id")
    if not isinstance(deployment, str) or deployment not in registration.deployment_ids:
        raise refuse(401, "lti_deployment_unknown")
    message_type = claims.get(CLAIM + "message_type")
    if claims.get(CLAIM + "version") != LTI_VERSION or message_type not in MESSAGE_TYPES:
        raise refuse(401, "lti_message_unsupported")

    target: dict[str, str] | None = None
    deep_link_settings: dict | None = None
    if message_type == "LtiDeepLinkingRequest":
        deep_link_settings = claims.get(DEEP_LINK_SETTINGS)
        return_url = (
            deep_link_settings.get("deep_link_return_url")
            if isinstance(deep_link_settings, dict)
            else None
        )
        if not isinstance(return_url, str) or not lti_config.is_http_url(return_url):
            raise refuse(401, "lti_message_unsupported")
    else:
        try:
            target = parse_target(claims.get(CLAIM + "custom"))
        except ValueError as exc:
            raise refuse(422, "lti_target_invalid") from exc

    roles = _mapped_roles(claims, registration)
    if not roles:
        raise refuse(403, "lti_no_role")

    context_id = _context_id(claims.get(CLAIM + "context"))
    if context_id is not None:
        # The course before the user: the roster sync takes its locks in this order too (#261).
        lock_context(conn, registration, context_id)
    user_id, created = _find_or_create_user(conn, registration, subject, roles)
    group_id, joined = _join_group(
        conn, registration, claims.get(CLAIM + "context"), user_id, roles
    )
    if joined and not created:
        # The user's tokens no longer name their groups (SEC-19, #251). A user made by this
        # launch has no token yet, so a stamp would only delay their first session.
        access.stamp(conn, user_id)
    if group_id is not None:
        _remember_roster(
            conn, registration, claims.get(NRPS_CLAIM), group_id, "instructor" in roles
        )
    if target is not None and group_id is not None and "instructor" in roles:
        _assign_course(conn, target, group_id, user_id)
    if target is not None:
        link = claims.get(CLAIM + "resource_link")
        lti_grades.remember_line_item(
            conn,
            registration,
            claims.get(lti_grades.ENDPOINT_CLAIM),
            link.get("id") if isinstance(link, dict) else None,
            target,
            group_id,
        )

    deep_link = None
    if deep_link_settings is not None:
        data = deep_link_settings.get("data")
        deep_link = {
            "deep_link_id": str(uuid.uuid4()),
            "accept_multiple": deep_link_settings.get("accept_multiple") is True,
        }
        conn.execute(
            insert(lti_deep_link_requests).values(
                id=deep_link["deep_link_id"],
                user_id=user_id,
                registration_id=registration.id,
                deployment_id=deployment,
                return_url=deep_link_settings["deep_link_return_url"],
                data=data if isinstance(data, str) else None,
                accept_multiple=deep_link["accept_multiple"],
            )
        )

    code = secrets.token_urlsafe(32)
    conn.execute(
        insert(lti_launch_codes).values(
            code_hash=_hash(code),
            user_id=user_id,
            launch={
                "message_type": message_type,
                "target": target,
                "locale": _locale(claims),
                "presentation": registration.presentation,
                "group_id": group_id,
                "deep_link": deep_link,
            },
            created_at=now,
            expires_at=now + dt.timedelta(seconds=CODE_TTL_S),
        )
    )
    audit.append(
        conn,
        user_id,
        "lti.launch",
        registration.id,
        {
            "deployment": deployment,
            "message_type": message_type,
            "launch_target": target["target"] if target else None,
            "course_id": target.get("course_id") if target else None,
            "module_id": target.get("module_id") if target else None,
            "group_id": group_id,
            "roles": roles,
            "created": created,
        },
    )
    return f"{settings.lti_web_url}/lti/launched#code={code}"


# --- step 3: the session ---------------------------------------------------------------------


def open_session(conn: Connection, settings: Settings, code: str) -> dict:
    """Trade the code for a session token and the launch context. The code works once."""
    now = _now()
    launch = conn.execute(
        update(lti_launch_codes)
        .where(
            lti_launch_codes.c.code_hash == _hash(code),
            lti_launch_codes.c.used_at.is_(None),
            lti_launch_codes.c.expires_at > now,
        )
        .values(used_at=now)
        .returning(lti_launch_codes.c.user_id, lti_launch_codes.c.launch)
    ).first()
    if launch is None:
        raise Refusal(401, "lti_code_invalid")
    user = conn.execute(select(users).where(users.c.id == launch.user_id)).first()
    if user is None or not user.active:
        raise Refusal(401, "lti_code_invalid")
    # The session's token names the user's groups, the launch's own included (#251).
    return {**dev_idp.issue_token(conn, user.id, settings), "launch": launch.launch}
