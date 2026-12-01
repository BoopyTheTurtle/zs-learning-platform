"""Per-learner progress through a course's modules (LRN-09, LRN-13, PRN-08).

A module is complete when the learner has viewed every slide and passed the module test; a
completed module stays complete. `record_test_result` rewrites the test result of
`learning_module_progress` from the learner's submitted attempts (#104). A final test keeps no
progress row: its state is read from its attempts (#109).
`rule_complete` states what the rules found. It certifies nothing: an instructor confirms
competence, and no field here records competence.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app import xapi
from app.course_tables import learning_module_progress, learning_slide_views
from app.courses_service import (
    final_test_of,
    module_pass_mark,
    module_slide_count,
    modules_of,
    page_in_module,
)
from app.question_tables import learning_test_attempts


def _slides_viewed(conn: Connection, learner_id: str, modules: list[Row]) -> dict[UUID, int]:
    """Slides viewed inside each module's pages: a view outside the range does not count (#241)."""
    by_id = {m.id: m for m in modules}
    rows = conn.execute(
        select(learning_slide_views.c.module_id, learning_slide_views.c.page).where(
            learning_slide_views.c.learner_id == learner_id,
            learning_slide_views.c.module_id.in_(list(by_id)),
        )
    )
    counts: dict[UUID, int] = {}
    for row in rows:
        if page_in_module(by_id[row.module_id], row.page):
            counts[row.module_id] = counts.get(row.module_id, 0) + 1
    return counts


def _results(conn: Connection, learner_id: str, module_ids: list[UUID]) -> dict[UUID, Row]:
    rows = conn.execute(
        select(learning_module_progress).where(
            learning_module_progress.c.learner_id == learner_id,
            learning_module_progress.c.module_id.in_(module_ids),
        )
    )
    return {row.module_id: row for row in rows}


def _module_progress(
    module: Row, viewed: int, result: Row | None, default_pass_mark: int
) -> dict[str, Any]:
    slides = module_slide_count(module)
    slides_complete = slides is not None and viewed >= slides
    completed_at = result.completed_at if result else None
    started = viewed > 0 or (result is not None and result.attempts > 0)
    status = "completed" if completed_at else "in_progress" if started else "not_started"
    return {
        "module_id": str(module.id),
        "position": module.position,
        "title": module.title,
        "status": status,
        "slides_viewed": viewed,
        "slide_count": slides,
        "slides_complete": slides_complete,
        "test": {
            "test_id": str(module.test_id),
            "pass_mark_percent": module_pass_mark(module, default_pass_mark),
            "attempts": result.attempts if result else 0,
            "best_score_percent": result.best_score_percent if result else None,
            "last_score_percent": result.last_score_percent if result else None,
            "passed": result.passed if result else False,
            "awaiting_review": result.awaiting_review if result else False,
        },
        "completed_at": completed_at.isoformat() if completed_at else None,
    }


def modules_progress(
    conn: Connection, learner_id: str, modules: list[Row], pass_mark_percent: int
) -> list[dict[str, Any]]:
    ids = [m.id for m in modules]
    viewed, results = _slides_viewed(conn, learner_id, modules), _results(conn, learner_id, ids)
    return [
        _module_progress(m, viewed.get(m.id, 0), results.get(m.id), pass_mark_percent)
        for m in modules
    ]


def modules_complete(conn: Connection, learner_id: str, course_id: UUID) -> bool:
    """Every module of the course is complete; a course without modules never is."""
    ids = [m.id for m in modules_of(conn, course_id)]
    done = conn.execute(
        select(func.count())
        .select_from(learning_module_progress)
        .where(
            learning_module_progress.c.learner_id == learner_id,
            learning_module_progress.c.module_id.in_(ids),
            learning_module_progress.c.completed_at.is_not(None),
        )
    ).scalar()
    return bool(ids) and done == len(ids)


def _final_test_progress(
    conn: Connection, learner_id: str, final: Row, unlocked: bool
) -> dict[str, Any]:
    """`passed` once any attempt passed; `locked` until every module is complete; `exhausted`
    when no attempt is left and none is open; otherwise `open`."""
    a = learning_test_attempts
    totals = conn.execute(
        select(
            func.count().label("used"),
            func.count().filter(a.c.state == "open").label("open"),
            func.max(a.c.score_percent).filter(a.c.status == "final").label("best"),
            func.bool_or(a.c.passed).label("passed"),
        ).where(a.c.learner_id == learner_id, a.c.final_test_id == final.id)
    ).one()
    if totals.passed:
        state = "passed"
    elif not unlocked and not totals.open:
        state = "locked"
    elif not totals.open and final.max_attempts is not None and totals.used >= final.max_attempts:
        state = "exhausted"
    else:
        state = "open"
    return {
        "test_id": str(final.id),
        "state": state,
        "attempts_used": totals.used,
        "max_attempts": final.max_attempts,
        "best_score_percent": totals.best,
    }


