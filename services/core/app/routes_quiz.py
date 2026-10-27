"""Lesson test routes (LRN-06, LRN-09, LRN-11, CNT-05) and the pictures they show.

The learner is always the token's subject (`acting_learner`); no route takes a learner ID.
Rules and their numbers live in `app.quiz_rules` and settings. Logic lives in `app.quiz_service`.
"""

import random
import re
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import Connection

from app import content_repo, quiz_service
from app.config import Settings, get_settings
from app.deps import get_conn
from app.identity import Principal, get_principal
from app.quiz_rules import QuizRules
from app.visibility import LearnerScope, acting_learner

router = APIRouter(prefix="/v1", tags=["quiz"])

Lang = Literal["lv", "en"]
MODULE_ID = re.compile(r"^module-\d{2}$")
FILENAME = re.compile(r"^[a-z0-9][a-z0-9._-]*\.(png|jpg|jpeg|svg|webp)$")
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}


def get_rules(settings: Annotated[Settings, Depends(get_settings)]) -> QuizRules:
    return QuizRules.from_settings(settings)


def get_rng() -> random.Random:
    """Tests override this with a seeded generator."""
    return random.Random()


Learner = Annotated[LearnerScope, Depends(acting_learner)]
Conn = Annotated[Connection, Depends(get_conn)]
Rules = Annotated[QuizRules, Depends(get_rules)]
Rng = Annotated[random.Random, Depends(get_rng)]


class SubmitRequest(BaseModel):
    answers: dict[str, dict[str, Any]]


def _refusal(exc: quiz_service.QuizError) -> Response:
    body: dict[str, str] = {"detail": exc.detail}
    if exc.code:
        body["code"] = exc.code
    return JSONResponse(status_code=exc.status, content=body)


@router.post("/lessons/{lesson_id}/attempts")
def start_attempt(
    lesson_id: str,
    response: Response,
    scope: Learner,
    conn: Conn,
    rules: Rules,
    rng: Rng,
    lang: Lang = "lv",
):
    try:
        attempt, created = quiz_service.start_or_resume(
            conn, scope.learner_id, lesson_id, rules, rng
        )
        payload = quiz_service.attempt_payload(conn, attempt, lang)
    except quiz_service.QuizError as exc:
        return _refusal(exc)
    response.status_code = 201 if created else 200
    return payload


@router.get("/attempts/{attempt_id}")
def read_attempt(attempt_id: uuid.UUID, scope: Learner, conn: Conn, lang: Lang = "lv"):
    try:
        attempt = quiz_service.find_attempt(conn, scope.learner_id, attempt_id)
        return quiz_service.attempt_payload(conn, attempt, lang)
    except quiz_service.QuizError as exc:
        return _refusal(exc)


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(
    attempt_id: uuid.UUID,
    body: SubmitRequest,
    scope: Learner,
    conn: Conn,
    rules: Rules,
    rng: Rng,
    lang: Lang = "lv",
):
    try:
        return quiz_service.submit(
            conn, scope.learner_id, attempt_id, body.answers, rules, rng, lang
        )
    except quiz_service.QuizError as exc:
        return _refusal(exc)  # the service refuses before it writes anything


@router.get("/me/progress")
def my_progress(scope: Learner, conn: Conn, lang: Lang = "lv"):
    return quiz_service.progress(conn, scope.learner_id, lang)


@router.get("/content/images/{module_id}/{filename}")
def content_image(
    module_id: str,
    filename: str,
    _: Annotated[Principal, Depends(get_principal)],
    conn: Conn,
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Serve a picture only when an approved lesson or question names it (CNT-03)."""
    path = f"images/{filename}"
    if (
        not MODULE_ID.match(module_id)
        or not FILENAME.match(filename)
        or not content_repo.picture_is_served(conn, module_id, path)
    ):
        raise HTTPException(status_code=404, detail="picture not found")
    root = Path(settings.content_dir).resolve()
    file = (root / module_id / path).resolve()
    if not file.is_relative_to(root) or not file.is_file():
        raise HTTPException(status_code=404, detail="picture not found")
    return FileResponse(
        file,
        media_type=MEDIA_TYPES[file.suffix.lower()],
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )
