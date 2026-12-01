"""Courses and modules in the database (ADR-0015, CNT-01, CNT-02, CNT-03, SEC-19, PRN-09).

Visibility, in one place: instructors, content owners, and administrators read every course;
a learner reads a published course assigned to one of their groups; anyone else reads none.
An object the caller may not see answers 404, the same as one that does not exist.
Publication is not here: a content owner approves a proposal (`proposals_service`).

Ownership (#305), also in one place: a course has one owner, an instructor. Every route that
changes a course calls `require_owner` after visibility and before the course's state, so an
instructor who does not own the course gets 403 `not_course_owner`. A content owner passes on
every course; a route may let another role pass too (administrators on final tests).
"""

import uuid
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Connection, Row, delete, func, insert, select, update

from app import audit, medical_review
from app.course_tables import (
    learning_course_groups,
    learning_courses,
    learning_module_progress,
    learning_modules,
)
from app.errors import DomainError
from app.identity import Principal
from app.knowledge_client import (
    KnowledgeCatalog,
    KnowledgeUnavailable,
    LinkedVersion,
    UnknownDocument,
)
from app.models import memberships, users
from app.question_tables import learning_final_tests

STAFF_ROLES = frozenset({"instructor", "content_owner", "admin"})


def parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


def not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="not found")


def course_published() -> DomainError:
    return DomainError(409, "course_published", "a published course cannot change this way")


# --- visibility ----------------------------------------------------------------------------


def _learner_sees(conn: Connection, user_id: str, course: Row) -> bool:
    if course.status != "published":
        return False
    shared = conn.execute(
        select(learning_course_groups.c.group_id)
        .join(memberships, memberships.c.group_id == learning_course_groups.c.group_id)
        .where(
            learning_course_groups.c.course_id == course.id,
            memberships.c.user_id == user_id,
            memberships.c.member_role == "learner",
        )
        .limit(1)
    ).first()
    return shared is not None


def visible_course(conn: Connection, principal: Principal, course_id: str) -> Row | None:
    """The course, or None when it does not exist or the caller may not see it."""
    uid = parse_uuid(course_id)
    if uid is None:
        return None
    course = conn.execute(select(learning_courses).where(learning_courses.c.id == uid)).first()
    if course is None:
        return None
    if principal.roles & STAFF_ROLES:
        return course
    if "learner" in principal.roles and _learner_sees(conn, principal.sub, course):
        return course
    return None


def require_course(conn: Connection, principal: Principal, course_id: str) -> Row:
    course = visible_course(conn, principal, course_id)
    if course is None:
        raise not_found()
    return course


def require_module(conn: Connection, principal: Principal, module_id: str) -> tuple[Row, Row]:
    """The module and its course, under the course's visibility."""
    uid = parse_uuid(module_id)
    module = (
        None
        if uid is None
        else conn.execute(select(learning_modules).where(learning_modules.c.id == uid)).first()
    )
    if module is None:
        raise not_found()
    return module, require_course(conn, principal, str(module.course_id))


# --- ownership -----------------------------------------------------------------------------


def require_owner(principal: Principal, course: Row, also: frozenset[str] = frozenset()) -> None:
    """Pass the course's owner, a content owner, and any role in `also`; 403 for anyone else."""
    if principal.roles & ({"content_owner"} | also) or course.owner_id == principal.sub:
        return
    raise DomainError(
        403, "not_course_owner", "only the course's owner or a content owner changes it"
    )


def require_owner_of(
    conn: Connection, principal: Principal, course_id: UUID, also: frozenset[str] = frozenset()
) -> None:
    """`require_owner` for a course known by its ID, as a module, question, or test names it."""
    course = conn.execute(
        select(learning_courses.c.owner_id).where(learning_courses.c.id == course_id)
    ).one()
    require_owner(principal, course, also)


