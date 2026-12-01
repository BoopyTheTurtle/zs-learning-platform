"""Question statistics (ANA-02, ANA-03, SEC-19). Logic lives in `app.question_stats`.

Content owners read any course. An instructor reads a course they created and gets 404 for any
other, as for a course that does not exist. Everyone else gets 403 (PRN-09). No response holds a
learner.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import Connection, select

from app import courses_service, question_stats
from app.course_tables import learning_courses
from app.deps import get_conn
from app.identity import Principal, require_roles

router = APIRouter(prefix="/v1", tags=["question-stats"])

Reader = Annotated[Principal, Depends(require_roles("content_owner", "instructor"))]
Conn = Annotated[Connection, Depends(get_conn)]


def _may_read(principal: Principal, created_by: str) -> bool:
    return "content_owner" in principal.roles or created_by == principal.sub


@router.get("/courses/{course_id}/question-stats")
def course_question_stats(
    course_id: UUID,
    principal: Reader,
    conn: Conn,
    response: Response,
    module_id: UUID | None = None,
    sort: Literal["miss_rate", "answers", "open_reports", "override_rate"] = "miss_rate",
    min_answers: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
):
    response.headers["Cache-Control"] = "no-store"
    course = conn.execute(
        select(learning_courses.c.created_by).where(learning_courses.c.id == course_id)
    ).first()
    if course is None or not _may_read(principal, course.created_by):
        raise courses_service.not_found()
    return question_stats.course_stats(conn, course_id, module_id, sort, min_answers, limit)


@router.get("/questions/{question_id}/stats")
def one_question_stats(question_id: UUID, principal: Reader, conn: Conn, response: Response):
    response.headers["Cache-Control"] = "no-store"
    row = question_stats.question_row(conn, question_id)
    if row is None:
        raise courses_service.not_found()
    created_by = conn.execute(
        select(learning_courses.c.created_by).where(learning_courses.c.id == row.course_id)
    ).scalar_one()
    if not _may_read(principal, created_by):
        raise courses_service.not_found()
    return question_stats.stats_for(conn, [row])[row.id]
