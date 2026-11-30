"""Server-side visibility rules (SEC-03, SEC-19, ADR-0012). Every request passes through here.

Rules:
- A learner sees only their own data.
- An instructor sees only learners in the groups they are assigned to.
- An administrator holds access management only and gets 403 on learner records, answers,
  results, the group dashboard, and recommendations (PRN-09, SEC-19). The owner decided this on
  2026-10-28. An administrator still lists group labels and IDs, never a group's learners.
- Anyone else gets 403 on learner data.

Role failures answer 403. Object failures answer 404 with the same body whether the object does
not exist or the caller may not see it, so a guessed ID reveals nothing.

Routes depend on `visible_learner` and `instructed_group` and never take a bare ID from the URL.
Later tickets (progress, recommendations) reuse `LearnerScope.group_ids` to filter their data.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import Connection, and_, select

from app.deps import get_conn
from app.identity import Principal, get_principal
from app.models import groups, memberships, users

LEARNER_DATA_ROLES = ("learner", "instructor")
GROUP_ROSTER_ROLES = ("instructor",)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="not found")


def _forbidden() -> HTTPException:
    return HTTPException(status_code=403, detail="role not permitted")


def is_admin(principal: Principal) -> bool:
    return "admin" in principal.roles


@dataclass(frozen=True)
class LearnerScope:
    """What the caller may see of one learner. `group_ids` None means every group."""

    learner_id: str
    group_ids: frozenset[str] | None


def shared_group_ids(conn: Connection, instructor_id: str, learner_id: str) -> frozenset[str]:
    inst = memberships.alias("inst")
    lrn = memberships.alias("lrn")
    rows = conn.execute(
        select(inst.c.group_id)
        .join(lrn, lrn.c.group_id == inst.c.group_id)
        .where(
            inst.c.user_id == instructor_id,
            inst.c.member_role == "instructor",
            lrn.c.user_id == learner_id,
            lrn.c.member_role == "learner",
        )
    )
    return frozenset(row.group_id for row in rows)


def resolve_learner_scope(
    conn: Connection, principal: Principal, learner_id: str
) -> LearnerScope | None:
    """The caller's view of `learner_id`, or None when the learner is absent or off limits."""
    is_learner = conn.execute(
        select(users.c.id).where(
            users.c.id == learner_id, users.c.roles.contains(["learner"]), users.c.active
        )
    ).first()
    if is_learner is None:
        return None
    if principal.sub == learner_id:
        return LearnerScope(learner_id, None)
    if "instructor" in principal.roles:
        shared = shared_group_ids(conn, principal.sub, learner_id)
        if shared:
            return LearnerScope(learner_id, shared)
    return None


def visible_learner(
    learner_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> LearnerScope:
    """Dependency for routes with a `{learner_id}` path parameter."""
    if not principal.roles.intersection(LEARNER_DATA_ROLES):
        raise _forbidden()
    scope = resolve_learner_scope(conn, principal, learner_id)
    if scope is None:
        raise _not_found()
    return scope


def acting_scope(conn: Connection, principal: Principal) -> LearnerScope:
    """The caller as a learner acting on their own data, or 403.

    The learner is always the token's subject; no ID comes from the URL, so none can be
    tampered with. The token must carry the learner role and the user table must agree, so
    instructors, administrators, content owners, and the AI service never act as a learner
    (PRN-07). Reading another learner's data stays with `visible_learner`.
    """
    if "learner" not in principal.roles:
        raise _forbidden()
    scope = resolve_learner_scope(conn, principal, principal.sub)
    if scope is None:
        raise _forbidden()
    return scope


def acting_learner(
    principal: Annotated[Principal, Depends(get_principal)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> LearnerScope:
    """Dependency for routes where a learner acts on their own data, such as taking a test."""
    return acting_scope(conn, principal)


def instructed_group(
    group_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> str:
    """Dependency for routes with a `{group_id}` path parameter: the caller instructs it."""
    if not principal.roles.intersection(GROUP_ROSTER_ROLES):
        raise _forbidden()
    group = conn.execute(select(groups.c.id).where(groups.c.id == group_id)).first()
    if group is None:
        raise _not_found()
    assigned = conn.execute(
        select(memberships.c.group_id).where(
            and_(
                memberships.c.group_id == group_id,
                memberships.c.user_id == principal.sub,
                memberships.c.member_role == "instructor",
            )
        )
    ).first()
    if assigned is None:
        raise _not_found()
    return group_id
