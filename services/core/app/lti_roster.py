"""Roster sync with an LTI platform (#261, spec #216; Names and Role Provisioning Services 2.0).

The platform's course is one of our groups (`lti_contexts`), and the platform owns who is in
it. A sync reads the course's members from the platform's roster service and makes the group
match:

- A member who never launched gets a pseudonymous user, so an instructor sees the whole roster
  before everyone has opened a link.
- A member the platform no longer lists leaves the group. Instructor scope and learner
  visibility read the group's memberships on every request (SEC-19), so both end at once.
- A member whose course role changed gets the new role in the group.

Every user whose membership changed is stamped (`access.stamp`, #251): a token that still names
the old groups is refused, and the web app fetches a fresh one.

Core reads three fields of a member: the platform's `user_id` (our subject), `roles`, and
`status`. The platform also sends names, e-mail addresses, and pictures; they are never read, so
they reach no table, log, or audit entry (ADR-0012). A sync never sets a clearance, never
changes a known user's roles, and grants the two course roles only: `learner` and `instructor`.
No roster makes an administrator, a content owner, or a medical reviewer.

A launch keeps the roster service its claim names, and an instructor's launch marks the course
due (`app.lti._remember_roster`). The worker (`app.lti_worker`) runs `sync_due` outside any
request: the courses marked due, and every course whose last try is
`CORE_LTI_ROSTER_INTERVAL_S` old. No transaction is open while the platform is called. A
roster that cannot be read whole changes nothing.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, Engine, Row, delete, insert, or_, select, update

from app import access, audit, lti, lti_services
from app.config import Settings
from app.lti_config import LIS_MEMBERSHIP, Registration
from app.lti_services import HostNotAllowed, PlatformHttp, PlatformUnreachable, TokenRefused
from app.lti_tables import lti_contexts, lti_identities
from app.models import memberships, users

log = logging.getLogger(__name__)

SCOPE = "https://purl.imsglobal.org/spec/lti-nrps/scope/contextmembership.readonly"
MEMBERS_TYPE = "application/vnd.ims.lti-nrps.v2.membershipcontainer+json"
COURSE_ROLES = ("instructor", "learner")  # a member with both is an instructor, as at a launch
MAX_PAGES = 50
MAX_MEMBERS = 5000
CREATE_BATCH = 100
AUDIT_ACTOR = "service:core"
NEXT_LINK = re.compile(r'<([^>]+)>\s*;[^,]*\brel\s*=\s*"?next"?', re.IGNORECASE)


class SyncFailed(Exception):
    """The roster could not be read whole; nothing changed. `code` says why, for the log."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# --- reading the platform's roster -----------------------------------------------------------


@dataclass(frozen=True)
class Member:
    subject: str
    member_role: str  # 'instructor' or 'learner'


def _course_role(roles: list, registration: Registration) -> str | None:
    """The course role the registration's role table gives a member. A short context role
    (`Learner`), which LTI still allows, reads as its full URI."""
    mapped = set()
    for role in roles:
        if not isinstance(role, str):
            continue
        if ":" not in role:
            role = LIS_MEMBERSHIP + role
        mapped.add(registration.roles.get(role))
    return next((role for role in COURSE_ROLES if role in mapped), None)


def _member(raw: Any, registration: Registration) -> Member | None:
    """One member as core keeps it, or None for one that is no active course member of ours.
    Only `user_id`, `roles`, and `status` are read."""
    if not isinstance(raw, dict):
        return None
    subject, roles = raw.get("user_id"), raw.get("roles")
    if not isinstance(subject, str) or not 0 < len(subject) <= lti.MAX_ID_LENGTH:
        return None
    if raw.get("status", "Active") != "Active" or not isinstance(roles, list):
        return None
    role = _course_role(roles, registration)
    return Member(subject, role) if role else None


def _next_page(headers: dict[str, str] | None) -> str | None:
    link = ", ".join(v for k, v in (headers or {}).items() if k.lower() == "link")
    found = NEXT_LINK.search(link)
    return found.group(1) if found else None


