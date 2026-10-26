from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from app.identity import Principal, get_principal, require_roles

app = FastAPI(title="knowledge", version="0.1.0")

# Roles that may change what the knowledge base serves. The AI service principal is absent
# on purpose: AI reads, humans write (ADR-0003).
CURATORS = ("content_owner", "admin")
UPLOADERS = ("instructor", "content_owner", "admin")


def not_implemented() -> HTTPException:
    return HTTPException(status_code=501, detail="not implemented yet")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/documents")
def list_documents(_: Annotated[Principal, Depends(get_principal)]):
    raise not_implemented()


@app.post("/v1/documents", status_code=201)
def create_document(_: Annotated[Principal, Depends(require_roles(*UPLOADERS))]):
    raise not_implemented()


@app.post("/v1/documents/{document_id}/versions", status_code=201)
def create_version(document_id: str, _: Annotated[Principal, Depends(require_roles(*UPLOADERS))]):
    raise not_implemented()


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
