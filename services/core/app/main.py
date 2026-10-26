import hmac
import time
from typing import Annotated

import jwt
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.dev_users import DEV_USERS
from app.identity import Principal, get_principal, require_roles

app = FastAPI(title="core", version="0.1.0")

# Who may create, and who may decide on, proposals. The AI service principal may create
# drafts only; it is absent from DECIDERS on purpose (ADR-0003, PRN-07).
PROPOSERS = ("instructor", "ai_service")
DECIDERS = ("instructor", "content_owner")


class LoginRequest(BaseModel):
    username: str
    password: str


def not_implemented() -> HTTPException:
    return HTTPException(status_code=501, detail="not implemented yet")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/auth/login")
def login(body: LoginRequest, settings: Annotated[Settings, Depends(get_settings)]):
    user = DEV_USERS.get(body.username)
    if user is None or not hmac.compare_digest(body.password, settings.dev_user_password):
        raise HTTPException(status_code=401, detail="bad credentials")
    now = int(time.time())
    claims = {
        "sub": body.username,
        "roles": user["roles"],
        "clearance": user["clearance"],
        "iat": now,
        "exp": now + settings.token_ttl_s,
    }
    return {
        "access_token": jwt.encode(claims, settings.jwt_secret, algorithm="HS256"),
        "token_type": "bearer",
        "expires_in": settings.token_ttl_s,
    }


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