def read_members(
    settings: Settings, registration: Registration, http: PlatformHttp, url: str
) -> dict[str, Member]:
    """Every active course member of the roster, by subject. Follows the platform's `next`
    links, each checked against the registration's hosts. Raises `SyncFailed` unless every page
    arrived."""
    members: dict[str, Member] = {}
    seen: set[str] = set()
    listed = 0
    try:
        for _ in range(MAX_PAGES):
            seen.add(url)
            reply = lti_services.call(
                settings, registration, http, "GET", url, [SCOPE], headers={"Accept": MEMBERS_TYPE}
            )
            if reply.status in (401, 403):
                raise SyncFailed("token_refused")
            if reply.status >= 500:
                raise SyncFailed("platform_unreachable")
            page = reply.body.get("members") if isinstance(reply.body, dict) else None
            if reply.status != 200 or not isinstance(page, list):
                raise SyncFailed("roster_refused")
            listed += len(page)
            if listed > MAX_MEMBERS:
                raise SyncFailed("roster_too_large")
            for raw in page:
                member = _member(raw, registration)
                if member is not None:
                    members[member.subject] = member
            following = _next_page(reply.headers)
            if following is None:
                return members
            if following in seen:
                raise SyncFailed("roster_refused")
            url = following
        raise SyncFailed("roster_too_large")
    except HostNotAllowed as exc:
        raise SyncFailed("host_not_allowed") from exc
    except TokenRefused as exc:
        raise SyncFailed("token_refused") from exc
    except PlatformUnreachable as exc:
        raise SyncFailed("platform_unreachable") from exc


# --- making the group match ------------------------------------------------------------------


def _users_of(conn: Connection, registration: Registration, subjects: list[str]) -> dict[str, Row]:
    """The known users among these subjects of the registration's issuer, by subject."""
    if not subjects:
        return {}
    rows = conn.execute(
        select(lti_identities.c.subject, users.c.id, users.c.active)
        .join(users, users.c.id == lti_identities.c.user_id)
        .where(
            lti_identities.c.issuer == registration.issuer,
            lti_identities.c.subject.in_(subjects),
        )
    )
    return {row.subject: row for row in rows}


def create_missing(
    engine: Engine, registration: Registration, roster: dict[str, Member]
) -> set[str]:
    """Make a user for every member core has not seen, in short transactions of its own, and
    return their IDs. Each takes the user's lock alone, as a launch does, so a member who
    launches meanwhile stays one user. A new user has the member's course role and the clearance
    `public`; a user made here and left out by a failed sync is found by the next one."""
    with engine.connect() as conn:
        known = _users_of(conn, registration, list(roster))
    missing = sorted(subject for subject in roster if subject not in known)
    created: set[str] = set()
    for start in range(0, len(missing), CREATE_BATCH):
        with engine.begin() as conn:
            for subject in missing[start : start + CREATE_BATCH]:
                lti.lock_user(conn, registration, subject)
                if _users_of(conn, registration, [subject]):
                    continue  # a launch made the user since the lookup above
                role = roster[subject].member_role
                created.add(lti.create_user(conn, registration, subject, [role]))
    return created


