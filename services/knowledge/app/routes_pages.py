"""The rendered pages of a version: the page list, one page image, its text, and the PDF
(DOC-11, AST-07).

Search results and citations name a page or a slide (`page`, `page_image_url`); the learner
sees it here. Every request checks the caller again: a human principal, a document they reach
(clearance and audience, `app/access.py`), and a version that is searchable. A curator may also
read the versions the record keeps. A link copied from a search result gives nothing to a caller
below the document's classification or outside its audience: the same 404 as a missing version.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import Engine, Row

from app import repo
from app.identity import Principal, get_principal
from app.ingestion import render
from app.ingestion.blobstore import BlobError, BlobNotFound, BlobStore
from app.routes_documents import error, get_blob_store, get_engine
from app.routes_index import parse_version_id
from app.routes_review import _counted, _download_name

log = logging.getLogger("knowledge.pages")

# Searchable versions: any reader. The record (superseded and withdrawn): curators only.
PUBLISHED = frozenset({"published"})
RECORD = frozenset({"superseded", "withdrawn"})

NO_STORE = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}


class PageRef(BaseModel):
    page: int
    image_url: str


class PageText(BaseModel):
    version_id: str
    page: int
    text: str


class PageList(BaseModel):
    version_id: str
    document_id: str
    document_title: str
    page_count: int
    pdf_url: str
    pages: list[PageRef]


def _stream(blobs: BlobStore, key: str, media_type: str, headers: dict[str, str]):
    try:
        size, pieces = blobs.stream(key)
    except BlobNotFound as exc:
        raise error(404, "pages_not_rendered", "This version has no rendered pages.") from exc
    except BlobError as exc:
        log.error("rendered file %s unreadable: %s", key, exc)
        raise error(
            503, "storage_unavailable", "The file store is unavailable. Try again later."
        ) from exc
    return StreamingResponse(
        _counted(pieces, size),
        media_type=media_type,
        headers={"Content-Length": str(size), **NO_STORE, **headers},
    )


def build_pages_router(curators: tuple[str, ...]) -> APIRouter:
    router = APIRouter()

    def reader(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        """Any human principal may read pages; a service principal may not."""
        if principal.is_service:
            raise error(403, "role_not_permitted", "A service principal may not read pages.")
        return principal

    Reader = Annotated[Principal, Depends(reader)]
    Db = Annotated[Engine, Depends(get_engine)]

    def load(engine: Engine, principal: Principal, version_id: str) -> Row:
        """The version if this caller may see its pages. Every refusal is the same 404, so a
        version's existence, class, and state tell a stranger nothing."""
        parsed = parse_version_id(version_id)
        with engine.connect() as conn:
            row = repo.get_version(conn, parsed, principal)
        allowed = PUBLISHED | (RECORD if principal.roles.intersection(curators) else frozenset())
        if row is None or row.status not in allowed:
            raise error(404, "version_not_found", "No such version.")
        return row

    @router.get("/v1/versions/{version_id}/pages", response_model=PageList)
    def list_pages(version_id: str, principal: Reader, engine: Db) -> PageList:
        row = load(engine, principal, version_id)
        if not row.page_count:
            raise error(404, "pages_not_rendered", "This version has no rendered pages.")
        base = f"/v1/versions/{row.id}"
        return PageList(
            version_id=str(row.id),
            document_id=str(row.document_id),
            document_title=row.title,
            page_count=row.page_count,
            pdf_url=f"{base}/pdf",
            pages=[
                PageRef(page=n, image_url=f"{base}/pages/{n}/image")
                for n in range(1, row.page_count + 1)
            ],
        )

    @router.get("/v1/versions/{version_id}/pages/{n}/image")
    def page_image(
        version_id: str,
        n: int,
        principal: Reader,
        engine: Db,
        blobs: Annotated[BlobStore, Depends(get_blob_store)],
    ):
        row = load(engine, principal, version_id)
        if not row.page_count or not 1 <= n <= row.page_count:
            raise error(404, "page_not_found", "No such page.")
        return _stream(blobs, render.page_key(row.blob_key, n), "image/png", {})

    @router.get("/v1/versions/{version_id}/pages/{n}/text", response_model=PageText)
    def page_text(
        version_id: str, n: int, response: Response, principal: Reader, engine: Db
    ) -> PageText:
        row = load(engine, principal, version_id)
        if not row.page_count or not 1 <= n <= row.page_count:
            raise error(404, "page_not_found", "No such page.")
        with engine.connect() as conn:
            text = repo.page_text(conn, principal, row.id, n)
        response.headers.update(NO_STORE)
        return PageText(version_id=str(row.id), page=n, text=text)

    @router.get("/v1/versions/{version_id}/pdf")
    def rendered_pdf(
        version_id: str,
        principal: Reader,
        engine: Db,
        blobs: Annotated[BlobStore, Depends(get_blob_store)],
    ):
        row = load(engine, principal, version_id)
        # An uploaded PDF is its own rendering; everything else has a converted copy.
        key = row.blob_key if row.format == "pdf" else render.pdf_key(row.blob_key)
        return _stream(
            blobs,
            key,
            "application/pdf",
            {
                "Content-Disposition": f"inline; {_download_name(row.filename)}",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )

    return router
