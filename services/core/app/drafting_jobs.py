"""Question drafting as a job with a status (#242, AUT-02, SEC-25).

`POST /v1/modules/{id}/question-drafts` runs the checks that need no model, files a `queued`
job, and answers at once; a background task then runs `question_drafting.draft_questions` and
files the result on the job. The model call holds no transaction (#176): every status change is
its own short transaction. One job per module is queued or running at a time; a partial unique
index enforces it, so two requests at once cannot both win.

The job lives in this process. A job that was queued or running when core stopped is marked
`failed` with the error code `interrupted` at the next start (`mark_interrupted`); nothing
resumes on its own. With more than one core process, start-up would also fail the jobs of the
others: run one core process until the jobs get a lease.
"""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import Connection, Engine, insert, select, update
from sqlalchemy.exc import IntegrityError

from app import courses_service, question_drafting
from app.config import Settings
from app.deck_client import DeckSource
from app.drafting_job_tables import drafting_jobs as J
from app.errors import DomainError
from app.gateway_client import Gateway
from app.identity import Principal
from app.question_schemas import QuestionDraftRequest

log = logging.getLogger(__name__)

ACTIVE = ("queued", "running")
# The DomainError codes a job keeps as its own error code; #341 added the two deck codes.
CODES = {"ai_disabled", "ai_unavailable", "deck_not_readable", "deck_empty"}


def _now() -> datetime:
    return datetime.now(UTC)


def job_view(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "module_id": row.module_id,
        "kind": row.kind,
        "status": row.status,
        "request": row.request,
        "requested_by": row.requested_by,
        "created_at": row.created_at,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
        "progress": row.progress,
        "result": row.result,
        "error": row.error,
    }


def _in_progress() -> DomainError:
    return DomainError(
        409, "drafting_in_progress", "a drafting job of this module is queued or running"
    )


def start(
    engine: Engine,
    principal: Principal,
    module_id: str,
    settings: Settings,
    request: QuestionDraftRequest | None,
) -> dict[str, Any]:
    """Check the request, then file a `queued` job. 409 while one of the module is active."""
    question_drafting.precheck(engine, principal, module_id, settings, request)
    values = {
        "id": uuid4(),
        "module_id": UUID(module_id),
        "requested_by": principal.sub,
        "request": request.model_dump(mode="json") if request is not None else None,
    }
    try:
        with engine.begin() as conn:
            active = conn.execute(
                select(J.c.id).where(J.c.module_id == values["module_id"], J.c.status.in_(ACTIVE))
            ).first()
            if active is not None:
                raise _in_progress()
            row = conn.execute(insert(J).values(**values).returning(J)).one()
    except IntegrityError:  # another request filed a job between the check and the insert
        raise _in_progress() from None
    return job_view(row)


def _set(engine: Engine, job_id: UUID, **values: Any) -> None:
    with engine.begin() as conn:
        conn.execute(update(J).where(J.c.id == job_id).values(**values))


def _error_code(exc: DomainError) -> str:
    if exc.code in CODES:
        return exc.code
    if exc.code == "deck_not_found":
        return "unknown_document"
    # The contract's error codes end here; the reason stays in the log.
    return "ai_unavailable"


def run(
    job_id: UUID | str,
    engine: Engine,
    principal: Principal,
    token: str,
    settings: Settings,
    deck_source: DeckSource,
    gateway: Gateway,
    request: QuestionDraftRequest | None,
) -> None:
    """Run one job to its end. Never raises: a failure lands on the job."""
    job_id = UUID(str(job_id))
    module_id = None
    try:
        with engine.begin() as conn:
            row = conn.execute(
                update(J)
                .where(J.c.id == job_id, J.c.status == "queued")
                .values(status="running", started_at=_now())
                .returning(J.c.module_id)
            ).first()
        if row is None:
            return  # a restart failed it first
        module_id = row.module_id

        def progress(total: int, done: int) -> None:
            _set(engine, job_id, progress={"ranges_total": total, "ranges_done": done})

        result = question_drafting.draft_questions(
            engine,
            principal,
            token,
            str(module_id),
            settings,
            deck_source,
            gateway,
            request,
            progress=progress,
        )
        _finish(engine, job_id, "done", result=jsonable_encoder(result))
    except DomainError as exc:
        log.warning("drafting job %s failed: %s (%s)", job_id, exc.code, exc.detail)
        _finish(engine, job_id, "failed", error={"code": _error_code(exc)})
    except Exception:  # a job must end `failed`, never stay `running`
        log.exception("drafting job %s failed", job_id)
        _finish(engine, job_id, "failed", error={"code": "ai_unavailable"})


def _finish(engine: Engine, job_id: UUID, status: str, **values: Any) -> None:
    try:
        with engine.begin() as conn:
            conn.execute(
                update(J)
                .where(J.c.id == job_id, J.c.status.in_(ACTIVE))
                .values(status=status, finished_at=_now(), **values)
            )
    except Exception:
        log.exception("drafting job %s: its end could not be filed", job_id)


def mark_interrupted(engine: Engine) -> int:
    """Fail every queued or running job: core restarted and nothing resumes (start-up)."""
    with engine.begin() as conn:
        done = conn.execute(
            update(J)
            .where(J.c.status.in_(ACTIVE))
            .values(status="failed", finished_at=_now(), error={"code": "interrupted"})
        )
    return done.rowcount


def read_job(conn: Connection, principal: Principal, job_id: str) -> dict[str, Any]:
    uid = courses_service.parse_uuid(job_id)
    row = None if uid is None else conn.execute(select(J).where(J.c.id == uid)).first()
    if row is None:
        raise courses_service.not_found()
    courses_service.require_module(conn, principal, str(row.module_id))
    return job_view(row)


def latest_job(conn: Connection, principal: Principal, module_id: str) -> dict[str, Any]:
    module, _ = courses_service.require_module(conn, principal, module_id)
    row = conn.execute(
        select(J).where(J.c.module_id == module.id).order_by(J.c.created_at.desc()).limit(1)
    ).first()
    if row is None:
        raise courses_service.not_found()
    return job_view(row)
