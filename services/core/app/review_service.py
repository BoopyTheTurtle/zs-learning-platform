"""Human review of grades: a learner asks, an instructor decides (PRN-08, LRN-14, LRN-13, #106).

An AI grade is a suggestion the learner can contest. The learner asks for review of an AI-graded
answer; the answer joins the queue of the instructors of the learner's groups, beside answers no
grade exists for yet (the question's grader is `human`, the AI is off, or its quote did not check
out). An instructor of the learner's group grades any answer as a human. That grade becomes the
current one, replaces the earlier one in the attempt's score and in module progress, and the
earlier grades stay in the history. A module the learner already passed stays passed. The AI never
writes a human grade: the only route to one needs the instructor role and has no field that could
name another grader.

A human grade of a written answer may judge each expected point (#233): the score is the covered
weight over the total weight. A plain verdict means every point or none.

A human grade of an answer the AI graded or left pending becomes a confirmed example of the
question, unless the instructor said "do not reuse" (`grade_examples`, #235). A content owner
lists and deletes the examples of a question.
"""

import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, and_, exists, func, insert, or_, select, update

from app import audit, grade_examples, xapi
from app.attempts_service import (
    graded_answer_json,
    is_practice,
    number,
    point_judgements,
    rescore,
)
from app.course_tables import learning_courses, learning_modules
from app.courses_service import not_found, parse_uuid
from app.errors import DomainError
from app.identity import Principal
from app.models import memberships, users
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_grades,
    learning_questions,
    learning_test_attempts,
)
from app.questions_service import question_json, unprocessable
from app.scoring import FULL, all_or_none, point_score
from app.visibility import shared_group_ids


def _load(conn: Connection, answer_id: str | UUID) -> tuple[Row, Row, dict[str, Any]]:
    """The answer (locked for update), its attempt, and the question as the attempt drew it."""
    uid = answer_id if isinstance(answer_id, UUID) else parse_uuid(answer_id)
    answer = (
        None
        if uid is None
        else conn.execute(
            select(learning_answers).where(learning_answers.c.id == uid).with_for_update()
        ).first()
    )
    if answer is None:
        raise not_found()
    attempt = conn.execute(
        select(learning_test_attempts).where(learning_test_attempts.c.id == answer.attempt_id)
    ).one()
    snapshot = conn.execute(
        select(learning_attempt_questions.c.snapshot).where(
            learning_attempt_questions.c.attempt_id == answer.attempt_id,
            learning_attempt_questions.c.question_id == answer.question_id,
        )
    ).scalar_one()
    return answer, attempt, snapshot


def _grades(conn: Connection, answer_id: UUID) -> list[Row]:
    return list(
        conn.execute(
            select(learning_grades)
            .where(learning_grades.c.answer_id == answer_id)
            .order_by(learning_grades.c.graded_at, learning_grades.c.id)
        )
    )


def _current(grades: list[Row]) -> Row | None:
    return next((g for g in reversed(grades) if g.current), None)


def _reload(conn: Connection, answer_id: UUID) -> Row:
    return conn.execute(select(learning_answers).where(learning_answers.c.id == answer_id)).one()


# --- the learner asks ----------------------------------------------------------------------


def request_review(
    conn: Connection, learner_id: str, answer_id: str, note: str | None, lang: str
) -> dict[str, Any]:
    """File the request, once per answer. `note` says what the learner thinks is wrong with the
    correction; it is stored with the answer and named, not quoted, in the audit event."""
    answer, attempt, snapshot = _load(conn, answer_id)
    note = (note or "").strip() or None
    if attempt.learner_id != learner_id:
        raise not_found()  # another learner's answer does not exist for this caller
    grades = _grades(conn, answer.id)
    current = _current(grades)
    if current is None or current.evaluated_by != "ai":
        raise DomainError(409, "not_ai_graded", "only an AI-evaluated grade can be sent to review")
    if answer.review_requested_at is not None:
        raise DomainError(409, "already_requested", "a human review of this grade was requested")
    conn.execute(
        update(learning_answers)
        .where(learning_answers.c.id == answer.id)
        .values(review_requested_at=func.now(), review_note=note)
    )
    audit.append(
        conn,
        learner_id,
        "review.request",
        f"answer/{answer.id}",
        {
            "question_id": str(answer.question_id),
            "question_version": answer.question_version,
            "grade_id": str(current.id),
            "with_note": note is not None,
        },
    )
    return graded_answer_json(_reload(conn, answer.id), snapshot, grades, lang)


