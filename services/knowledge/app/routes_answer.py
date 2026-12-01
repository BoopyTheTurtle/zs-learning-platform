"""Ask a question, get a cited answer or a refusal (AST-01, AST-02, AST-06, SCN-05)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine

from app.answering import AnswerBody, AnswerResponse, AnswerTrace, answer_event, answer_question
from app.audit import AuditEvent, AuditSink, emit_safely, get_audit_sink
from app.config import Settings, get_settings
from app.core_client import AiSwitch, get_ai_switch, require_ai
from app.errors import error
from app.gateway import Gateway, get_gateway
from app.identity import (
    Principal,
    get_eval_reviewer,
    get_gap_reader,
    get_principal,
    get_refusal_reader,
)
from app.outcomes import (
    OutcomeInput,
    empty_searches,
    list_outcomes,
    rate,
    record_outcome,
    refusal_gaps,
    set_eval_case,
)
from app.ratelimit import limit_answer
from app.routes_index import get_engine, get_ro_engine

REASON = Literal[
    "medic_level", "off_topic", "no_source", "invalid_answer", "answer_incomplete", "ai_unavailable"
]


class EvalCaseMark(BaseModel):
    model_config = ConfigDict(extra="forbid")

    eval_case: bool


class AnswerRating(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Literal["helpful", "not_helpful"]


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
        engine: Annotated[Engine, Depends(get_engine)],
        _: Annotated[None, Depends(limit_answer)],
    ):
        require_ai(ai_switch)
        trace = AnswerTrace()
        response = answer_question(ro_engine, gateway, settings, principal, body, trace)
        emit_safely(sink, answer_event(principal, response, trace))
        # One outcome per answer, refusal included, with no user ID (#247, ANA-03).
        response.answer_id = record_outcome(
            engine,
            settings,
            principal,
            OutcomeInput(
                status=response.status,
                reason=response.refusal.reason if response.refusal else None,
                mode=response.mode,
                question=body.question,
                language=body.language,
                scope_document_id=body.scope.document_id if body.scope else None,
                scope_page=body.scope.page if body.scope else None,
                retrieved_classification=trace.retrieved_classification,
            ),
        )
        return response

    @router.post("/v1/answers/{answer_id}/rating", response_model=AnswerRating, status_code=201)
    def rate_answer(
        answer_id: str,
        body: AnswerRating,
        principal: Annotated[Principal, Depends(get_principal)],
        engine: Annotated[Engine, Depends(get_engine)],
        settings: Annotated[Settings, Depends(get_settings)],
    ):
        if principal.is_service:
            raise error(403, "role_not_permitted", "Only a person rates an answer.")
        try:
            found = uuid.UUID(answer_id)
        except ValueError:
            raise error(404, "answer_not_found", "No such answer.") from None
        match rate(engine, settings, found, body.rating):
            case "not_found":
                raise error(404, "answer_not_found", "No such answer.")
            case "already_rated":
                raise error(409, "already_rated", "This answer has a rating.")
        return body

    @router.get("/v1/gaps/refusals")
    def refusals(
        principal: Annotated[Principal, Depends(get_refusal_reader)],
        engine: Annotated[Engine, Depends(get_engine)],
        settings: Annotated[Settings, Depends(get_settings)],
        since: datetime | None = None,
        reason: Annotated[list[REASON] | None, Query()] = None,
        document_id: uuid.UUID | None = None,
        min_count: Annotated[int, Query(ge=1)] = 2,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ):
        return refusal_gaps(
            engine,
            settings,
            principal,
            since=since,
            reasons=reason,
            document_id=document_id,
            min_count=min_count,
            limit=limit,
        )

    @router.get("/v1/gaps/empty-searches")
    def empty(
        _: Annotated[Principal, Depends(get_gap_reader)],
        engine: Annotated[Engine, Depends(get_engine)],
        settings: Annotated[Settings, Depends(get_settings)],
        since: datetime | None = None,
        min_count: Annotated[int, Query(ge=1)] = 2,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ):
        return empty_searches(engine, settings, since=since, min_count=min_count, limit=limit)

    @router.get("/v1/answer-outcomes")
    def outcomes(
        principal: Annotated[Principal, Depends(get_eval_reviewer)],
        engine: Annotated[Engine, Depends(get_engine)],
        settings: Annotated[Settings, Depends(get_settings)],
        kind: Literal["refused", "not_helpful"] | None = None,
        eval_case: bool | None = None,
        topic: Annotated[str | None, Query(max_length=300)] = None,
        since: datetime | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ):
        return list_outcomes(
            engine,
            settings,
            principal,
            kind=kind,
            eval_case=eval_case,
            topic=topic,
            since=since,
            limit=limit,
        )

    @router.put("/v1/answer-outcomes/{outcome_id}/eval-case")
    def mark_eval_case(
        outcome_id: uuid.UUID,
        body: EvalCaseMark,
        principal: Annotated[Principal, Depends(get_eval_reviewer)],
        engine: Annotated[Engine, Depends(get_engine)],
        sink: Annotated[AuditSink, Depends(get_audit_sink)],
    ):
        result = set_eval_case(engine, principal, outcome_id, body.eval_case)
        if result == "not_found":
            raise error(404, "outcome_not_found", "No such outcome.")
        if result == "question_not_stored":
            raise error(409, "question_not_stored", "This outcome holds no question text.")
        action = "eval_case.mark" if body.eval_case else "eval_case.unmark"
        detail = {"eval_case": body.eval_case}
        emit_safely(sink, AuditEvent(action, principal.sub, str(outcome_id), detail))
        return result

    return router
