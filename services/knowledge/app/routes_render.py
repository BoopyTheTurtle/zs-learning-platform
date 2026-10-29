"""Withdraw and the rendered pages: the PDF and the page images of a version.

Stubs until tickets #93 (withdraw) and #94 (render pipeline) land. They check the caller like the
real routes will, then answer 501, so the app and contracts/knowledge.openapi.yaml expose the same
operations meanwhile. Those tickets replace this module.
"""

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

    def reader(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        """Any human principal may read pages; a service principal may not."""
        if principal.is_service:
            raise error(403, "role_not_permitted", "A service principal may not read pages.")
        return principal

    def withdraw_stub(_: Annotated[Principal, Depends(withdrawer)]) -> None:
        raise error(501, "not_implemented", "Withdraw is not built yet.")

    def pages_stub(_: Annotated[Principal, Depends(reader)]) -> None:
        raise error(501, "not_implemented", "Page rendering is not built yet.")

    withdraw_path = "/v1/versions/{version_id}/withdraw"
    router.add_api_route(withdraw_path, withdraw_stub, methods=["post"], include_in_schema=True)
    for path in (
        "/v1/versions/{version_id}/pages",
        "/v1/versions/{version_id}/pages/{n}/image",
        "/v1/versions/{version_id}/pdf",
    ):
        router.add_api_route(path, pages_stub, methods=["get"], include_in_schema=True)
    return router