def transfer(conn: Connection, principal: Principal, course: Row, owner_id: str) -> Row:
    """Make an active instructor the course's owner; the caller passed `require_owner`."""
    new_owner = conn.execute(
        select(users.c.roles).where(users.c.id == owner_id, users.c.active.is_(True))
    ).first()
    if new_owner is None or "instructor" not in new_owner.roles:
        raise HTTPException(status_code=422, detail="the new owner must be an active instructor")
    previous = conn.execute(
        select(learning_courses.c.owner_id)
        .where(learning_courses.c.id == course.id)
        .with_for_update()
    ).scalar_one()
    if previous != owner_id:
        conn.execute(
            update(learning_courses)
            .where(learning_courses.c.id == course.id)
            .values(owner_id=owner_id)
        )
        audit.append(
            conn,
            principal.sub,
            "course.owner_change",
            f"course/{course.id}",
            {"previous_owner": previous, "owner": owner_id},
        )
    return conn.execute(select(learning_courses).where(learning_courses.c.id == course.id)).one()


# --- shapes --------------------------------------------------------------------------------


def group_ids_of(conn: Connection, course_id: UUID) -> list[str]:
    rows = conn.execute(
        select(learning_course_groups.c.group_id)
        .where(learning_course_groups.c.course_id == course_id)
        .order_by(learning_course_groups.c.group_id)
    )
    return [row.group_id for row in rows]


def module_json(module: Row) -> dict[str, Any]:
    return {
        "id": str(module.id),
        "course_id": str(module.course_id),
        "position": module.position,
        "title": module.title,
        "outcomes": module.outcomes,
        "document_id": str(module.document_id),
        "version_id": str(module.version_id),
        "page_count": module.page_count,
        "first_page": module.first_page,
        "last_page": module.last_page,
        "test_id": str(module.test_id),
    }


def module_pages(module: Row) -> tuple[int, int] | None:
    """The pages the module covers (#241, ADR-0015): its range, else the whole linked version,
    else None when the page count is unknown."""
    if module.first_page is not None:
        return module.first_page, module.last_page
    if module.page_count is not None:
        return 1, module.page_count
    return None


def module_slide_count(module: Row) -> int | None:
    """The number of slides the module shows and counts: its pages, not the document's."""
    pages = module_pages(module)
    return None if pages is None else pages[1] - pages[0] + 1


def page_in_module(module: Row, page: int) -> bool:
    """False for a page outside the module's pages; true when the module's pages are unknown."""
    pages = module_pages(module)
    return pages is None or pages[0] <= page <= pages[1]


def check_range(first: int | None, last: int | None, page_count: int | None) -> None:
    """A range lies inside the linked version (422 otherwise)."""
    if last is not None and page_count is not None and last > page_count:
        raise HTTPException(status_code=422, detail="last_page is after the document's last page")


def module_pass_mark(module: Row, default_percent: int) -> int:
    """The module test's own pass mark, or the setting's default when none is stored (#109)."""
    stored = module.test_pass_mark_percent
    return default_percent if stored is None else stored


def final_test_of(conn: Connection, course_id: UUID) -> Row | None:
    """The course's final test, if it has one."""
    return conn.execute(
        select(learning_final_tests).where(learning_final_tests.c.course_id == course_id)
    ).first()


def modules_of(conn: Connection, course_id: UUID) -> list[Row]:
    return list(
        conn.execute(
            select(learning_modules)
            .where(learning_modules.c.course_id == course_id)
            .order_by(learning_modules.c.position)
        )
    )


def course_json(conn: Connection, course: Row) -> dict[str, Any]:
    final = final_test_of(conn, course.id)
    return {
        "id": str(course.id),
        "title": course.title,
        "description": course.description,
        "safety_critical": course.safety_critical,
        "medical_review": medical_review.course_state(conn, course),
        "status": course.status,
        "group_ids": group_ids_of(conn, course.id),
        "modules": [module_json(m) for m in modules_of(conn, course.id)],
        "final_test_id": str(final.id) if final else None,
        "created_by": course.created_by,
        "owner_id": course.owner_id,
        "created_at": course.created_at.isoformat(),
        "updated_at": course.updated_at.isoformat(),
        "published_at": course.published_at.isoformat() if course.published_at else None,
        "published_by": course.published_by,
    }


