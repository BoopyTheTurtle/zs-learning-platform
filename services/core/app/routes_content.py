"""Course and lesson routes. Any authenticated principal may read approved content."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Connection

from app import content_repo
from app.deps import get_conn
from app.identity import Principal, get_principal

router = APIRouter(prefix="/v1", tags=["content"])


@router.get("/courses")
def list_courses(
    _: Annotated[Principal, Depends(get_principal)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> dict:
    return {"courses": content_repo.list_courses(conn)}


@router.get("/lessons/{lesson_id}")
def get_lesson(
    lesson_id: str,
    _: Annotated[Principal, Depends(get_principal)],
    conn: Annotated[Connection, Depends(get_conn)],
    lang: Literal["lv", "en"] = "lv",
) -> dict:
    lesson = content_repo.get_lesson(conn, lesson_id, lang)
    if lesson is None:
        # Unknown and not-approved look the same, so a draft cannot be probed for.
        raise HTTPException(status_code=404, detail="lesson not found")
    return lesson
