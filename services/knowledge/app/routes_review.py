"""Review routes: read a version in review, classify it, reject it (curators only).

Stubs until the review PR lands. They check the caller like the real routes will, then answer 501,
so the app and contracts/knowledge.openapi.yaml expose the same operations meanwhile.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.identity import Principal, get_principal
from app.routes_documents import error, require_manager


def build_review_router(curators: tuple[str, ...]) -> APIRouter:
    router = APIRouter()

    def curator(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        return require_manager(principal, curators)

    def not_implemented(_: Annotated[Principal, Depends(curator)]) -> None:
        raise error(501, "not_implemented", "The review endpoints are not built yet.")

    for method, path in (
        ("get", "/v1/versions/{version_id}"),
        ("get", "/v1/versions/{version_id}/chunks"),
        ("get", "/v1/versions/{version_id}/original"),
        ("put", "/v1/versions/{version_id}/classification"),
        ("post", "/v1/versions/{version_id}/reject"),
    ):
        router.add_api_route(path, not_implemented, methods=[method], include_in_schema=True)
    return router