def list_catalog(conn: Connection, principal: Principal) -> list[dict[str, Any]]:
    query = select(learning_courses).order_by(
        learning_courses.c.title["lv"].astext, learning_courses.c.id
    )
    if not principal.roles & STAFF_ROLES:
        if "learner" not in principal.roles:
            return []
        mine = (
            select(learning_course_groups.c.course_id)
            .join(memberships, memberships.c.group_id == learning_course_groups.c.group_id)
            .where(memberships.c.user_id == principal.sub, memberships.c.member_role == "learner")
        )
        query = query.where(
            learning_courses.c.status == "published", learning_courses.c.id.in_(mine)
        )
    courses = list(conn.execute(query))
    counts = {
        row.course_id: row.n
        for row in conn.execute(
            select(learning_modules.c.course_id, func.count().label("n")).group_by(
                learning_modules.c.course_id
            )
        )
    }
    return [
        {
            "id": str(c.id),
            "title": c.title,
            "safety_critical": c.safety_critical,
            "status": c.status,
            "module_count": counts.get(c.id, 0),
            "group_ids": group_ids_of(conn, c.id),
            "owner_id": c.owner_id,
            "updated_at": c.updated_at.isoformat(),
        }
        for c in courses
    ]


# --- courses -------------------------------------------------------------------------------


def check_groups(conn: Connection, principal: Principal, group_ids: list[str]) -> list[str]:
    """Every group must be one the caller instructs. Unknown and foreign groups look alike."""
    wanted = sorted(set(group_ids))
    instructed = {
        row.group_id
        for row in conn.execute(
            select(memberships.c.group_id).where(
                memberships.c.user_id == principal.sub,
                memberships.c.member_role == "instructor",
                memberships.c.group_id.in_(wanted),
            )
        )
    }
    if set(wanted) - instructed:
        raise HTTPException(status_code=422, detail="unknown group, or one you do not instruct")
    return wanted


def _set_groups(conn: Connection, course_id: UUID, group_ids: list[str]) -> None:
    conn.execute(
        delete(learning_course_groups).where(learning_course_groups.c.course_id == course_id)
    )
    if group_ids:
        conn.execute(
            insert(learning_course_groups),
            [{"course_id": course_id, "group_id": g} for g in group_ids],
        )


def create_course(conn: Connection, principal: Principal, fields: dict[str, Any]) -> Row:
    groups = check_groups(conn, principal, fields["group_ids"])
    course_id = uuid.uuid4()
    conn.execute(
        insert(learning_courses).values(
            id=course_id,
            title=fields["title"],
            description=fields.get("description"),
            safety_critical=fields["safety_critical"],
            created_by=principal.sub,
            owner_id=principal.sub,
        )
    )
    _set_groups(conn, course_id, groups)
    return conn.execute(select(learning_courses).where(learning_courses.c.id == course_id)).one()


def edit_course(conn: Connection, principal: Principal, course: Row, fields: dict[str, Any]) -> Row:
    """Apply the fields a PATCH set. A published course takes title, description, and groups."""
    if course.status == "published" and fields.get("safety_critical", course.safety_critical) != (
        course.safety_critical
    ):
        raise course_published()
    values = {k: v for k, v in fields.items() if k in ("title", "description", "safety_critical")}
    if "group_ids" in fields:
        _set_groups(conn, course.id, check_groups(conn, principal, fields["group_ids"]))
    conn.execute(
        update(learning_courses)
        .where(learning_courses.c.id == course.id)
        .values(**values, updated_at=func.now())
    )
    return conn.execute(select(learning_courses).where(learning_courses.c.id == course.id)).one()


def has_attempts(conn: Connection, module_ids: list[UUID]) -> bool:
    return (
        conn.execute(
            select(learning_module_progress.c.module_id)
            .where(
                learning_module_progress.c.module_id.in_(module_ids),
                learning_module_progress.c.attempts > 0,
            )
            .limit(1)
        ).first()
        is not None
    )


def delete_course(conn: Connection, course: Row) -> None:
    if course.status == "published":
        raise course_published()
    if has_attempts(conn, [m.id for m in modules_of(conn, course.id)]):
        raise DomainError(409, "has_attempts", "a learner has attempted this course")
    conn.execute(delete(learning_courses).where(learning_courses.c.id == course.id))


def touch(conn: Connection, course_id: UUID) -> None:
    conn.execute(
        update(learning_courses)
        .where(learning_courses.c.id == course_id)
        .values(updated_at=func.now())
    )


# --- modules -------------------------------------------------------------------------------


