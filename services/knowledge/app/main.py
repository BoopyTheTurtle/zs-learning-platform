import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.embedding_store import EmbeddingTableError
from app.routes_answer import build_answer_router
from app.routes_documents import build_router
from app.routes_index import build_index_router
from app.routes_pages import build_pages_router
from app.routes_review import build_review_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings()  # refuse to start with unsafe settings outside dev
    yield


app = FastAPI(title="knowledge", version="0.1.0", lifespan=lifespan)
log = logging.getLogger("knowledge.main")


@app.exception_handler(EmbeddingTableError)
def embedding_table_missing(_: Request, exc: EmbeddingTableError) -> JSONResponse:
    """The gateway's embedding model has no table (#253): the operator swapped the model and has
    not built its table yet. The write rolled back; nothing is stored or published."""
    log.error("embedding refused: %s", exc)
    return JSONResponse(
        status_code=503,
        content={
            "detail": {
                "code": "embedding_unavailable",
                "message": "The embedding model is unavailable. Try again later.",
            }
        },
    )


# Roles that may change what the knowledge base serves. The AI service principal is absent
# on purpose: AI reads, humans write (ADR-0003).
CURATORS = ("content_owner", "admin")
UPLOADERS = ("instructor", "content_owner", "admin")

# Upload publishes; document list, version list, and the safety-critical flag (ADR-0016,
# tickets 08, 93, and 222).
app.include_router(build_router(UPLOADERS, CURATORS))

# Withdraw, hybrid search, and the deprecated approve and revoke (tickets 12, 33, and 93).
app.include_router(build_index_router(CURATORS, UPLOADERS))

# The extraction check: read a version, classify it, the deprecated reject (tickets 45 and 93).
app.include_router(build_review_router(CURATORS))

# The page list, page images, and rendered PDF (ticket #94).
app.include_router(build_pages_router(CURATORS))

# Cited answers and refusals (ticket 11).
app.include_router(build_answer_router())


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
