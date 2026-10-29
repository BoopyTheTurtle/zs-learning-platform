"""Per-learner progress through a course's modules (LRN-09, LRN-13, PRN-08).

A module is complete when the learner has viewed every slide and passed the module test; a
completed module stays complete. The test result is a placeholder row until #104 writes real
attempts: it should update `learning_module_progress` and call `refresh_completion`.
`rule_complete` states what the rules found. It certifies nothing: an instructor confirms
competence, and no field here records competence.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.course_tables import learning_module_progress, learning_slide_views
from app.courses_service import modules_of


def _slides_viewed(conn: Connection, learner_id: str, module_ids: list[UUID]) -> dict[UUID, int]:
    rows = conn.execute(
        select(learning_slide_views.c.module_id, func.count().label("n"))
        .where(
            learning_slide_views.c.learner_id == learner_id,
            learning_slide_views.c.module_id.in_(module_ids),
        )
        .group_by(learning_slide_views.c.module_id)
    )
    return {row.module_id: row.n for row in rows}


def _results(conn: Connection, learner_id: str, module_ids: list[UUID]) -> dict[UUID, Row]:
    rows = conn.execute(
        select(learning_module_progress).where(
            learning_module_progress.c.learner_id == learner_id,
            learning_module_progress.c.module_id.in_(module_ids),
        )
    )
    return {row.module_id: row for row in rows}


def _module_progress(
    module: Row, viewed: int, result: Row | None, pass_mark_percent: int
) -> dict[str, Any]:
    slides_complete = module.page_count is not None and viewed >= module.page_count
    completed_at = result.completed_at if result else None
    started = viewed > 0 or (result is not None and result.attempts > 0)
    status = "completed" if completed_at else "in_progress" if started else "not_started"
    return {
        "module_id": str(module.id),
        "position": module.position,
        "title": module.title,
        "status": status,
        "slides_viewed": viewed,
        "slide_count": module.page_count,
        "slides_complete": slides_complete,
        "test": {
            "test_id": str(module.test_id),
            "pass_mark_percent": pass_mark_percent,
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
    viewed, results = _slides_viewed(conn, learner_id, ids), _results(conn, learner_id, ids)
    return [
        _module_progress(m, viewed.get(m.id, 0), results.get(m.id), pass_mark_percent)
        for m in modules
    ]


def course_progress(
    conn: Connection, learner_id: str, course_id: UUID, pass_mark_percent: int
) -> dict[str, Any]:
    modules = modules_progress(conn, learner_id, modules_of(conn, course_id), pass_mark_percent)
    completed = sum(1 for m in modules if m["status"] == "completed")
    return {
        "course_id": str(course_id),
        "learner_id": learner_id,
        "modules": modules,
        "final_test": None,  # final tests arrive with #103
        "modules_completed": completed,
        "modules_total": len(modules),
        "rule_complete": bool(modules) and completed == len(modules),
    }


def record_slide_view(
    conn: Connection, learner_id: str, module: Row, page: int, pass_mark_percent: int
) -> dict[str, Any]:
    """Idempotent: viewing a slide twice counts once."""
    conn.execute(
        pg_insert(learning_slide_views)
        .values(learner_id=learner_id, module_id=module.id, page=page)
        .on_conflict_do_nothing()
    )
    refresh_completion(conn, learner_id, module)
    return modules_progress(conn, learner_id, [module], pass_mark_percent)[0]


def refresh_completion(conn: Connection, learner_id: str, module: Row) -> None:
    """Stamp `completed_at` once every slide is viewed and the module test is passed."""
    viewed = _slides_viewed(conn, learner_id, [module.id]).get(module.id, 0)
    if module.page_count is None or viewed < module.page_count:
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