def apply_roster(
    conn: Connection,
    registration: Registration,
    context: Row,
    roster: dict[str, Member],
    created: set[str],
) -> dict[str, Any]:
    """Make the group's memberships equal the roster, in the caller's transaction, and stamp
    every user whose membership changed. Returns the detail of the `group.sync` audit entry."""
    lti.lock_context(conn, registration, context.context_id)
    known = _users_of(conn, registration, list(roster))
    wanted: dict[str, str] = {}  # user ID -> role in the group
    for subject, member in roster.items():
        user = known.get(subject)
        if user is not None and user.active:  # our administrator's deactivation stands
            wanted[user.id] = member.member_role
    current: dict[str, set[str]] = {}
    for row in conn.execute(
        select(memberships.c.user_id, memberships.c.member_role).where(
            memberships.c.group_id == context.group_id
        )
    ):
        current.setdefault(row.user_id, set()).add(row.member_role)

    left = sorted(user_id for user_id in current if user_id not in wanted)
    joined = sorted(user_id for user_id in wanted if user_id not in current)
    changed = sorted(
        user_id
        for user_id, role in wanted.items()
        if user_id in current and current[user_id] != {role}
    )
    mine = memberships.c.group_id == context.group_id
    if left or changed:
        conn.execute(delete(memberships).where(mine, memberships.c.user_id.in_(left + changed)))
    if joined or changed:
        conn.execute(
            insert(memberships),
            [
                {"group_id": context.group_id, "user_id": user_id, "member_role": wanted[user_id]}
                for user_id in sorted(joined + changed)
            ],
        )
    # A user made by this sync has no token yet, so a stamp would only delay their first session.
    for user_id in sorted(set(left + joined + changed) - created):
        access.stamp(conn, user_id)
    return {
        "registration": registration.id,
        "members": len(wanted),
        "created": len(created),
        "added": len(joined),
        "removed": len(left),
        "changed": len(changed),
        "added_ids": joined,
        "removed_ids": left,
        "changed_ids": changed,
    }


def sync_context(
    engine: Engine, settings: Settings, http: PlatformHttp, context: Row, now: dt.datetime
) -> dict[str, Any] | None:
    """Sync one course. Returns the audit detail, or None when the roster could not be read;
    the group then stays as it was."""
    registration = next(
        (r for r in settings.lti_registrations if r.id == context.registration_id), None
    )
    try:
        if registration is None or not context.memberships_url:
            raise SyncFailed("not_configured")
        roster = read_members(settings, registration, http, context.memberships_url)
    except SyncFailed as failure:
        log.warning("LTI roster sync of %s failed: %s", context.group_id, failure.code)
        return None
    created = create_missing(engine, registration, roster)
    with engine.begin() as conn:
        detail = apply_roster(conn, registration, context, roster, created)
        conn.execute(
            update(lti_contexts)
            .where(lti_contexts.c.group_id == context.group_id)
            .values(synced_at=now)
        )
        audit.append(conn, AUDIT_ACTOR, "group.sync", context.group_id, detail)
    return detail


def sync_due(
    engine: Engine,
    settings: Settings,
    http: PlatformHttp,
    now: dt.datetime | None = None,
    every: bool = False,
) -> dict[str, int]:
    """Sync the courses that are due and return the counts of the pass. Due: a course an
    instructor's launch marked, and one whose last try is `CORE_LTI_ROSTER_INTERVAL_S` old.
    `every` syncs each course that names a roster service.

    One transaction claims the courses: it takes the marks and sets the time of the try, so a
    second worker skips them, a launch during the sync marks the course again, and a failed
    course waits for its interval."""
    now = now or dt.datetime.now(dt.UTC)
    contexts = lti_contexts
    due = select(contexts.c.group_id).where(contexts.c.memberships_url.is_not(None))
    if not every:
        reasons = [contexts.c.sync_requested]
        if settings.lti_roster_interval_s > 0:
            before = now - dt.timedelta(seconds=settings.lti_roster_interval_s)
            reasons += [contexts.c.sync_tried_at.is_(None), contexts.c.sync_tried_at <= before]
        due = due.where(or_(*reasons))
    with engine.begin() as conn:
        claimed = conn.execute(
            update(contexts)
            .where(contexts.c.group_id.in_(due.with_for_update(skip_locked=True)))
            .values(sync_requested=False, sync_tried_at=now)
            .returning(contexts)
        ).all()
    done = {"synced": 0, "failed": 0, "added": 0, "removed": 0, "changed": 0}
    for context in sorted(claimed, key=lambda row: row.group_id):
        detail = sync_context(engine, settings, http, context, now)
        if detail is None:
            done["failed"] += 1
            continue
        done["synced"] += 1
        for key in ("added", "removed", "changed"):
            done[key] += detail[key]
    return done
