"""Instructor dashboard and recommendations (ANA-07, NFR-12, LRN-03, LRN-04, SEC-19).

Read-only. Visibility comes from `app.visibility`: the group from `instructed_group`, the learner
from `visible_learner` or `acting_learner`. No route takes a bare ID it has not checked.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import Connection

from app import dashboard, recommendations
from app.config import Settings, get_settings
from app.deps import get_conn
from app.identity import Principal, get_principal
from app.visibility import (
    GROUP_ROSTER_ROLES,
    LearnerScope,
    acting_learner,
    instructed_group,
    visible_learner,
)

router = APIRouter(prefix="/v1", tags=["dashboard"])

Lang = Literal["lv", "en"]
Conn = Annotated[Connection, Depends(get_conn)]
Config = Annotated[Settings, Depends(get_settings)]


@router.get("/groups/{group_id}/dashboard")
def group_dashboard(
    group_id: Annotated[str, Depends(instructed_group)],
    conn: Conn,
    settings: Config,
    response: Response,
    lang: Lang = "lv",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
):
    response.headers["Cache-Control"] = "no-store"
    return dashboard.build(
        conn,
        group_id,
        lang,
        limit,
        settings.weak_topic_misses,
        settings.module_pass_mark_percent,
    )


@router.get("/me/recommendations")
def my_recommendations(
    scope: Annotated[LearnerScope, Depends(acting_learner)],
    conn: Conn,
    settings: Config,
    response: Response,
    lang: Lang = "lv",
):
    response.headers["Cache-Control"] = "no-store"
    return recommendations.for_learner(conn, scope.learner_id, settings.weak_topic_misses, lang)


def instructor_scope(
    scope: Annotated[LearnerScope, Depends(visible_learner)],
    principal: Annotated[Principal, Depends(get_principal)],
) -> LearnerScope:
    """The instructor's output is for instructors and administrators, not for the learner."""
    if not principal.roles.intersection(GROUP_ROSTER_ROLES):
        raise HTTPException(status_code=403, detail="role not permitted")
    return scope


@router.get("/learners/{learner_id}/recommendations")
def learner_recommendations(
    scope: Annotated[LearnerScope, Depends(instructor_scope)],
    conn: Conn,
    settings: Config,
    response: Response,
    lang: Lang = "lv",
):
    response.headers["Cache-Control"] = "no-store"
    return recommendations.for_instructor(conn, scope.learner_id, settings.weak_topic_misses, lang)
