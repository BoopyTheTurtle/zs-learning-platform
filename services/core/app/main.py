from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from app.identity import Principal, get_principal, require_roles
from app.routes_identity import router as identity_router

app = FastAPI(title="core", version="0.1.0")
app.include_router(identity_router)

# Who may create, and who may decide on, proposals. The AI service principal may create
# drafts only; it is absent from DECIDERS on purpose (ADR-0003, PRN-07).
PROPOSERS = ("instructor", "ai_service")
DECIDERS = ("instructor", "content_owner")


def not_implemented() -> HTTPException:
    return HTTPException(status_code=501, detail="not implemented yet")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/me")
def me(principal: Annotated[Principal, Depends(get_principal)]) -> dict:
    return {
        "sub": principal.sub,
        "roles": sorted(principal.roles),
        "clearance": principal.clearance,
    }


@app.get("/v1/courses")
def list_courses(_: Annotated[Principal, Depends(get_principal)]):
    raise not_implemented()


@app.get("/v1/proposals")
def list_proposals(_: Annotated[Principal, Depends(require_roles(*DECIDERS))]):
    raise not_implemented()


@app.post("/v1/proposals", status_code=201)
def create_proposal(_: Annotated[Principal, Depends(require_roles(*PROPOSERS))]):
    raise not_implemented()


@app.post("/v1/proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: str, _: Annotated[Principal, Depends(require_roles(*DECIDERS))]):
    raise not_implemented()


@app.post("/v1/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: str, _: Annotated[Principal, Depends(require_roles(*DECIDERS))]):
    raise not_implemented()


@app.get("/v1/learners/{learner_id}/recommendations")
def recommendations(learner_id: str, _: Annotated[Principal, Depends(get_principal)]):
    raise not_implemented()
