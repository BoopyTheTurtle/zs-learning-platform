from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI

from app import lti_worker, suggestions_job
from app.config import get_settings
from app.errors import DomainError, domain_error_handler
from app.identity import Principal, get_principal
from app.lti_dev_platform import router as lti_dev_platform_router
from app.routes_audit import router as audit_router
from app.routes_courses import router as courses_router
from app.routes_dashboard import router as dashboard_router
from app.routes_identity import router as identity_router
from app.routes_levels import router as levels_router
from app.routes_lti import router as lti_router
from app.routes_proposals import router as proposals_router
from app.routes_question_stats import router as question_stats_router
from app.routes_reports import router as reports_router
from app.routes_suggestions import router as suggestions_router
from app.routes_tutor import router as tutor_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()  # refuse to start with unsafe settings outside dev
    worker = lti_worker.start(settings)  # None unless a platform is registered (#260)
    suggestions = suggestions_job.start(settings)  # raises suggestions by rule (#248)
    yield
    for task in (worker, suggestions):
        if task is not None:
            task.cancel()


app = FastAPI(title="core", version="0.1.0", lifespan=lifespan)
app.include_router(identity_router)
app.include_router(lti_router)
app.include_router(lti_dev_platform_router)  # dev only; 404 elsewhere
app.include_router(courses_router)
app.include_router(reports_router)
app.include_router(question_stats_router)
app.include_router(suggestions_router)
app.include_router(dashboard_router)
app.include_router(levels_router)
app.include_router(tutor_router)
app.include_router(audit_router)
app.include_router(proposals_router)
app.add_exception_handler(DomainError, domain_error_handler)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/me")
def me(principal: Annotated[Principal, Depends(get_principal)]) -> dict:
    return {
        "sub": principal.sub,
        "roles": sorted(principal.roles),
        "clearance": principal.clearance,
        "groups": sorted(principal.groups),
    }
