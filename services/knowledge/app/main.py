from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from app.config import get_settings
from app.identity import Principal, get_principal, require_roles
from app.routes_documents import build_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings()  # refuse to start with unsafe settings outside dev
    yield


app = FastAPI(title="knowledge", version="0.1.0", lifespan=lifespan)

# Roles that may change what the knowledge base serves. The AI service principal is absent
# on purpose: AI reads, humans write (ADR-0003).
CURATORS = ("content_owner", "admin")
UPLOADERS = ("instructor", "content_owner", "admin")

# Upload, document list, and version list (ticket 08).
app.include_router(build_router(UPLOADERS))


def not_implemented() -> HTTPException:
    return HTTPException(status_code=501, detail="not implemented yet")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/versions/{version_id}/approve")
def approve_version(version_id: str, _: Annotated[Principal, Depends(require_roles(*CURATORS))]):
    raise not_implemented()


@app.post("/v1/versions/{version_id}/revoke")
def revoke_version(version_id: str, _: Annotated[Principal, Depends(require_roles(*CURATORS))]):
    raise not_implemented()


@app.post("/v1/search")
def search(_: Annotated[Principal, Depends(get_principal)]):
    raise not_implemented()


@app.post("/v1/answer")
def answer(_: Annotated[Principal, Depends(get_principal)]):
    raise not_implemented()