# --- the instructor's queue ----------------------------------------------------------------


def review_queue(
    conn: Connection,
    instructor: Principal,
    state: str,
    group_id: str | None,
    module_id: UUID | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Answers of the learners the caller instructs, oldest request first (SEC-19)."""
    a, t = learning_answers, learning_test_attempts
    inst, lrn = memberships.alias("inst"), memberships.alias("lrn")
    shared = [
        inst.c.user_id == instructor.sub,
        inst.c.member_role == "instructor",
        lrn.c.user_id == t.c.learner_id,
        lrn.c.member_role == "learner",
    ]
    if group_id is not None:
        shared.append(inst.c.group_id == group_id)
    is_open = or_(
        a.c.grade_state == "pending",
        and_(a.c.review_requested_at.is_not(None), a.c.review_resolved_at.is_(None)),
    )
    query = (
        select(a.c.id)
        .join(t, t.c.id == a.c.attempt_id)
        .where(
            exists(
                select(1)
                .select_from(inst.join(lrn, lrn.c.group_id == inst.c.group_id))
                .where(*shared)
            ),
            is_open if state == "open" else a.c.review_resolved_at.is_not(None),
        )
        .order_by(func.coalesce(a.c.review_requested_at, a.c.created_at), a.c.id)
        .limit(limit)
    )
    if module_id is not None:  # the question's module, so a final test's answers match too
        of_module = select(learning_questions.c.id).where(
            learning_questions.c.module_id == module_id
        )
        query = query.where(a.c.question_id.in_(of_module))
    return [_item(conn, instructor, answer_id) for answer_id in conn.execute(query).scalars()]


def _item(conn: Connection, instructor: Principal, answer_id: UUID) -> dict[str, Any]:
    answer, attempt, snapshot = _load(conn, answer_id)
    question = conn.execute(
        select(learning_questions).where(learning_questions.c.id == answer.question_id)
    ).one()
    # The question's module: a final-test attempt has none of its own.
    module = conn.execute(
        select(learning_modules).where(learning_modules.c.id == question.module_id)
    ).one()
    course = conn.execute(
        select(learning_courses).where(learning_courses.c.id == module.course_id)
    ).one()
    shown = graded_answer_json(answer, snapshot, _grades(conn, answer.id), "lv")
    # The question as the learner met it: today's record, overlaid with the attempt's snapshot.
    asked = {
        **question_json(conn, question),
        **{k: v for k, v in snapshot.items() if v is not None},
    }
    asked["version"] = answer.question_version
    return {
        "answer_id": shown["answer_id"],
        "review": shown["review"],
        "learner_id": attempt.learner_id,
        "group_id": min(shared_group_ids(conn, instructor.sub, attempt.learner_id)),
        "course": {"id": str(course.id), "title": course.title},
        "module": {"id": str(module.id), "title": module.title},
        "question": asked,
        "answer": shown["answer"],
        "grade": shown["grade"],
        "grade_history": shown["grade_history"],
        "requested_at": (answer.review_requested_at or answer.created_at).isoformat(),
        "resolved_at": answer.review_resolved_at.isoformat() if answer.review_resolved_at else None,
    }


# --- the instructor decides ----------------------------------------------------------------


def grade_as_human(
    conn: Connection,
    instructor: Principal,
    answer_id: str,
    verdict: str | None,
    points: list[bool] | None,
    comment: str | None,
    lang: str,
    reuse: bool = True,
) -> dict[str, Any]:
    """`verdict`, `points`, or both; the request schema checked that they agree. `points` judge
    a written answer per expected point of the version the learner answered. `reuse` false
    keeps the decision out of the question's confirmed examples."""
    answer, attempt, snapshot = _load(conn, answer_id)
    if not shared_group_ids(conn, instructor.sub, attempt.learner_id):
        raise not_found()  # an instructor of another group sees no such answer
    expected = snapshot.get("expected_points") or []
    if snapshot["type"] != "free_text":
        if points is not None:
            raise unprocessable("only a written answer is judged per expected point")
        score = all_or_none(verdict == "correct")
    else:
        if points is None:  # a plain right or wrong: every point, or none
            points = [verdict == "correct"] * len(expected)
        if len(points) != len(expected):
            raise unprocessable("`points` holds one judgement per expected point")
        score = point_score(expected, points)
    verdict = "correct" if score == FULL else "incorrect"
    grades = _grades(conn, answer.id)
    current = _current(grades)
    in_queue = answer.grade_state == "pending" or (
        answer.review_requested_at is not None and answer.review_resolved_at is None
    )
    if current is not None:
        conn.execute(
            update(learning_grades).where(learning_grades.c.id == current.id).values(current=False)
        )
    grade_id = uuid.uuid4()
    conn.execute(
        insert(learning_grades).values(
            id=grade_id,
            answer_id=answer.id,
            verdict=verdict,
            score=score,
            points=points,
            reuse=reuse,
            evaluated_by="human",
            graded_by=instructor.sub,
            comment=(comment or "").strip() or None,
            supersedes=current.id if current else None,
        )
    )
    values: dict[str, Any] = {"correct": score == FULL, "score": score, "grade_state": "graded"}
    if in_queue:
        values["review_resolved_at"] = func.now()
    conn.execute(
        update(learning_answers).where(learning_answers.c.id == answer.id).values(**values)
    )
    rescore(conn, attempt)
    if not is_practice(attempt):
        xapi.grade_recorded(
            conn, attempt, answer.id, score, "human", overridden=current is not None
        )
    if snapshot["type"] == "free_text":
        # The AI graded this answer, or was to grade it and left it to a human.
        met_ai = any(g.evaluated_by == "ai" for g in grades) or (
            answer.review_reason in grade_examples.LEFT_BY_AI
        )
        demo = conn.execute(select(users.c.demo).where(users.c.id == attempt.learner_id)).scalar()
        grade_examples.remember(
            conn,
            instructor.sub,
            answer,
            snapshot,
            grade_id=grade_id,
            points=points,
            score=score,
            verdict=verdict,
            demo=bool(demo),  # a missing user counts as real: fail safe (SEC-23)
            eligible=met_ai,
            reuse=reuse,
        )
    audit.append(
        conn,
        instructor.sub,
        "grade.human",
        f"answer/{answer.id}",
        {
            "from": current.verdict if current else None,
            "to": verdict,
            "score_from": float(current.score) if current else None,
            "score_to": float(score),
            "question_id": str(answer.question_id),
            "question_version": answer.question_version,
            "learner_id": attempt.learner_id,
        },
    )
    return graded_answer_json(_reload(conn, answer.id), snapshot, _grades(conn, answer.id), lang)


# --- confirmed examples: the content owner reads and removes them (#235) -------------------------


def _example_json(example: Row, lang: str) -> dict[str, Any]:
    """`GradeExample`: the decision and the instructor, never the learner (SEC-19)."""
    judged = {"expected_points": example.expected_points}
    return {
        "id": str(example.id),
        "question_id": str(example.question_id),
        "question_version": example.question_version,
        "answer_text": example.answer_text,
        "points": point_judgements(judged, example.points, lang),
        "score": number(example.score),
        "verdict": example.verdict,
        "classification": example.classification,
        "graded_by": example.graded_by,
        "grade_id": str(example.grade_id),
        "created_at": example.created_at.isoformat(),
    }


def _question_id(conn: Connection, question_id: str) -> UUID:
    """The id of a question that exists; 404 otherwise. A content owner reads every question."""
    uid = parse_uuid(question_id)
    found = (
        uid is not None
        and conn.execute(
            select(learning_questions.c.id).where(learning_questions.c.id == uid)
        ).first()
    )
    if not found:
        raise not_found()
    return uid


def list_examples(
    conn: Connection, question_id: str, limit: int, lang: str
) -> list[dict[str, Any]]:
    """The confirmed examples of a question, newest first."""
    uid = _question_id(conn, question_id)
    return [_example_json(row, lang) for row in grade_examples.listed(conn, uid, limit)]


def delete_example(conn: Connection, owner: Principal, question_id: str, example_id: str) -> None:
    """Remove one example, so the grader no longer sees it. The grade it came from and the
    learner's score stay."""
    uid, example_uid = _question_id(conn, question_id), parse_uuid(example_id)
    if example_uid is None or not grade_examples.delete_one(conn, owner.sub, uid, example_uid):
        raise not_found()
