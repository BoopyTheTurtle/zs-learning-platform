"""Tests and their settings: pass mark, attempt limit, and the final test (LRN-09, CNT-03, #109).

Every module has one test, whose id is `learning_modules.test_id`. Its pass mark and attempt
limit sit on the module row; without a stored value the pass mark is the setting's default and
attempts are unlimited. A course may have one final test, a row of `learning_final_tests`, which
an instructor or an administrator composes:
- `pick`: a fixed list of approved questions from the course's modules;
- `random_per_module`: N approved questions drawn from each listed module on every attempt; a
  module with fewer approved questions contributes all of them.

A test serves approved questions only (CNT-03). A picked question that is a draft at the moment
is skipped and listed in `unavailable_question_ids`. A change of settings applies to attempts
started afterwards: an attempt fixes its pass mark and its questions when it starts.
"""

import random
import uuid
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Connection, Row, delete, func, insert, select, update

from app import audit
from app.course_tables import learning_courses, learning_modules
from app.courses_service import (
    final_test_of,
    module_pass_mark,
    modules_of,
    not_found,
    parse_uuid,
    require_course,
)
from app.errors import DomainError
from app.identity import Principal
from app.question_tables import learning_final_tests, learning_questions, learning_test_attempts
from app.questions_service import unprocessable


@dataclass(frozen=True)
class CourseTest:
    """A module test (`module` is set) or a final test (`final` is set)."""

    course_id: UUID
    module: Row | None = None
    final: Row | None = None

    @property
    def id(self) -> UUID:
        return self.module.test_id if self.module is not None else self.final.id

    @property
    def kind(self) -> str:
        return "module" if self.module is not None else "final"

    @property
    def max_attempts(self) -> int | None:
        """Null is unlimited."""
        return self.module.test_max_attempts if self.module is not None else self.final.max_attempts

    def pass_mark(self, default_percent: int) -> int:
        if self.module is not None:
            return module_pass_mark(self.module, default_percent)
        return self.final.pass_mark_percent


def module_test(module: Row) -> CourseTest:
    return CourseTest(module.course_id, module=module)


def find_test(conn: Connection, test_id: UUID) -> CourseTest | None:
    module = conn.execute(
        select(learning_modules).where(learning_modules.c.test_id == test_id)
    ).first()
    if module is not None:
        return module_test(module)
    final = conn.execute(
        select(learning_final_tests).where(learning_final_tests.c.id == test_id)
    ).first()
    return None if final is None else CourseTest(final.course_id, final=final)


def require_test(conn: Connection, principal: Principal, test_id: str) -> CourseTest:
    """The test, under its course's visibility."""
    uid = parse_uuid(test_id)
    test = None if uid is None else find_test(conn, uid)
    if test is None:
        raise not_found()
    require_course(conn, principal, str(test.course_id))
    return test


# --- the questions a test serves -----------------------------------------------------------


def approved_questions(conn: Connection, module_id: UUID) -> list[Row]:
    return list(
        conn.execute(
            select(learning_questions)
            .where(
                learning_questions.c.module_id == module_id,
                learning_questions.c.status == "approved",
            )
            .order_by(learning_questions.c.created_at, learning_questions.c.id)
        )
    )


def _picked(conn: Connection, final: Row) -> tuple[list[Row], list[str]]:
    """The picked questions that are approved now, in the picked order, and the ids of the rest."""
    ids = [UUID(i) for i in final.composition["question_ids"]]
    approved = {
        q.id: q
        for q in conn.execute(
            select(learning_questions).where(
                learning_questions.c.id.in_(ids), learning_questions.c.status == "approved"
            )
        )
    }
    return [approved[i] for i in ids if i in approved], [str(i) for i in ids if i not in approved]


def _pools(conn: Connection, final: Row) -> list[tuple[int, list[Row]]]:
    """Per listed module: how many to draw, and the module's approved questions."""
    return [
        (entry["count"], approved_questions(conn, UUID(entry["module_id"])))
        for entry in final.composition["per_module"]
    ]


def draw(conn: Connection, test: CourseTest) -> list[Row]:
    """The questions of a new attempt: approved ones only (CNT-03)."""
    if test.module is not None:
        return approved_questions(conn, test.module.id)
    if test.final.composition["mode"] == "pick":
        return _picked(conn, test.final)[0]
    drawn: list[Row] = []
    for count, pool in _pools(conn, test.final):
        drawn += random.sample(pool, min(count, len(pool)))
    return drawn


def test_json(conn: Connection, test: CourseTest, default_pass_mark: int) -> dict[str, Any]:
    body = {
        "id": str(test.id),
        "course_id": str(test.course_id),
        "kind": test.kind,
        "module_id": str(test.module.id) if test.module is not None else None,
        "pass_mark_percent": test.pass_mark(default_pass_mark),
        "max_attempts": test.max_attempts,
    }
    if test.module is not None:
        return body | {"question_count": len(approved_questions(conn, test.module.id))}
    body["composition"] = test.final.composition
    if test.final.composition["mode"] == "pick":
        available, unavailable = _picked(conn, test.final)
        return body | {"question_count": len(available), "unavailable_question_ids": unavailable}
    return body | {"question_count": sum(len(pool) for _, pool in _pools(conn, test.final))}


