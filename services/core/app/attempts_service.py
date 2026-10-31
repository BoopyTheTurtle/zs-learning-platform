"""Module tests: attempts, answers, and rule scoring (ADR-0015, LRN-06, LRN-09, LRN-11, LRN-12).

A module has one test, whose id is `learning_modules.test_id`. An attempt draws every approved
question of the module and fixes them: later edits, withdrawals, and new approvals do not change
an attempt already started, and each answer keeps the version it answered (CNT-05). A draft never
reaches a learner (CNT-03). A retry draws from the approved set as it stands then.

Scoring is by rule and happens at submit:
- single choice: right when the chosen option is the one correct option;
- multi select: all or nothing. Right only when the chosen set equals the correct set. A missing
  correct option or an extra wrong one makes the answer wrong; there is no partial credit;
- free text: with grader `ai` and the AI switched on, the gateway grades it and core stores the
  grade only if the quote checks out (`ai_grading`, #105); otherwise, and with grader `human`,
  the answer is stored and left `pending` for a human. An empty answer is wrong at once.
A question left out counts as wrong. The score is the share of right answers, in whole percent
with halves rounded up. While any answer is pending the attempt is `awaiting_review` and has no
score. The module test passes at the pass mark (default 80); retries are unlimited.
"""

import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, func, insert, select, text, update

from app import audit, course_progress
from app.ai_grading import AiGrade, FreeTextGrader, NoGrade
from app.course_tables import learning_modules
from app.courses_service import not_found, parse_uuid, require_module
from app.errors import DomainError
from app.identity import Principal
from app.models import users
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_grades,
    learning_questions,
    learning_test_attempts,
)
from app.questions_service import CHOICE, fields_of, unprocessable
from app.quiz_rules import percent
from app.routes_audit import ai_enabled


def localized(value: dict[str, Any], lang: str) -> str:
    return value.get(lang) or value["lv"]


# --- the test ------------------------------------------------------------------------------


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


def require_test_module(conn: Connection, principal: Principal, test_id: str) -> Row:
    """The module whose test this is, under the module's visibility."""
    uid = parse_uuid(test_id)
    module = (
        None
        if uid is None
        else conn.execute(select(learning_modules).where(learning_modules.c.test_id == uid)).first()
    )
    if module is None:
        raise not_found()
    return require_module(conn, principal, str(module.id))[0]


def module_test_json(conn: Connection, module: Row, pass_mark_percent: int) -> dict[str, Any]:
    return {
        "id": str(module.test_id),
        "course_id": str(module.course_id),
        "kind": "module",
        "module_id": str(module.id),
        "pass_mark_percent": pass_mark_percent,
        "max_attempts": None,
        "question_count": len(approved_questions(conn, module.id)),
    }


# --- an attempt ----------------------------------------------------------------------------


def _attempt_questions(conn: Connection, attempt_id: UUID) -> list[Row]:
    return list(
        conn.execute(
            select(learning_attempt_questions)
            .where(learning_attempt_questions.c.attempt_id == attempt_id)
            .order_by(learning_attempt_questions.c.position)
        )
    )


def attempt_json(
    conn: Connection, attempt: Row, module: Row, lang: str, pass_mark_percent: int
) -> dict[str, Any]:
    """The attempt as its learner sees it: no correct option and no explanation before submit."""
    body = {
        "id": str(attempt.id),
        "test_id": str(attempt.test_id),
        "kind": "module",
        "module_id": str(attempt.module_id),
        "number": attempt.number,
        "state": attempt.state,
        "started_at": attempt.started_at.isoformat(),
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "attempts_left": None,
        "questions": [
            {
                "id": str(q.question_id),
                "version": q.question_version,
                "type": q.snapshot["type"],
                "text": localized(q.snapshot["text"], lang),
                "options": [
                    {"id": o["id"], "text": localized(o["text"], lang)}
                    for o in q.snapshot["options"] or []
                ],
            }
            for q in _attempt_questions(conn, attempt.id)
        ],
    }
    if attempt.state == "submitted":
        body["result"] = result_json(conn, attempt, module, lang, pass_mark_percent)
    return body


