"""Routes of the module summary and key terms (#243, AUT-03, CNT-03, PRN-07).

The AI drafts through `POST /v1/modules/{id}/summary-drafts`; approval is a proposal decision
(`POST /v1/proposals/{id}/approve`, content owners only). A learner reads only the approved
summary, `GET /v1/modules/{id}/summary`.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, Engine

from app import summaries_service, summary_drafting
from app.config import Settings, get_settings
from app.deck_client import DeckSource, get_deck_source
from app.deps import get_conn, get_db
from app.gateway_client import Gateway, get_gateway
from app.identity import Principal, bearer_token, get_principal, require_roles
from app.summary_schemas import ModuleSummaryWrite

router = APIRouter(prefix="/v1", tags=["summaries"])

Anyone = Annotated[Principal, Depends(get_principal)]
Author = Annotated[Principal, Depends(require_roles("instructor", "content_owner"))]
ContentOwner = Annotated[Principal, Depends(require_roles("content_owner"))]
Conn = Annotated[Connection, Depends(get_conn)]
Token = Annotated[str, Depends(bearer_token)]
Lang = Annotated[Literal["lv", "en"], Query()]


@router.post("/modules/{module_id}/summary-drafts")
def post_modules_summary_drafts(
    module_id: str,
    principal: Author,
    token: Token,
    engine: Annotated[Engine, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    deck_source: Annotated[DeckSource, Depends(get_deck_source)],
    gateway: Annotated[Gateway, Depends(get_gateway)],
):
    # No `Conn` here: the call asks a model and holds no transaction while it works (#176).
    result = summary_drafting.draft_summary(
        engine, principal, token, module_id, settings, deck_source, gateway
    )
    return JSONResponse(
        jsonable_encoder(result), status_code=201 if result["proposal"] is not None else 200
    )


@router.get("/modules/{module_id}/summary")
def get_modules_summary(module_id: str, principal: Anyone, conn: Conn, lang: Lang = "lv"):
    return summaries_service.approved_view(conn, principal, module_id, lang)


@router.patch("/module-summaries/{summary_id}")
def patch_module_summaries(
    summary_id: str,
    body: ModuleSummaryWrite,
    principal: Author,
    token: Token,
    conn: Conn,
    deck_source: Annotated[DeckSource, Depends(get_deck_source)],
):
    changes = {k: v for k, v in body.model_dump(mode="json").items() if v is not None}
    return summaries_service.edit(conn, principal, token, deck_source, summary_id, changes)


@router.post("/module-summaries/{summary_id}/withdraw")
def post_module_summaries_withdraw(summary_id: str, principal: ContentOwner, conn: Conn):
    return summaries_service.withdraw(conn, principal, summary_id)