def resolve_document(
    catalog: KnowledgeCatalog, token: str, document_id: UUID, version_id: UUID | None
) -> LinkedVersion:
    try:
        return catalog.resolve(token, document_id, version_id)
    except UnknownDocument as exc:
        raise DomainError(
            422, "unknown_document", "no such document, or no current approved version of it"
        ) from exc
    except KnowledgeUnavailable as exc:
        raise DomainError(
            409, "knowledge_unavailable", "the document service did not answer"
        ) from exc


def _renumber(conn: Connection, course_id: UUID, ordered_ids: list[UUID]) -> None:
    for position, module_id in enumerate(ordered_ids, start=1):
        conn.execute(
            update(learning_modules)
            .where(learning_modules.c.id == module_id)
            .values(position=position)
        )
    touch(conn, course_id)


def _outcomes(value: str | None) -> str | None:
    """The outcomes as stored: trimmed, and null when nothing is left."""
    return (value or "").strip() or None


def add_module(conn: Connection, course: Row, fields: dict[str, Any], linked: LinkedVersion) -> Row:
    if course.status == "published":
        raise course_published()
    check_range(fields.get("first_page"), fields.get("last_page"), linked.page_count)
    existing = [m.id for m in modules_of(conn, course.id)]
    module_id = uuid.uuid4()
    conn.execute(
        insert(learning_modules).values(
            id=module_id,
            course_id=course.id,
            position=len(existing) + 1,
            title=fields["title"],
            outcomes=_outcomes(fields.get("outcomes")),
            document_id=linked.document_id,
            version_id=linked.version_id,
            page_count=linked.page_count,
            first_page=fields.get("first_page"),
            last_page=fields.get("last_page"),
            test_id=uuid.uuid4(),
        )
    )
    wanted = fields.get("position")
    if wanted is not None:
        existing.insert(min(wanted, len(existing) + 1) - 1, module_id)
        _renumber(conn, course.id, existing)
    else:
        touch(conn, course.id)
    return conn.execute(select(learning_modules).where(learning_modules.c.id == module_id)).one()


def edit_module(
    conn: Connection, course: Row, module: Row, fields: dict[str, Any], linked: LinkedVersion | None
) -> Row:
    if course.status == "published":
        raise course_published()
    values: dict[str, Any] = {}
    if "title" in fields:
        values["title"] = fields["title"]
    if "outcomes" in fields:
        values["outcomes"] = _outcomes(fields["outcomes"])  # null or blank clears them
    if linked is not None:
        values.update(
            document_id=linked.document_id,
            version_id=linked.version_id,
            page_count=linked.page_count,
        )
    if "first_page" in fields:  # both, or neither: the schema checks
        values.update(first_page=fields["first_page"], last_page=fields["last_page"])
    if "first_page" in values or linked is not None:
        # The range that will stand must lie inside the version that will stand.
        count = linked.page_count if linked is not None else module.page_count
        check_range(
            values.get("first_page", module.first_page),
            values.get("last_page", module.last_page),
            count,
        )
    if values:
        conn.execute(
            update(learning_modules).where(learning_modules.c.id == module.id).values(**values)
        )
    if fields.get("position") is not None:
        others = [m.id for m in modules_of(conn, course.id) if m.id != module.id]
        others.insert(min(fields["position"], len(others) + 1) - 1, module.id)
        _renumber(conn, course.id, others)
    else:
        touch(conn, course.id)
    return conn.execute(select(learning_modules).where(learning_modules.c.id == module.id)).one()


def remove_module(conn: Connection, course: Row, module: Row) -> None:
    if course.status == "published":
        raise course_published()
    if has_attempts(conn, [module.id]):
        raise DomainError(409, "has_attempts", "a learner has attempted this module")
    conn.execute(delete(learning_modules).where(learning_modules.c.id == module.id))
    _renumber(conn, course.id, [m.id for m in modules_of(conn, course.id)])


def set_order(conn: Connection, course: Row, module_ids: list[UUID]) -> list[Row]:
    if course.status == "published":
        raise course_published()
    current = [m.id for m in modules_of(conn, course.id)]
    if sorted(module_ids) != sorted(current):
        raise HTTPException(status_code=422, detail="list every module of the course exactly once")
    _renumber(conn, course.id, module_ids)
    return modules_of(conn, course.id)
