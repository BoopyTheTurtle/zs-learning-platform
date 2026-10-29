from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from app.config import get_settings
from app.identity import Principal, get_principal, require_roles
from app.routes_audit import router as audit_router
from app.routes_content import router as content_router
from app.routes_courses import router as courses_router
from app.routes_dashboard import router as dashboard_router
from app.routes_identity import router as identity_router
from app.routes_quiz import router as quiz_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings()  # refuse to start with unsafe settings outside dev
    yield


app = FastAPI(title="core", version="0.1.0", lifespan=lifespan)
app.include_router(identity_router)
app.include_router(content_router)
app.include_router(courses_router)
app.include_router(quiz_router)
app.include_router(dashboard_router)
app.include_router(audit_router)

# Who may create, and who may decide on, proposals. The AI service principal may create
# drafts only; it is absent from DECIDERS on purpose (ADR-0003, PRN-07).
PROPOSERS = ("instructor", "ai_service")
DECIDERS = ("instructor", "content_owner")
# Approving or rejecting a question or a course publication is the content owner's (CNT-02).
APPROVERS = ("content_owner",)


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


@app.get("/v1/proposals")
def list_proposals(_: Annotated[Principal, Depends(require_roles(*DECIDERS))]):
    raise not_implemented()


@app.post("/v1/proposals", status_code=201)
def create_proposal(_: Annotated[Principal, Depends(require_roles(*PROPOSERS))]):
    raise not_implemented()


@app.post("/v1/proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: str, _: Annotated[Principal, Depends(require_roles(*APPROVERS))]):
    raise not_implemented()


@app.post("/v1/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: str, _: Annotated[Principal, Depends(require_roles(*APPROVERS))]):
    raise not_implemented()
