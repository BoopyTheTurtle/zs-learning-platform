"""Confirmed examples: an instructor's decision on a written answer, kept for the AI grader
(PRN-08, LRN-14, SEC-23, #235).

When an instructor grades an answer the AI graded, or one the AI left pending, core keeps the
answer and the decision as an example of that question, unless the instructor said "do not
reuse". The grader's prompt then carries up to five examples of the question, newest first
(`ai_grading`). An example informs the grader and decides nothing.

Rules:
- An answer has at most one example: a later human grade of the same answer replaces it.
- An example belongs to the expected points it judged. It holds a copy of them, the grader gets
  only the examples whose points equal the points of the question as the attempt drew it, and an
  edit that changes the text, the order, the number, or a weight of the points deletes the
  question's examples.
- An example from a demo account is `public`; one from a real learner is `restricted`
  (`ai_grading.classification_for`). It names the instructor and never the learner.
- Storing and deleting an example each write an audit event, never with the answer text.
"""

import uuid
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, delete, insert, select

from app import audit
from app.ai_grading import Example, classification_for
from app.question_tables import learning_grade_examples
from app.scoring import point_weight

MAX_PROMPT_EXAMPLES = 5
# Why an answer waits when the AI was to grade it and did not: such an answer, graded by an
# instructor, teaches the grader as an overridden AI grade does.
LEFT_BY_AI = ("ai_off", "ai_unverified")


def points_key(expected_points: list[dict[str, Any]] | None) -> list[tuple[str, str, int]]:
    """The expected points as an example must match them: text, order, number, and weight."""
    return [
        (point.get("lv") or "", point.get("en") or "", point_weight(point))
        for point in expected_points or []
    ]


def _of_question(conn: Connection, question_id: UUID) -> list[Row]:
    e = learning_grade_examples
    return list(
        conn.execute(
            select(e)
            .where(e.c.question_id == question_id)
            .order_by(e.c.created_at.desc(), e.c.id.desc())
        )
    )


def for_grading(conn: Connection, question_id: UUID, snapshot: dict[str, Any]) -> list[Example]:
    """The newest examples of the question that judged the points this attempt drew."""
    wanted = points_key(snapshot.get("expected_points"))
    fitting = [
        row for row in _of_question(conn, question_id) if points_key(row.expected_points) == wanted
    ]
    return [
        Example(row.id, row.answer_text, list(row.points), row.classification)
        for row in fitting[:MAX_PROMPT_EXAMPLES]
    ]


def listed(conn: Connection, question_id: UUID, limit: int) -> list[Row]:
    return _of_question(conn, question_id)[:limit]


def _delete(conn: Connection, actor: str, example: Row, reason: str) -> None:
    conn.execute(delete(learning_grade_examples).where(learning_grade_examples.c.id == example.id))
    audit.append(
        conn,
        actor,
        "grade.example_delete",
        f"example/{example.id}",
        {
            "question_id": str(example.question_id),
            "question_version": example.question_version,
            "grade_id": str(example.grade_id),
            "reason": reason,
        },
    )


def remember(
    conn: Connection,
    instructor_id: str,
    answer: Row,
    snapshot: dict[str, Any],
    *,
    grade_id: UUID,
    points: list[bool],
    score: Decimal,
    verdict: str,
    demo: bool,
    eligible: bool,
    reuse: bool,
) -> None:
    """After a human grade of `answer`: replace the answer's example, or store none.

    `eligible` says the AI graded the answer or left it pending. The caller holds the lock on
    the answer, so two grades of one answer cannot both store an example."""
    e = learning_grade_examples
    earlier = conn.execute(select(e).where(e.c.answer_id == answer.id)).first()
    keep = eligible and reuse
    if earlier is not None:
        _delete(conn, instructor_id, earlier, "replaced" if keep else "not_reused")
    if not keep:
        return
    example_id = uuid.uuid4()
    classification = classification_for(demo)
    conn.execute(
        insert(e).values(
            id=example_id,
            question_id=answer.question_id,
            question_version=answer.question_version,
            answer_id=answer.id,
            answer_text=answer.answer_text or "",
            expected_points=snapshot.get("expected_points") or [],
            points=points,
            score=score,
            verdict=verdict,
            classification=classification,
            graded_by=instructor_id,
            grade_id=grade_id,
        )
    )
    audit.append(
        conn,
        instructor_id,
        "grade.example",
        f"example/{example_id}",
        {
            "question_id": str(answer.question_id),
            "question_version": answer.question_version,
            "grade_id": str(grade_id),
            "classification": classification,
            "verdict": verdict,
            "score": float(score),
        },
    )


def delete_one(conn: Connection, actor: str, question_id: UUID, example_id: UUID) -> bool:
    """The content owner removes one example of the question. False when there is none."""
    e = learning_grade_examples
    example = conn.execute(
        select(e).where(e.c.id == example_id, e.c.question_id == question_id).with_for_update()
    ).first()
    if example is None:
        return False
    _delete(conn, actor, example, "content_owner")
    return True


def drop_if_points_changed(
    conn: Connection,
    actor: str,
    question_id: UUID,
    before: list[dict[str, Any]] | None,
    after: list[dict[str, Any]] | None,
) -> None:
    """An edit changed the question: its examples stay only while the expected points do."""
    if points_key(before) == points_key(after):
        return
    for example in _of_question(conn, question_id):
        _delete(conn, actor, example, "expected_points_changed")
