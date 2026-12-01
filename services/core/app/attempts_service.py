"""Test attempts, answers, and rule scoring (ADR-0015, LRN-06, LRN-09, LRN-11, LRN-12).

A module has one test, whose id is `learning_modules.test_id`; a course may have a final test
(`tests_service`, #109). An attempt at a module test draws every approved question of the module;
an attempt at a final test draws what its composition says. The attempt fixes its questions and
its pass mark: later edits, withdrawals, new approvals, and changed settings do not change an
attempt already started, and each answer keeps the version it answered (CNT-05). A draft never
reaches a learner (CNT-03). A retry draws from the approved set as it stands then.

Scoring is by rule and happens at submit:
- single choice: right when the chosen option is the one correct option;
- multi select: all or nothing. Right only when the chosen set equals the correct set. A missing
  correct option or an extra wrong one makes the answer wrong; there is no partial credit;
- free text: with grader `ai` and the AI switched on, the gateway grades it after the answers
  are stored and core keeps the grade only if the quote checks out (`ai_grading`, #105, #178);
  otherwise, and with grader `human`, the answer stays `pending` for a human. An empty answer
  is wrong at once.
An answer scores from 0 to 1 (`app.scoring`, #233): a choice answer 1 or 0, a written answer the
weight of its covered expected points over the total weight. `correct` is true only at score 1,
so a partly right answer counts as a miss wherever right and wrong are counted. A question left
out scores 0. The attempt's score is the sum of its answers' scores; its percent is that sum
over the number of questions, whole, with halves rounded up. While any answer is pending the
attempt is `awaiting_review` and has no score. A test passes at its pass mark (default 80).
Retries are unlimited unless the test has `max_attempts`; a final test has 2 by default and
opens when every module is complete.
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, Row, func, insert, select, text, update

from app import audit, course_progress, grade_examples, lti_grades, tests_service, xapi
from app.ai_grading import AiGrade, FreeTextGrader, NoGrade
from app.course_tables import learning_modules
from app.courses_service import not_found, parse_uuid
from app.errors import DomainError
from app.models import users
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_grades,
    learning_test_attempts,
)
from app.questions_service import CHOICE, fields_of, unprocessable
from app.routes_audit import ai_enabled
from app.scoring import FULL, all_or_none, percent, point_score
from app.tests_service import CourseTest


def localized(value: dict[str, Any], lang: str) -> str:
    return value.get(lang) or value["lv"]


# --- an attempt ----------------------------------------------------------------------------


def _attempt_questions(conn: Connection, attempt_id: UUID) -> list[Row]:
    return list(
        conn.execute(
            select(learning_attempt_questions)
            .where(learning_attempt_questions.c.attempt_id == attempt_id)
            .order_by(learning_attempt_questions.c.position)
        )
    )


def _used(conn: Connection, learner_id: str, test_id: UUID) -> int:
    """The attempts the learner has started at the test, the open one included."""
    attempts = learning_test_attempts
    return conn.execute(
        select(func.count())
        .select_from(attempts)
        .where(attempts.c.learner_id == learner_id, attempts.c.test_id == test_id)
    ).scalar()


# Hint step 3, the approved explanation: an answer given after it is assisted (#227).
EXPLANATION_HINT = 3


def is_practice(attempt: Row) -> bool:
    """A practice attempt (#225): outside graded tests, it names its course and no test."""
    return attempt.practice_course_id is not None


def practice_level_of(snapshot: dict[str, Any]) -> int:
    """The level practice counts a question at: one with no level counts as level 1."""
    return snapshot.get("level") or 1


def _question_json(q: Row, lang: str, practice: bool, answer_max_chars: int) -> dict[str, Any]:
    body = {
        "id": str(q.question_id),
        "version": q.question_version,
        "type": q.snapshot["type"],
        "text": localized(q.snapshot["text"], lang),
        "options": [
            {"id": o["id"], "text": localized(o["text"], lang)} for o in q.snapshot["options"] or []
        ],
        "answer_max_chars": answer_max_chars if q.snapshot["type"] == "free_text" else None,
    }
    if practice:
        body |= {"reason": q.reason, "level": practice_level_of(q.snapshot)}
    return body


def attempt_json(
    conn: Connection, attempt: Row, lang: str, default_pass_mark: int, answer_max_chars: int
) -> dict[str, Any]:
    """The attempt as its learner sees it: no correct option, no explanation, and no expected
    point before submit. `answer_max_chars` is the configured limit of a written answer. A
    practice attempt also shows the feedback of the questions answered so far."""
    practice = is_practice(attempt)
    test = None if practice else tests_service.find_test(conn, attempt.test_id)
    limit = None if practice else test.max_attempts
    body = {
        "id": str(attempt.id),
        "test_id": None if practice else str(attempt.test_id),
        "kind": "practice" if practice else test.kind,
        "module_id": str(attempt.module_id) if attempt.module_id else None,
        "course_id": str(attempt.practice_course_id if practice else test.course_id),
        "number": attempt.number,
        "state": attempt.state,
        "started_at": attempt.started_at.isoformat(),
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "attempts_left": (
            None if limit is None else max(0, limit - _used(conn, attempt.learner_id, test.id))
        ),
        "questions": [
            _question_json(q, lang, practice, answer_max_chars)
            for q in _attempt_questions(conn, attempt.id)
        ],
    }
    if practice:
        body["practice_answers"] = practice_answers_json(conn, attempt, lang)
    if attempt.state == "submitted":
        body["result"] = result_json(conn, attempt, lang, default_pass_mark)
    return body


def start_attempt(
    conn: Connection, learner_id: str, test: CourseTest, default_pass_mark: int
) -> tuple[Row, bool]:
    """The learner's open attempt (resumed, False) or a new one (True).

    A new attempt takes the test's pass mark as it stands now and keeps it. The attempt limit
    holds here, on the server; a final test also waits for every module to be complete (LRN-09).
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"attempt:{learner_id}:{test.id}"},
    )
    attempts = learning_test_attempts
    scope = (attempts.c.learner_id == learner_id, attempts.c.test_id == test.id)
    open_attempt = conn.execute(select(attempts).where(*scope, attempts.c.state == "open")).first()
    if open_attempt is not None:
        return open_attempt, False
    if test.final is not None and not course_progress.modules_complete(
        conn, learner_id, test.course_id
    ):
        raise DomainError(
            409, "modules_incomplete", "the final test opens when every module is complete"
        )
    used = _used(conn, learner_id, test.id)
    if test.max_attempts is not None and used >= test.max_attempts:
        raise DomainError(409, "attempts_exhausted", "no attempt is left at this test")
    questions = tests_service.draw(conn, test)
    if not questions:
        raise not_found()
    attempt_id = uuid.uuid4()
    conn.execute(
        insert(attempts).values(
            id=attempt_id,
            test_id=test.id,
            module_id=test.module.id if test.module is not None else None,
            final_test_id=test.final.id if test.final is not None else None,
            learner_id=learner_id,
            number=used + 1,
            pass_mark_percent=test.pass_mark(default_pass_mark),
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


def record_result(conn: Connection, attempt: Row) -> None:
    """A module test's result moves the module's progress. A final test has no progress row:
    its state is read from its attempts. A practice attempt moves nothing (LRN-09)."""
    if attempt.module_id is not None and not is_practice(attempt):
        course_progress.record_test_result(conn, attempt.learner_id, module_of(conn, attempt))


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


@dataclass(frozen=True)
class _Waiting:
    """A stored free-text answer the AI is about to grade."""

    answer_id: UUID
    question: Row
    words: str


def _review_reason(conn: Connection, snapshot: dict[str, Any]) -> tuple[str, bool]:
    """Why a non-empty free-text answer waits, and whether the AI is to grade it. One the AI
    will grade waits as `ai_off` until its grade is stored: if the model never answers, that
    is the truth."""
    if snapshot["grader"] != "ai":
        return "grader_human", False
    return "ai_off", ai_enabled(conn)


def _store_answers(
    conn: Connection, learner_id: str, attempt_id: str, submitted: list[dict[str, Any]]
) -> tuple[Row, list[_Waiting], bool]:
    """Phase one of submit: check and store every answer, grade by rule, score the attempt.
    Returns the attempt, the answers the AI is to grade, and whether the learner is a demo
    account. Nothing is stored when an answer is refused.

    A practice attempt closes here too (#225): the answers given one at a time stand, a second
    answer to one of them is refused, and a question left without an answer stores nothing."""
    attempt = own_attempt(conn, learner_id, attempt_id, lock=True)
    if attempt.state != "open":
        raise DomainError(409, "already_submitted", "the attempt was already submitted")
    questions = {q.question_id: q for q in _attempt_questions(conn, attempt.id)}
    answered = _answered_ids(conn, attempt.id) if is_practice(attempt) else set()
    given: dict[UUID, dict[str, Any]] = {}
    for answer in submitted:
        question_id = UUID(str(answer["question_id"]))
        if question_id not in questions:
            raise unprocessable("an answer names a question outside the attempt")
        if question_id in given:
            raise unprocessable("a question is answered twice")
        if question_id in answered:
            raise already_answered()
        _check_shape(questions[question_id], answer)
        given[question_id] = answer

    waiting: list[_Waiting] = []
    for q in questions.values():
        if is_practice(attempt) and q.question_id not in given:
            continue
        one = _store_answer(conn, attempt, q, given.get(q.question_id, {}))
        if one is not None:
            waiting.append(one)
    _close(conn, attempt)
    return attempt, waiting, _is_demo(conn, learner_id)


def _store_answer(
    conn: Connection, attempt: Row, q: Row, answer: dict[str, Any]
) -> _Waiting | None:
    """Store one checked answer and grade it by rule. Returns it when the AI is to grade it."""
    free = q.snapshot["type"] == "free_text"
    words = (answer.get("text") or "").strip()
    waits = free and bool(words)  # waits for the AI's grade or a human's
    right = None if waits else not free and is_right(q.snapshot, answer.get("option_ids", []))
    review_reason, for_ai = _review_reason(conn, q.snapshot) if waits else (None, False)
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
            score=None if waits else all_or_none(right),
            grade_state="pending" if waits else "graded",
            review_reason=review_reason,
        )
    )
    if not waits:
        conn.execute(
            insert(learning_grades).values(
                id=uuid.uuid4(),
                answer_id=answer_id,
                verdict="correct" if right else "incorrect",
                score=all_or_none(right),
                evaluated_by="rule",
            )
        )
    return _Waiting(answer_id, q, words) if for_ai else None


def _close(conn: Connection, attempt: Row) -> None:
    """The attempt becomes `submitted` and gets its score."""
    conn.execute(
        update(learning_test_attempts)
        .where(learning_test_attempts.c.id == attempt.id)
        .values(state="submitted", submitted_at=func.now())
    )
    rescore(conn, attempt)
    if not is_practice(attempt):
        scored = conn.execute(
            select(
                learning_test_attempts.c.status,
                learning_test_attempts.c.score_percent,
                learning_test_attempts.c.passed,
            ).where(learning_test_attempts.c.id == attempt.id)
        ).one()
        xapi.attempt_submitted(conn, attempt, scored)  # the record store follows (#263)


def _answered_ids(conn: Connection, attempt_id: UUID) -> set[UUID]:
    return set(
        conn.execute(
            select(learning_answers.c.question_id).where(
                learning_answers.c.attempt_id == attempt_id
            )
        ).scalars()
    )


def already_answered() -> DomainError:
    return DomainError(409, "already_answered", "the question already has an answer")


def _store_practice_answer(
    conn: Connection, learner_id: str, attempt_id: str, answer: dict[str, Any]
) -> tuple[Row, _Waiting | None, bool]:
    """Phase one of a practice answer: check it, store it, grade it by rule, and close the
    attempt when it answers the last question. Nothing is stored when the answer is refused."""
    attempt = own_attempt(conn, learner_id, attempt_id, lock=True)
    if not is_practice(attempt):
        raise DomainError(409, "not_practice", "a graded test gives feedback only after submit")
    if attempt.state != "open":
        raise DomainError(409, "already_submitted", "the attempt was already submitted")
    questions = {q.question_id: q for q in _attempt_questions(conn, attempt.id)}
    question_id = UUID(str(answer["question_id"]))
    if question_id not in questions:
        raise unprocessable("an answer names a question outside the attempt")
    answered = _answered_ids(conn, attempt.id)
    if question_id in answered:
        raise already_answered()
    _check_shape(questions[question_id], answer)
    waiting = _store_answer(conn, attempt, questions[question_id], answer)
    if len(answered) + 1 == len(questions):
        _close(conn, attempt)
    return attempt, waiting, _is_demo(conn, learner_id)


def answer_practice(
    engine: Engine, learner_id: str, attempt_id: str, answer: dict[str, Any], grader: FreeTextGrader
) -> None:
    """One practice answer, in the phases of submit (#225, #178): a short transaction stores
    and rule-grades it, the model grades a free-text answer with no connection held, and a
    short transaction stores that grade. The answer follows its grader as in a test."""
    with engine.begin() as conn:
        attempt, waiting, demo = _store_practice_answer(conn, learner_id, attempt_id, answer)
    if waiting is not None:
        outcome = _ai_outcome(engine, grader, waiting, demo)
        with engine.begin() as conn:
            _store_outcome(conn, attempt, waiting, outcome)


def _ai_outcome(
    engine: Engine, grader: FreeTextGrader, waiting: _Waiting, demo: bool
) -> AiGrade | NoGrade:
    """Phase two of submit for one answer: read the question's confirmed examples in a short
    transaction (#235), then ask the model with no connection held (#178)."""
    q = waiting.question
    with engine.begin() as conn:
        examples = grade_examples.for_grading(conn, q.question_id, q.snapshot)
    return grader.grade(q.snapshot, waiting.words, demo, examples)


def _store_outcome(
    conn: Connection, attempt: Row, waiting: _Waiting, outcome: AiGrade | NoGrade
) -> None:
    """Phase three of submit, once per AI-gradable answer: store the AI's grade with its audit
    event and rescore the attempt, or note why the answer goes to a human. A human grade
    stored while the model worked stands, and so does the AI switch turned off meanwhile: the
    AI's late result is discarded."""
    answer = conn.execute(
        select(learning_answers).where(learning_answers.c.id == waiting.answer_id).with_for_update()
    ).first()
    if answer is None or answer.grade_state != "pending":
        return
    if isinstance(outcome, AiGrade) and not ai_enabled(conn):
        outcome = NoGrade("ai_off")
    if isinstance(outcome, NoGrade):
        conn.execute(
            update(learning_answers)
            .where(learning_answers.c.id == answer.id)
            .values(review_reason=outcome.reason)
        )
        return
    q = waiting.question
    # The model judges the points; core weighs them. The verdict is `correct` only at score 1.
    score = point_score(q.snapshot["expected_points"], outcome.points)
    verdict = "correct" if score == FULL else "incorrect"
    conn.execute(
        insert(learning_grades).values(
            id=uuid.uuid4(),
            answer_id=answer.id,
            verdict=verdict,
            score=score,
            evaluated_by="ai",
            reason=outcome.reason,
            quote=outcome.quote,
            source_page=outcome.page,
            points=outcome.points,
            generation=outcome.generation,
        )
    )
    conn.execute(
        update(learning_answers)
        .where(learning_answers.c.id == answer.id)
        .values(correct=score == FULL, score=score, grade_state="graded", review_reason=None)
    )
    # The attempt before the audit log, as a human grade takes them: one lock order for both.
    rescore(conn, attempt)
    if not is_practice(attempt):
        xapi.grade_recorded(conn, attempt, answer.id, score, "ai", overridden=False)
    audit.append(
        conn,
        "service:core",
        "grade.ai",
        f"answer/{answer.id}",
        {
            **outcome.generation,
            "verdict": verdict,
            "score": float(score),
            "example_ids": list(outcome.example_ids),
            "question_id": str(q.question_id),
            "question_version": q.question_version,
            "learner_id": attempt.learner_id,
        },
    )


def submit_attempt(
    engine: Engine,
    learner_id: str,
    attempt_id: str,
    submitted: list[dict[str, Any]],
    grader: FreeTextGrader,
) -> None:
    """Submit in three phases, so a slow model holds no transaction and no lock (#178).

    One short transaction stores every answer, grades by rule, and scores the attempt. The
    model then grades the free-text answers with no connection held. One short transaction per
    AI grade stores it with its audit event and rescores the attempt. If the grader fails in
    between, the attempt stays submitted and the answer waits for a human."""
    with engine.begin() as conn:
        attempt, waiting, demo = _store_answers(conn, learner_id, attempt_id, submitted)
    for one in waiting:
        outcome = _ai_outcome(engine, grader, one, demo)
        with engine.begin() as conn:
            _store_outcome(conn, attempt, one, outcome)


def rescore(conn: Connection, attempt: Row) -> None:
    """The one step that scores a submitted attempt (#177): sum its answers' scores, set the
    score, the percent, the pass state, and the status, then recompute the module's progress
    (LRN-09). `correct` counts the answers at full score. While an answer is pending the
    attempt is `awaiting_review` and has no score. Submit and every later grade run it, so an
    attempt has one way to become final.

    A practice attempt (#225) counts its answered questions only, has no pass state, and moves
    no progress; a grade that arrives while it is still open scores nothing yet."""
    a = learning_answers
    counts = conn.execute(
        select(
            func.count().label("total"),
            func.count().filter(a.c.correct.is_(True)).label("correct"),
            func.count().filter(a.c.grade_state == "pending").label("pending"),
            func.coalesce(func.sum(a.c.score), 0).label("score"),
        ).where(a.c.attempt_id == attempt.id)
    ).one()
    if is_practice(attempt):
        known = not counts.pending and counts.total > 0
        conn.execute(
            update(learning_test_attempts)
            .where(
                learning_test_attempts.c.id == attempt.id,
                learning_test_attempts.c.state == "submitted",
            )
            .values(
                status="awaiting_review" if counts.pending else "final",
                total=counts.total,
                correct=counts.correct,
                score=None if counts.pending else counts.score,
                score_percent=percent(counts.score, counts.total) if known else None,
                passed=None,
            )
        )
        return
    score = None if counts.pending else percent(counts.score, counts.total)
    conn.execute(
        update(learning_test_attempts)
        .where(learning_test_attempts.c.id == attempt.id)
        .values(
            status="awaiting_review" if counts.pending else "final",
            total=counts.total,
            correct=counts.correct,
            score=None if counts.pending else counts.score,
            score_percent=score,
            passed=None if counts.pending else score >= attempt.pass_mark_percent,
        )
    )
    record_result(conn, attempt)
    lti_grades.queue_for_attempt(conn, attempt)  # the platform's gradebook follows (#260)


# --- the result ----------------------------------------------------------------------------


def point_judgements(
    snap: dict[str, Any], covered: list[bool] | None, lang: str
) -> list[dict[str, Any]]:
    """`PointJudgement` per expected point of the question as the attempt drew it, in order. It
    shows the expected points, so it goes out only with a result, after submit (PRN-08)."""
    return [
        {"text": localized(point, lang), "covered": bool(hit), "weight": point.get("weight", 1)}
        for point, hit in zip(snap.get("expected_points") or [], covered or [], strict=False)
    ]


def number(value: Decimal | None) -> float | None:
    """A stored score as the contract's JSON number."""
    return None if value is None else float(value)


def _grade_json(grade: Row, snap: dict[str, Any], lang: str) -> dict[str, Any]:
    body = {
        "id": str(grade.id),
        "answer_id": str(grade.answer_id),
        "verdict": grade.verdict,
        "score": number(grade.score),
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
            "points": point_judgements(snap, grade.points, lang),
            "generation": grade.generation,
        }
    if grade.evaluated_by == "human":
        body |= {
            "graded_by": grade.graded_by,
            "comment": grade.comment,
            "reuse": grade.reuse is not False,
            # The instructor's judgement per point; empty for a choice answer.
            "points": point_judgements(snap, grade.points, lang),
        }
    return body


def review_state(answer: Row, snapshot: dict[str, Any]) -> dict[str, Any]:
    """Where the answer stands with the instructors (#106). `awaiting_human`: no grade yet, and
    the stored reason says why (one stored before reasons were kept reads from the grader).
    `requested`: the learner asked for a human to review an AI grade. `resolved`: a human graded
    it. `none`: nobody asked. A state the learner asked for carries `note`, the learner's words
    or null (#234); every reader of this state is the learner or an instructor of the group."""
    state = _review_state(answer, snapshot)
    if answer.review_requested_at is not None:
        state["note"] = answer.review_note
    return state


def _review_state(answer: Row, snapshot: dict[str, Any]) -> dict[str, Any]:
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
    answer: Row,
    snap: dict[str, Any],
    grades: list[Row],
    lang: str,
    hints_used: list[int] | None = None,
) -> dict[str, Any]:
    """One answer with its grades, as the learner sees it after the test (`GradedAnswer`).
    `hints_used` holds the hint steps taken before a practice answer (#227); step 3 makes the
    answer assisted. Outside practice there is none."""
    steps = sorted(hints_used or [])
    history = [_grade_json(g, snap, lang) for g in grades]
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
        "score": number(answer.score),
        "hints_used": steps,
        "assisted": EXPLANATION_HINT in steps,
        "explanation": localized(snap["explanation"], lang),
        "source": snap["source"],
        "grade": current,
        "grade_history": history,
        "review": review_state(answer, snap),
    }
    if snap["type"] in CHOICE:
        item["correct_option_ids"] = [o["id"] for o in snap["options"] if o["correct"]]
    return item


def _grades_by_answer(conn: Connection, answer_ids: list[UUID]) -> dict[UUID, list[Row]]:
    grades: dict[UUID, list[Row]] = {}
    for grade in conn.execute(
        select(learning_grades)
        .where(learning_grades.c.answer_id.in_(answer_ids))
        .order_by(learning_grades.c.graded_at, learning_grades.c.id)
    ):
        grades.setdefault(grade.answer_id, []).append(grade)
    return grades


def practice_answers_json(conn: Connection, attempt: Row, lang: str) -> list[dict[str, Any]]:
    """The feedback of the practice questions answered so far, in the order answered."""
    questions = {q.question_id: q for q in _attempt_questions(conn, attempt.id)}
    answers = list(
        conn.execute(select(learning_answers).where(learning_answers.c.attempt_id == attempt.id))
    )
    answers.sort(key=lambda a: (a.created_at, questions[a.question_id].position))
    grades = _grades_by_answer(conn, [a.id for a in answers])
    return [
        graded_answer_json(
            a,
            questions[a.question_id].snapshot,
            grades.get(a.id, []),
            lang,
            questions[a.question_id].hints_used,
        )
        for a in answers
    ]


def practice_feedback_json(
    conn: Connection, attempt: Row, question_id: UUID, lang: str
) -> dict[str, Any]:
    """`PracticeFeedback` without the level: the answer just given, and where the attempt
    stands."""
    given = practice_answers_json(conn, attempt, lang)
    total = len(_attempt_questions(conn, attempt.id))
    return {
        "answer": next(a for a in given if a["question_id"] == str(question_id)),
        "state": attempt.state,
        "remaining": total - len(given),
    }


def result_json(
    conn: Connection, attempt: Row, lang: str, default_pass_mark: int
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

    practice = is_practice(attempt)
    graded, critical_missed = [], 0
    for q in _attempt_questions(conn, attempt.id):
        if practice and q.question_id not in answers:
            continue  # a practice question left without an answer counts nowhere
        answer = answers[q.question_id]
        critical_missed += bool(q.snapshot["critical"]) and answer.correct is False
        graded.append(
            graded_answer_json(answer, q.snapshot, grades.get(answer.id, []), lang, q.hints_used)
        )
    pending = sum(1 for a in answers.values() if a.grade_state == "pending")
    body = {
        "attempt_id": str(attempt.id),
        "test_id": None if practice else str(attempt.test_id),
        "kind": "practice" if practice else "module" if attempt.module_id else "final",
        "number": attempt.number,
        "status": attempt.status,
        "total": attempt.total,
        "correct": attempt.correct,
        "score": number(attempt.score),
        "score_percent": attempt.score_percent,
        "pass_mark_percent": attempt.pass_mark_percent,
        "passed": attempt.passed,
        "pending_answers": pending,
        "critical_missed": critical_missed,
        "answers": graded,
    }
    if attempt.module_id is not None and not practice:
        body["module_progress"] = course_progress.modules_progress(
            conn, attempt.learner_id, [module_of(conn, attempt)], default_pass_mark
        )[0]
    return body
