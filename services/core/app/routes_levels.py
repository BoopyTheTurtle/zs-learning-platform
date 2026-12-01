"""Practice levels: the learner's own, an instructor's value, and a group's floor (#226).

The level steers practice only (LRN-01, LRN-05, PRN-07). Visibility (SEC-19): a learner reads
and sets their own level in a course they may see; an instructor reads and sets the level of a
learner in a course assigned to a group they share, as for course progress; an instructor reads
and sets the floor of a group they instruct, for a course assigned to it. Anything else is 404,
and a role that has no business here gets 403.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import Field
from sqlalchemy import Connection, Row

from app import courses_service, level_service
from app.config import Settings, get_settings
from app.course_schemas import Strict
from app.deps import get_conn
from app.identity import Principal, get_principal
from app.level_service import Runs
from app.routes_dashboard import instructor_scope
from app.visibility import LearnerScope, acting_learner, instructed_group

router = APIRouter(prefix="/v1", tags=["levels"])

Anyone = Annotated[Principal, Depends(get_principal)]
Conn = Annotated[Connection, Depends(get_conn)]
Config = Annotated[Settings, Depends(get_settings)]
Acting = Annotated[LearnerScope, Depends(acting_learner)]
Instructed = Annotated[LearnerScope, Depends(instructor_scope)]
Group = Annotated[str, Depends(instructed_group)]


class LevelWrite(Strict):
    level: int = Field(ge=1, le=3, strict=True)


def runs_of(settings: Settings) -> Runs:
    return Runs(up=settings.practice_level_up_run, down=settings.practice_level_down_run)


# --- the learner's own ---------------------------------------------------------------------


@router.get("/courses/{course_id}/level")
def get_courses_level(course_id: str, scope: Acting, principal: Anyone, conn: Conn, config: Config):
    course = courses_service.require_course(conn, principal, course_id)
    return level_service.level_json(conn, scope.learner_id, course.id, runs_of(config))


@router.put("/courses/{course_id}/level")
def put_courses_level(
    course_id: str, body: LevelWrite, scope: Acting, principal: Anyone, conn: Conn, config: Config
):
    course = courses_service.require_course(conn, principal, course_id)
    level_service.set_own(conn, scope.learner_id, course.id, body.level)
    return level_service.level_json(conn, scope.learner_id, course.id, runs_of(config))


# --- the instructor's value ----------------------------------------------------------------


def _shared_course(conn: Connection, principal: Principal, scope: LearnerScope, course_id: str):
    """The course, when it is assigned to a group the instructor shares with the learner."""
    course = courses_service.require_course(conn, principal, course_id)
    taught = set(courses_service.group_ids_of(conn, course.id))
    if scope.group_ids is not None and not taught & scope.group_ids:
        raise courses_service.not_found()
    return course


@router.get("/learners/{learner_id}/courses/{course_id}/level")
def get_learners_courses_level(
    course_id: str, scope: Instructed, principal: Anyone, conn: Conn, config: Config
):
    course = _shared_course(conn, principal, scope, course_id)
    return level_service.level_json(conn, scope.learner_id, course.id, runs_of(config))


@router.put("/learners/{learner_id}/courses/{course_id}/level")
def put_learners_courses_level(
    course_id: str,
    body: LevelWrite,
    scope: Instructed,
    principal: Anyone,
    conn: Conn,
    config: Config,
):
    course = _shared_course(conn, principal, scope, course_id)
    level_service.set_by_instructor(conn, principal.sub, scope.learner_id, course.id, body.level)
    return level_service.level_json(conn, scope.learner_id, course.id, runs_of(config))


@router.delete("/learners/{learner_id}/courses/{course_id}/level", status_code=204)
def delete_learners_courses_level(course_id: str, scope: Instructed, principal: Anyone, conn: Conn):
    course = _shared_course(conn, principal, scope, course_id)
    level_service.clear_by_instructor(conn, principal.sub, scope.learner_id, course.id)
    return Response(status_code=204)


# --- the group floor -----------------------------------------------------------------------


def _group_course(conn: Connection, principal: Principal, group_id: str, course_id: str) -> Row:
    """The course, when it is assigned to the group."""
    course = courses_service.require_course(conn, principal, course_id)
    if group_id not in courses_service.group_ids_of(conn, course.id):
        raise courses_service.not_found()
    return course


@router.get("/groups/{group_id}/courses/{course_id}/level-floor")
def get_groups_courses_level_floor(course_id: str, group_id: Group, principal: Anyone, conn: Conn):
    course = _group_course(conn, principal, group_id, course_id)
    return level_service.floor_json(conn, group_id, course.id)


@router.put("/groups/{group_id}/courses/{course_id}/level-floor")
def put_groups_courses_level_floor(
    course_id: str, body: LevelWrite, group_id: Group, principal: Anyone, conn: Conn
):
    course = _group_course(conn, principal, group_id, course_id)
    level_service.set_floor(conn, principal.sub, group_id, course.id, body.level)
    return level_service.floor_json(conn, group_id, course.id)


@router.delete("/groups/{group_id}/courses/{course_id}/level-floor", status_code=204)
def delete_groups_courses_level_floor(
    course_id: str, group_id: Group, principal: Anyone, conn: Conn
):
    course = _group_course(conn, principal, group_id, course_id)
    level_service.set_floor(conn, principal.sub, group_id, course.id, None)
    return Response(status_code=204)
