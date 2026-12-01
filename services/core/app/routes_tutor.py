"""The tutor: ask about an answer or a slide, keep the conversation, count questions (#229).

Only a learner asks and only the learner reads the text (AST-03, SEC-19). Instructors read counts
per module for their own groups, with no text (`tutor_service`). While the learner has a graded
test open, every question answers 409 (PRN-07, AST-04).
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Connection, Engine

from app import tutor_service
from app.answer_client import AnswerSource, get_answer_source
from app.config import Settings, get_settings
from app.deps import get_conn, get_db
from app.identity import Principal, bearer_token, get_principal
from app.tutor_service import TutorTurnWrite
from app.visibility import LearnerScope, acting_learner, instructed_group

router = APIRouter(prefix="/v1", tags=["tutor"])

Anyone = Annotated[Principal, Depends(get_principal)]
Conn = Annotated[Connection, Depends(get_conn)]
Config = Annotated[Settings, Depends(get_settings)]
Acting = Annotated[LearnerScope, Depends(acting_learner)]
Group = Annotated[str, Depends(instructed_group)]
Lang = Annotated[Literal["lv", "en"], Query()]


@router.get("/tutor/conversations")
def get_tutor_conversations(
    scope: Acting, conn: Conn, limit: Annotated[int, Query(ge=1, le=50)] = 20
):
    return tutor_service.list_conversations(conn, scope.learner_id, limit)


@router.post("/tutor/conversations", status_code=201)
def post_tutor_conversations(
    body: TutorTurnWrite,
    principal: Anyone,
    engine: Annotated[Engine, Depends(get_db)],
    settings: Config,
    answers: Annotated[AnswerSource, Depends(get_answer_source)],
    token: Annotated[str, Depends(bearer_token)],
    lang: Lang = "lv",
):
    # No `Conn`: knowledge answers while no transaction is held.
    turn, conversation = tutor_service.ask(
        engine, principal, token, None, body, lang, answers, settings
    )
    return tutor_service.new_conversation_json(turn, conversation)


@router.get("/tutor/conversations/{conversation_id}")
def get_tutor_conversations_id(conversation_id: str, scope: Acting, conn: Conn):
    conversation = tutor_service.own_conversation(conn, scope.learner_id, conversation_id)
    return tutor_service.conversation_json(conn, conversation)


@router.post("/tutor/conversations/{conversation_id}/turns", status_code=201)
def post_tutor_conversations_turns(
    conversation_id: str,
    body: TutorTurnWrite,
    principal: Anyone,
    engine: Annotated[Engine, Depends(get_db)],
    settings: Config,
    answers: Annotated[AnswerSource, Depends(get_answer_source)],
    token: Annotated[str, Depends(bearer_token)],
    lang: Lang = "lv",
):
    turn, _ = tutor_service.ask(
        engine, principal, token, conversation_id, body, lang, answers, settings
    )
    return tutor_service.turn_json(turn)


@router.get("/groups/{group_id}/tutor-questions")
def get_groups_tutor_questions(
    group_id: Group,
    conn: Conn,
    course_id: Annotated[UUID | None, Query()] = None,
    lang: Lang = "lv",
):
    return tutor_service.question_counts(conn, group_id, course_id, lang)
