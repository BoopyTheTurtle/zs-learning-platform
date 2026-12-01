"""Problem reports on a question or a slide (LRN-15, SEC-19, PRN-04).

Learners and instructors file; content owners read the queue and close. A report is a note
for a human. Nothing here publishes, unpublishes, or edits content, and no AI role reaches it:
the routes admit learners and instructors to file and content owners to read and close.
The audit entry carries the target and the reporter's role, never the note.
"""

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Connection, Row, insert, select, update
from sqlalchemy.sql import func

from app import audit, courses_service
from app.course_tables import learning_courses
from app.errors import DomainError
from app.identity import Principal
from app.question_tables import learning_questions
from app.report_tables import problem_reports

QuestionLocator = Callable[[Connection, UUID], tuple[UUID, int | None] | None]


def locate_question(conn: Connection, question_id: UUID) -> tuple[UUID, int | None] | None:
    """The module and version of an approved question, or None when there is none to report."""
    row = conn.execute(
        select(learning_questions.c.module_id, learning_questions.c.version).where(
            learning_questions.c.id == question_id, learning_questions.c.status == "approved"
        )
    ).first()
    return None if row is None else (row.module_id, row.version)


def reporter_role(principal: Principal) -> str:
    return "instructor" if "instructor" in principal.roles else "learner"


def report_json(row: Row) -> dict[str, Any]:
    target: dict[str, Any] = {"type": row.target_type}
    if row.target_type == "question":
        target["question_id"] = str(row.question_id)
    else:
        target["module_id"] = str(row.module_id)
        target["page"] = row.page
    return {
        "id": str(row.id),
        "target": target,
        "course_id": str(row.course_id),
        "module_id": str(row.module_id),
        "question_version": row.question_version,
        "status": row.status,
        "reporter_role": row.reporter_role,
        "note": row.note,
        "created_at": row.created_at.isoformat(),
        "closed_by": row.closed_by,
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
        "owner_note": row.owner_note,
    }


def _row(conn: Connection, report_id: UUID) -> Row:
    return conn.execute(select(problem_reports).where(problem_reports.c.id == report_id)).one()


def file_report(
    conn: Connection,
    principal: Principal,
    target: dict[str, Any],
    note: str,
    locator: QuestionLocator = locate_question,
) -> dict[str, Any]:
    """Store the report if the reporter can see the item. The item stays live."""
    version: int | None = None
    page: int | None = None
    question_id: UUID | None = None
    if target["type"] == "question":
        question_id = UUID(target["question_id"])
        found = locator(conn, question_id)
        if found is None:
            raise courses_service.not_found()
        module_id, version = found
        module, course = courses_service.require_module(conn, principal, str(module_id))
    else:
        module, course = courses_service.require_module(conn, principal, target["module_id"])
        page = target["page"]
        if module.page_count is not None and page > module.page_count:
            raise HTTPException(status_code=422, detail="page is outside the module")
    role = reporter_role(principal)
    report_id = uuid4()
    conn.execute(
        insert(problem_reports).values(
            id=report_id,
            target_type=target["type"],
            question_id=question_id,
            question_version=version,
            course_id=course.id,
            module_id=module.id,
            page=page,
            reporter_role=role,
            note=note,
        )
    )
    detail: dict[str, Any] = {
        "course": str(course.id),
        "module": str(module.id),
        "role": role,
        "target_type": target["type"],
    }
    if question_id is not None:
        detail["question_id"] = str(question_id)
    else:
        detail["page"] = page
    audit.append(conn, principal.sub, "report.file", f"problem_report/{report_id}", detail)
    return report_json(_row(conn, report_id))


def queue(
    conn: Connection,
    status: str,
    course_id: UUID | None,
    module_id: UUID | None,
    only_created_by: str | None = None,
) -> list[dict[str, Any]]:
    """Reports of one status, oldest first. `only_created_by` keeps the reports of the courses
    that user created, for an instructor."""
    query = select(problem_reports).where(problem_reports.c.status == status)
    if only_created_by is not None:
        query = query.where(
            problem_reports.c.course_id.in_(
                select(learning_courses.c.id).where(
                    learning_courses.c.created_by == only_created_by
                )
            )
        )
    if course_id is not None:
        query = query.where(problem_reports.c.course_id == course_id)
    if module_id is not None:
        query = query.where(problem_reports.c.module_id == module_id)
    rows = conn.execute(query.order_by(problem_reports.c.created_at, problem_reports.c.id))
    return [report_json(row) for row in rows]


def close_report(
    conn: Connection, principal: Principal, report_id: UUID, owner_note: str
) -> dict[str, Any]:
    row = conn.execute(
        select(problem_reports).where(problem_reports.c.id == report_id).with_for_update()
    ).first()
    if row is None:
        raise courses_service.not_found()
    if row.status == "closed":
        raise DomainError(409, "already_closed", "this report is already closed")
    conn.execute(
        update(problem_reports)
        .where(problem_reports.c.id == row.id)
        .values(
            status="closed", closed_by=principal.sub, closed_at=func.now(), owner_note=owner_note
        )
    )
    audit.append(
        conn,
        principal.sub,
        "report.close",
        f"problem_report/{row.id}",
        {"course": str(row.course_id), "module": str(row.module_id)},
    )
    return report_json(_row(conn, row.id))