def start_attempt(
    conn: Connection, learner_id: str, module: Row, pass_mark_percent: int
) -> tuple[Row, bool]:
    """The learner's open attempt (resumed, False) or a new one (True)."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"attempt:{learner_id}:{module.test_id}"},
    )
    attempts = learning_test_attempts
    scope = (attempts.c.learner_id == learner_id, attempts.c.test_id == module.test_id)
    open_attempt = conn.execute(select(attempts).where(*scope, attempts.c.state == "open")).first()
    if open_attempt is not None:
        return open_attempt, False
    questions = approved_questions(conn, module.id)
    if not questions:
        raise not_found()
    number = conn.execute(select(func.count()).select_from(attempts).where(*scope)).scalar() + 1
    attempt_id = uuid.uuid4()
    conn.execute(
        insert(attempts).values(
            id=attempt_id,
            test_id=module.test_id,
            module_id=module.id,
            learner_id=learner_id,
            number=number,
            pass_mark_percent=pass_mark_percent,
        )
    )
    conn.execute(
        insert(learning_attempt_questions),
        [
            {
                "attempt_id": attempt_id,
                "question_id": q.id,
                "position": position,
                "question_version": q.version,
                "snapshot": fields_of(q),
            }
            for position, q in enumerate(questions, start=1)
        ],
    )
    return conn.execute(select(attempts).where(attempts.c.id == attempt_id)).one(), True


def own_attempt(conn: Connection, learner_id: str, attempt_id: str, lock: bool = False) -> Row:
    """The caller's attempt. Another learner's looks the same as one that does not exist."""
    uid = parse_uuid(attempt_id)
    if uid is None:
        raise not_found()
    query = select(learning_test_attempts).where(
        learning_test_attempts.c.id == uid, learning_test_attempts.c.learner_id == learner_id
    )
    attempt = conn.execute(query.with_for_update() if lock else query).first()
    if attempt is None:
        raise not_found()
    return attempt


def module_of(conn: Connection, attempt: Row) -> Row:
    return conn.execute(
        select(learning_modules).where(learning_modules.c.id == attempt.module_id)
    ).one()


# --- submit --------------------------------------------------------------------------------


def _check_shape(question: Row, answer: dict[str, Any]) -> None:
    kind, snapshot = question.snapshot["type"], question.snapshot
    ids, text_value = answer.get("option_ids"), answer.get("text")
    if kind == "free_text":
        if ids is not None or text_value is None:
            raise unprocessable("a free-text answer is `text` and nothing else")
        return
    valid = {o["id"] for o in snapshot["options"]}
    if text_value is not None or ids is None or len(set(ids)) != len(ids) or not set(ids) <= valid:
        raise unprocessable("a choice answer is `option_ids` taken from the question's options")
    if not ids or (kind == "single" and len(ids) != 1):
        raise unprocessable("a single-choice answer names exactly one option")


def is_right(snapshot: dict[str, Any], chosen: list[str]) -> bool:
    """Single and multi alike: the chosen set must equal the correct set (all or nothing)."""
    correct = {o["id"] for o in snapshot["options"] if o["correct"]}
    return set(chosen) == correct


def _is_demo(conn: Connection, learner_id: str) -> bool:
    """A fake learner of the showcase. A missing user counts as real: fail safe (SEC-23)."""
    return bool(conn.execute(select(users.c.demo).where(users.c.id == learner_id)).scalar())


def _ai_grade_or_reason(
    conn: Connection,
    grader: FreeTextGrader,
    learner_id: str,
    snapshot: dict[str, Any],
    words: str,
) -> tuple[AiGrade | None, str | None]:
    """The AI's grade of a non-empty free-text answer, or why it waits for a human."""
    if snapshot["grader"] != "ai":
        return None, "grader_human"
    if not ai_enabled(conn):
        return None, "ai_off"
    outcome = grader.grade(snapshot, words, _is_demo(conn, learner_id))
    if isinstance(outcome, NoGrade):
        return None, outcome.reason
    return outcome, None


