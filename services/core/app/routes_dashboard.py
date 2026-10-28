"""Instructor dashboard and recommendations (ANA-07, NFR-12, LRN-03, LRN-04, SEC-19).

Stubs that answer 501 until the implementation lands; the contract comes first.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.visibility import LearnerScope, acting_learner, instructed_group, visible_learner

router = APIRouter(prefix="/v1", tags=["dashboard"])


def not_implemented() -> HTTPException:
    return HTTPException(status_code=501, detail="not implemented yet")


@router.get("/groups/{group_id}/dashboard")
def group_dashboard(_: Annotated[str, Depends(instructed_group)]):
    raise not_implemented()


@router.get("/me/recommendations")
def my_recommendations(_: Annotated[LearnerScope, Depends(acting_learner)]):
    raise not_implemented()


@router.get("/learners/{learner_id}/recommendations")
def learner_recommendations(_: Annotated[LearnerScope, Depends(visible_learner)]):
    raise not_implemented()