# --- composing the final test --------------------------------------------------------------


def _checked_composition(
    conn: Connection, course_id: UUID, composition: dict[str, Any]
) -> dict[str, Any]:
    """The composition as stored. Only the field of its mode is kept."""
    module_ids = [m.id for m in modules_of(conn, course_id)]
    if composition["mode"] == "pick":
        ids = composition.get("question_ids") or []
        if not ids:
            raise unprocessable("mode pick lists at least one question in `question_ids`")
        if len(set(ids)) != len(ids):
            raise unprocessable("a question is picked twice")
        approved = set(
            conn.execute(
                select(learning_questions.c.id).where(
                    learning_questions.c.id.in_(ids),
                    learning_questions.c.module_id.in_(module_ids),
                    learning_questions.c.status == "approved",
                )
            ).scalars()
        )
        if approved != set(ids):
            raise unprocessable("pick approved questions from this course's modules")
        return {"mode": "pick", "question_ids": [str(i) for i in ids]}
    entries = composition.get("per_module") or []
    if not entries:
        raise unprocessable("mode random_per_module lists at least one module in `per_module`")
    listed = [entry["module_id"] for entry in entries]
    if len(set(listed)) != len(listed):
        raise unprocessable("a module is listed twice")
    if not set(listed) <= set(module_ids):
        raise unprocessable("list modules of this course")
    return {
        "mode": "random_per_module",
        "per_module": [{"module_id": str(e["module_id"]), "count": e["count"]} for e in entries],
    }


def create_final_test(
    conn: Connection, principal: Principal, course: Row, fields: dict[str, Any]
) -> CourseTest:
    # One composer at a time per course, so two calls cannot both find no final test.
    conn.execute(
        select(learning_courses.c.id).where(learning_courses.c.id == course.id).with_for_update()
    )
    if final_test_of(conn, course.id) is not None:
        raise DomainError(409, "final_test_exists", "the course already has a final test")
    composition = _checked_composition(conn, course.id, fields["composition"])
    test_id = uuid.uuid4()
    conn.execute(
        insert(learning_final_tests).values(
            id=test_id,
            course_id=course.id,
            pass_mark_percent=fields["pass_mark_percent"],
            max_attempts=fields["max_attempts"],
            composition=composition,
            created_by=principal.sub,
        )
    )
    audit.append(
        conn,
        principal.sub,
        "test.create",
        f"test/{test_id}",
        {
            "kind": "final",
            "course": str(course.id),
            "pass_mark_percent": fields["pass_mark_percent"],
            "max_attempts": fields["max_attempts"],
            "mode": composition["mode"],
        },
    )
    return find_test(conn, test_id)


def edit_test(
    conn: Connection, principal: Principal, test: CourseTest, fields: dict[str, Any]
) -> CourseTest:
    """Apply the fields a PATCH set. Attempts already started keep what they started with."""
    if test.module is not None and "instructor" not in principal.roles:
        raise HTTPException(status_code=403, detail="role not permitted")  # administrators
    if test.module is not None and "composition" in fields:
        raise unprocessable("a module test has no composition")
    for required in ("pass_mark_percent", "composition"):
        if fields.get(required, "") is None:
            raise unprocessable(f"{required} cannot be null")
    changed = {k: fields[k] for k in ("pass_mark_percent", "max_attempts") if k in fields}
    if test.module is not None:
        values = {f"test_{k}": v for k, v in changed.items()}
        if values:
            conn.execute(
                update(learning_modules)
                .where(learning_modules.c.id == test.module.id)
                .values(**values)
            )
    else:
        values = dict(changed)
        if "composition" in fields:
            values["composition"] = _checked_composition(
                conn, test.course_id, fields["composition"]
            )
        if values:
            conn.execute(
                update(learning_final_tests)
                .where(learning_final_tests.c.id == test.final.id)
                .values(**values, updated_at=func.now())
            )
    if values:
        detail = {"kind": test.kind, "course": str(test.course_id), **changed}
        if "composition" in values:
            detail["mode"] = values["composition"]["mode"]
        audit.append(conn, principal.sub, "test.update", f"test/{test.id}", detail)
    return find_test(conn, test.id)


def delete_test(conn: Connection, principal: Principal, test: CourseTest) -> None:
    if test.module is not None:
        raise DomainError(409, "module_test", "a module test cannot be deleted")
    # Lock the test so an attempt cannot start between the check and the delete.
    conn.execute(
        select(learning_final_tests.c.id)
        .where(learning_final_tests.c.id == test.final.id)
        .with_for_update()
    )
    attempted = conn.execute(
        select(learning_test_attempts.c.id)
        .where(learning_test_attempts.c.final_test_id == test.final.id)
        .limit(1)
    ).first()
    if attempted is not None:
        raise DomainError(409, "has_attempts", "a learner has attempted this test")
    conn.execute(delete(learning_final_tests).where(learning_final_tests.c.id == test.final.id))
    audit.append(
        conn,
        principal.sub,
        "test.delete",
        f"test/{test.id}",
        {"kind": "final", "course": str(test.course_id)},
    )