def course_progress(
    conn: Connection, learner_id: str, course_id: UUID, default_pass_mark: int
) -> dict[str, Any]:
    modules = modules_progress(conn, learner_id, modules_of(conn, course_id), default_pass_mark)
    completed = sum(1 for m in modules if m["status"] == "completed")
    all_modules = bool(modules) and completed == len(modules)
    final = final_test_of(conn, course_id)
    final_progress = (
        None if final is None else _final_test_progress(conn, learner_id, final, all_modules)
    )
    return {
        "course_id": str(course_id),
        "learner_id": learner_id,
        "modules": modules,
        "final_test": final_progress,
        "modules_completed": completed,
        "modules_total": len(modules),
        "rule_complete": all_modules and (final is None or final_progress["state"] == "passed"),
    }


def record_slide_view(
    conn: Connection, learner_id: str, module: Row, page: int, pass_mark_percent: int
) -> dict[str, Any]:
    """Idempotent: viewing a slide twice counts once."""
    first = not conn.execute(
        select(learning_slide_views.c.page)
        .where(
            learning_slide_views.c.learner_id == learner_id,
            learning_slide_views.c.module_id == module.id,
        )
        .limit(1)
    ).first()
    conn.execute(
        pg_insert(learning_slide_views)
        .values(learner_id=learner_id, module_id=module.id, page=page)
        .on_conflict_do_nothing()
    )
    if first:
        xapi.module_viewed(conn, learner_id, module.id)  # one statement per learner and module
    refresh_completion(conn, learner_id, module)
    return modules_progress(conn, learner_id, [module], pass_mark_percent)[0]


def refresh_completion(conn: Connection, learner_id: str, module: Row) -> None:
    """Stamp `completed_at` once every slide is viewed and the module test is passed."""
    viewed = _slides_viewed(conn, learner_id, [module]).get(module.id, 0)
    slides = module_slide_count(module)
    if slides is None or viewed < slides:
        return
    result = _results(conn, learner_id, [module.id]).get(module.id)
    if result is None or not result.passed or result.completed_at is not None:
        return
    conn.execute(
        learning_module_progress.update()
        .where(
            learning_module_progress.c.learner_id == learner_id,
            learning_module_progress.c.module_id == module.id,
        )
        .values(completed_at=func.now())
    )


def record_test_result(conn: Connection, learner_id: str, module: Row) -> None:
    """Recompute the module-test result from the learner's submitted attempts (LRN-09).

    `passed` and `completed_at` never go back: a later failed attempt lowers `last_score_percent`
    only. An attempt that awaits a human grade has no score and moves `awaiting_review`.
    """
    a = learning_test_attempts
    finals = a.c.status == "final"
    totals = conn.execute(
        select(
            func.count().label("attempts"),
            func.max(a.c.score_percent).filter(finals).label("best"),
            func.bool_or(a.c.passed).label("passed"),
            func.bool_or(a.c.status == "awaiting_review").label("awaiting"),
        ).where(
            a.c.learner_id == learner_id, a.c.test_id == module.test_id, a.c.state == "submitted"
        )
    ).one()
    last = conn.execute(
        select(a.c.score_percent)
        .where(
            a.c.learner_id == learner_id,
            a.c.test_id == module.test_id,
            a.c.state == "submitted",
            finals,
        )
        .order_by(a.c.submitted_at.desc(), a.c.number.desc())
        .limit(1)
    ).scalar()
    values = {
        "attempts": totals.attempts,
        "best_score_percent": totals.best,
        "last_score_percent": last,
        "passed": bool(totals.passed),
        "awaiting_review": bool(totals.awaiting),
        "updated_at": func.now(),
    }
    conn.execute(
        pg_insert(learning_module_progress)
        .values(learner_id=learner_id, module_id=module.id, **values)
        .on_conflict_do_update(index_elements=["learner_id", "module_id"], set_=values)
    )
    refresh_completion(conn, learner_id, module)