def _store_ai_grade(
    conn: Connection, learner_id: str, answer_id: UUID, q: Row, grade: AiGrade
) -> None:
    conn.execute(
        insert(learning_grades).values(
            id=uuid.uuid4(),
            answer_id=answer_id,
            verdict=grade.verdict,
            evaluated_by="ai",
            reason=grade.reason,
            quote=grade.quote,
            source_page=grade.page,
            points=grade.points,
            generation=grade.generation,
        )
    )
    audit.append(
        conn,
        "service:core",
        "grade.ai",
        f"answer/{answer_id}",
        {
            **grade.generation,
            "verdict": grade.verdict,
            "question_id": str(q.question_id),
            "question_version": q.question_version,
            "learner_id": learner_id,
        },
    )


def submit_attempt(
    conn: Connection,
    learner_id: str,
    attempt: Row,
    submitted: list[dict[str, Any]],
    grader: FreeTextGrader,
) -> None:
    """Check, score, and store the answers; update the module's progress. Nothing is stored
    when an answer is refused."""
    if attempt.state != "open":
        raise DomainError(409, "already_submitted", "the attempt was already submitted")
    questions = {q.question_id: q for q in _attempt_questions(conn, attempt.id)}
    given: dict[UUID, dict[str, Any]] = {}
    for answer in submitted:
        question_id = UUID(str(answer["question_id"]))
        if question_id not in questions:
            raise unprocessable("an answer names a question outside the attempt")
        if question_id in given:
            raise unprocessable("a question is answered twice")
        _check_shape(questions[question_id], answer)
        given[question_id] = answer

    correct = pending = 0
    for q in questions.values():
        answer = given.get(q.question_id, {})
        free = q.snapshot["type"] == "free_text"
        words = (answer.get("text") or "").strip()
        ai_grade, review_reason = (
            _ai_grade_or_reason(conn, grader, learner_id, q.snapshot, words)
            if free and words
            else (None, None)
        )
        waits = free and bool(words) and ai_grade is None  # waits for a human grade
        if ai_grade is not None:
            right = ai_grade.verdict == "correct"
        elif waits:
            right = None
        else:
            right = not free and is_right(q.snapshot, answer.get("option_ids", []))
        answer_id = uuid.uuid4()
        conn.execute(
            insert(learning_answers).values(
                id=answer_id,
                attempt_id=attempt.id,
                question_id=q.question_id,
                question_version=q.question_version,
                option_ids=None if free else answer.get("option_ids", []),
                answer_text=words if free else None,
                correct=right,
                grade_state="pending" if waits else "graded",
                review_reason=review_reason if waits else None,
            )
        )
        if waits:
            pending += 1
            continue
        correct += right
        if ai_grade is not None:
            _store_ai_grade(conn, learner_id, answer_id, q, ai_grade)
            continue
        conn.execute(
            insert(learning_grades).values(
                id=uuid.uuid4(),
                answer_id=answer_id,
                verdict="correct" if right else "incorrect",
                evaluated_by="rule",
            )
        )
    total = len(questions)
    score = None if pending else percent(correct, total)
    conn.execute(
        update(learning_test_attempts)
        .where(learning_test_attempts.c.id == attempt.id)
        .values(
            state="submitted",
            submitted_at=func.now(),
            status="awaiting_review" if pending else "final",
            total=total,
            correct=correct,
            score_percent=score,
            passed=None if pending else score >= attempt.pass_mark_percent,
        )
    )
    course_progress.record_test_result(conn, learner_id, module_of(conn, attempt))


# --- the result ----------------------------------------------------------------------------


