"""Ask a question, get a cited answer or a refusal (AST-01, AST-02, AST-06, SCN-05)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import Engine

from app.answering import AnswerBody, AnswerResponse, answer_question
from app.config import Settings, get_settings
from app.gateway import Gateway, get_gateway
from app.identity import Principal, get_principal
from app.routes_index import get_ro_engine


def build_answer_router() -> APIRouter:
    router = APIRouter()

    @router.post("/v1/answer", response_model=AnswerResponse)
    def answer(
        body: AnswerBody,
        principal: Annotated[Principal, Depends(get_principal)],
        ro_engine: Annotated[Engine, Depends(get_ro_engine)],
        gateway: Annotated[Gateway, Depends(get_gateway)],
        settings: Annotated[Settings, Depends(get_settings)],
    ):
        return answer_question(ro_engine, gateway, settings, principal, body)

    return router
