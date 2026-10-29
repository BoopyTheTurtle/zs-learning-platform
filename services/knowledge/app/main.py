from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.routes_answer import build_answer_router
from app.routes_documents import build_router
from app.routes_index import build_index_router
from app.routes_pages import build_pages_router
from app.routes_render import build_render_router
from app.routes_review import build_review_router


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

# Approval into the index, revocation, and hybrid search (tickets 11, 12, and 33).
app.include_router(build_index_router(CURATORS))

# Review: read a version in review, classify it, reject it (stubs until the review PR).
app.include_router(build_review_router(CURATORS))

# Withdraw (a stub until ticket #93).
app.include_router(build_render_router(CURATORS))

# The page list, page images, and rendered PDF (ticket #94).
app.include_router(build_pages_router(CURATORS))

# Cited answers and refusals (ticket 11).
app.include_router(build_answer_router())


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