def _grade_json(grade: Row) -> dict[str, Any]:
    body = {
        "id": str(grade.id),
        "answer_id": str(grade.answer_id),
        "verdict": grade.verdict,
        "score": 1 if grade.verdict == "correct" else 0,
        "evaluated_by": grade.evaluated_by,
        "graded_at": grade.graded_at.isoformat(),
        "current": grade.current,
        "supersedes": str(grade.supersedes) if grade.supersedes else None,
    }
    if grade.evaluated_by == "ai":
        body |= {
            "label": "ai_evaluated",
            "reason": grade.reason,
            "quote": grade.quote,
            "source_page": grade.source_page,
            "generation": grade.generation,
        }
    if grade.evaluated_by == "human":
        body |= {"graded_by": grade.graded_by, "comment": grade.comment}
    return body


def review_state(answer: Row, snapshot: dict[str, Any]) -> dict[str, Any]:
    """Where the answer stands with the instructors (#106). `awaiting_human`: no grade yet, and
    the stored reason says why (one stored before reasons were kept reads from the grader).
    `requested`: the learner asked for a human to review an AI grade. `resolved`: a human graded
    it. `none`: nobody asked."""
    if answer.grade_state == "pending":
        reason = answer.review_reason or (
            "grader_human" if snapshot["grader"] == "human" else "ai_off"
        )
        return {"state": "awaiting_human", "reason": reason}
    if answer.review_resolved_at is not None:
        return {
            "state": "resolved",
            "reason": answer.review_reason
            or ("learner_request" if answer.review_requested_at else None),
        }
    if answer.review_requested_at is not None:
        return {"state": "requested", "reason": "learner_request"}
    return {"state": "none", "reason": None}


def graded_answer_json(
    answer: Row, snap: dict[str, Any], grades: list[Row], lang: str
) -> dict[str, Any]:
    """One answer with its grades, as the learner sees it after the test (`GradedAnswer`)."""
    history = [_grade_json(g) for g in grades]
    current = next((g for g in reversed(history) if g["current"]), None)
    item: dict[str, Any] = {
        "answer_id": str(answer.id),
        "question_id": str(answer.question_id),
        "question_version": answer.question_version,
        "type": snap["type"],
        "answer": (
            {"option_ids": answer.option_ids}
            if snap["type"] in CHOICE
            else {"text": answer.answer_text or ""}
        ),
        "correct": answer.correct,
        "explanation": localized(snap["explanation"], lang),
        "source": snap["source"],
        "grade": current,
        "grade_history": history,
        "review": review_state(answer, snap),
    }
    if snap["type"] in CHOICE:
        item["correct_option_ids"] = [o["id"] for o in snap["options"] if o["correct"]]
    return item


def result_json(
    conn: Connection, attempt: Row, module: Row, lang: str, pass_mark_percent: int
) -> dict[str, Any]:
    answers = {
        a.question_id: a
        for a in conn.execute(
            select(learning_answers).where(learning_answers.c.attempt_id == attempt.id)
        )
    }
    grades: dict[UUID, list[Row]] = {}
    for grade in conn.execute(
        select(learning_grades)
        .where(learning_grades.c.answer_id.in_([a.id for a in answers.values()]))
        .order_by(learning_grades.c.graded_at, learning_grades.c.id)
    ):
        grades.setdefault(grade.answer_id, []).append(grade)

    graded, critical_missed = [], 0
    for q in _attempt_questions(conn, attempt.id):
        answer = answers[q.question_id]
        critical_missed += bool(q.snapshot["critical"]) and answer.correct is False
        graded.append(graded_answer_json(answer, q.snapshot, grades.get(answer.id, []), lang))
    pending = sum(1 for a in answers.values() if a.grade_state == "pending")
    return {
        "attempt_id": str(attempt.id),
        "test_id": str(attempt.test_id),
        "kind": "module",
        "number": attempt.number,
        "status": attempt.status,
        "total": attempt.total,
        "correct": attempt.correct,
        "score_percent": attempt.score_percent,
        "pass_mark_percent": attempt.pass_mark_percent,
        "passed": attempt.passed,
        "pending_answers": pending,
        "critical_missed": critical_missed,
        "answers": graded,
        "module_progress": course_progress.modules_progress(
            conn, attempt.learner_id, [module], pass_mark_percent
        )[0],
    }
