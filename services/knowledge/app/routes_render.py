"""The rendered pages: the PDF and the page images of a version.

Stubs until ticket #94 (render pipeline) lands. They check the caller like the real routes will,
then answer 501, so the app and contracts/knowledge.openapi.yaml expose the same operations
meanwhile. That ticket replaces this module. Withdraw lives in routes_index (#93).
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.identity import Principal, get_principal
from app.routes_documents import error


def build_render_router(curators: tuple[str, ...]) -> APIRouter:
    router = APIRouter()

    def reader(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        """Any human principal may read pages; a service principal may not."""
        if principal.is_service:
            raise error(403, "role_not_permitted", "A service principal may not read pages.")
        return principal

    def pages_stub(_: Annotated[Principal, Depends(reader)]) -> None:
        raise error(501, "not_implemented", "Page rendering is not built yet.")

    for path in (
        "/v1/versions/{version_id}/pages",
        "/v1/versions/{version_id}/pages/{n}/image",
        "/v1/versions/{version_id}/pdf",
    ):
        router.add_api_route(path, pages_stub, methods=["get"], include_in_schema=True)
    return router
