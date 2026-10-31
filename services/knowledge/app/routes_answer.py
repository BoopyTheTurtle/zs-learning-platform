"""Ask a question, get a cited answer or a refusal (AST-01, AST-02, AST-06, SCN-05)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import Engine

from app.answering import AnswerBody, AnswerResponse, AnswerTrace, answer_event, answer_question
from app.audit import AuditSink, emit_safely, get_audit_sink
from app.config import Settings, get_settings
from app.core_client import AiSwitch, get_ai_switch, require_ai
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
        ai_switch: Annotated[AiSwitch, Depends(get_ai_switch)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        require_ai(ai_switch)
        trace = AnswerTrace()
        response = answer_question(ro_engine, gateway, settings, principal, body, trace)
        emit_safely(sink, answer_event(principal, response, trace))
        return response

    return router
