"""Withdraw: a stub until ticket #93 lands. It checks the caller like the real route will, then
answers 501, so the app and contracts/knowledge.openapi.yaml expose the same operation meanwhile.
The page list, page images, and PDF live in `routes_pages.py` (ticket #94)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.identity import Principal, get_principal
from app.routes_documents import error, require_manager


def build_render_router(curators: tuple[str, ...]) -> APIRouter:
    router = APIRouter()

    def withdrawer(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        """Curators, and instructors for the versions they uploaded. The stub cannot tell whose
        version it is, so it lets every instructor through; #93 adds the uploader check."""
        return require_manager(principal, (*curators, "instructor"))

    def withdraw_stub(_: Annotated[Principal, Depends(withdrawer)]) -> None:
        raise error(501, "not_implemented", "Withdraw is not built yet.")

    router.add_api_route(
        "/v1/versions/{version_id}/withdraw",
        withdraw_stub,
        methods=["post"],
        include_in_schema=True,
    )
    return router
