"""The lesson test loop: open an attempt, grade it, apply rules R1 and R2, track progress.

Routes call this module with a connection and a learner ID taken from the token, never from
the request. Every query on attempts, answers, and progress filters on that learner ID, so a
learner reads and writes only their own rows (SEC-19, ADR-0012).

Flow:
- `start_or_resume` opens the first attempt, or resumes the open one.
- `submit` grades against the question versions the attempt served (CNT-05), stores each answer
  with its versions, then applies R1 (pass: the next lesson opens) or R2 (fail: the missed part
  plus a retry attempt of new questions, already opened).
- `progress` lists every lesson with its status and the lesson to take next.
"""

import datetime as dt
import random
import uuid
from typing import Any

from sqlalchemy import Connection, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app import content_repo
from app import content_tables as T
from app.quiz_grading import AnswerError, is_correct, is_servable, parse_answer, public_question
from app.quiz_rules import Outcome, QuizRules, evaluate, percent
from app.quiz_selection import choose_first, choose_retry
from app.quiz_tables import lesson_progress as P
from app.quiz_tables import quiz_answers as A
from app.quiz_tables import quiz_attempts as Q

BLOCK_ORDER = ("key_point", "explanation", "steps", "picture", "common_mistake", "remember")


class QuizError(Exception):
    """A request the loop refuses. Routes turn it into an HTTP answer."""

    status = 400
    code: str | None = None

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFound(QuizError):
    status = 404


class Locked(QuizError):
    status = 409
    code = "lesson_locked"


class AlreadyPassed(QuizError):
    status = 409
    code = "already_passed"


class AlreadySubmitted(QuizError):
    status = 409


class BadAnswer(QuizError):
    status = 422


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _lock(conn: Connection, learner_id: str, lesson_id: str) -> None:
    """One writer per learner and lesson, so two taps never open two attempts."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"quiz:{learner_id}:{lesson_id}"},
    )


# --- lessons and progress --------------------------------------------------------------------


def _progress_rows(conn: Connection, learner_id: str) -> dict[str, dict[str, Any]]:
    rows = conn.execute(select(P).where(P.c.learner_id == learner_id)).mappings()
    return {r["lesson_id"]: dict(r) for r in rows}


def _is_locked(lessons: list[dict[str, Any]], progress: dict[str, dict], lesson_id: str) -> bool:
    """A lesson is locked until the lesson before it in its module is passed."""
    module = [x for x in lessons if x["module_id"] == _find(lessons, lesson_id)["module_id"]]
    index = next(i for i, x in enumerate(module) if x["id"] == lesson_id)
    if index == 0:
        return False
    before = progress.get(module[index - 1]["id"])
    return before is None or before["status"] != "passed"


def _find(lessons: list[dict[str, Any]], lesson_id: str) -> dict[str, Any]:
    return next(x for x in lessons if x["id"] == lesson_id)


def _progress_entry(
    lesson: dict[str, Any], row: dict[str, Any] | None, locked: bool, lang: str
) -> dict[str, Any]:
    return {
        "lesson_id": lesson["id"],
        "module_id": lesson["module_id"],
        "title": lesson["title"][lang],
        "status": row["status"] if row else "not_started",
        "locked": locked,
        "attempts": row["attempts"] if row else 0,
        "last_score_percent": row["last_score_percent"] if row else None,
        "passed_at": row["passed_at"].isoformat() if row and row["passed_at"] else None,
        "passed_lesson_version": row["passed_lesson_version"] if row else None,
    }


def progress(conn: Connection, learner_id: str, lang: str) -> dict[str, Any]:
    lessons = content_repo.served_lessons(conn)
    rows = _progress_rows(conn, learner_id)
    entries = [
        _progress_entry(x, rows.get(x["id"]), _is_locked(lessons, rows, x["id"]), lang)
        for x in lessons
    ]
    next_id = next(
        (e["lesson_id"] for e in entries if e["status"] != "passed" and not e["locked"]), None
    )
    return {"lessons": entries, "next_lesson_id": next_id}


def _next_lesson(lessons: list[dict[str, Any]], lesson_id: str, lang: str) -> dict | None:
    """The lesson after this one in its module, or None when this was the last."""
    module = [x for x in lessons if x["module_id"] == _find(lessons, lesson_id)["module_id"]]
    index = next(i for i, x in enumerate(module) if x["id"] == lesson_id)
    if index + 1 >= len(module):
        return None
    after = module[index + 1]
    return {"id": after["id"], "title": after["title"][lang]}


# --- opening attempts ------------------------------------------------------------------------


def _servable_pool(conn: Connection, lesson_id: str) -> list[dict[str, Any]]:
    return [q for q in content_repo.approved_questions(conn, lesson_id) if is_servable(q)]


def _open_attempt(
    conn: Connection,
    learner_id: str,
    lesson: dict[str, Any],
    rules: QuizRules,
    rng: random.Random,
    pool: list[dict[str, Any]],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    number = conn.execute(
        select(func.coalesce(func.max(Q.c.number), 0) + 1).where(
            Q.c.learner_id == learner_id, Q.c.lesson_id == lesson["id"]
        )
    ).scalar_one()
    if previous is None:
        chosen = choose_first(pool, rules.test_size, rng)
    else:
        seen = {
            r.question_id
            for r in conn.execute(
                select(A.c.question_id).where(
                    A.c.learner_id == learner_id, A.c.lesson_id == lesson["id"]
                )
            )
        }
        chosen = choose_retry(
            pool, seen, _wrong_questions(conn, previous["id"]), rules.retry_questions, rng
        ).questions
    attempt_id = uuid.uuid4()
    conn.execute(
        insert(Q).values(
            id=attempt_id,
            learner_id=learner_id,
            lesson_id=lesson["id"],
            lesson_version=lesson["version"],
            kind="first" if previous is None else "retry",
            number=number,
            rules=rules.record(),
            retry_of=previous["id"] if previous else None,
        )
    )
    conn.execute(
        insert(A),
        [
            {
                "attempt_id": attempt_id,
                "question_id": q["id"],
                "position": position,
                "learner_id": learner_id,
                "lesson_id": lesson["id"],
                "lesson_version": lesson["version"],
                "question_version": q["version"],
            }
            for position, q in enumerate(chosen, start=1)
        ],
    )
    conn.execute(
        pg_insert(P)
        .values(learner_id=learner_id, lesson_id=lesson["id"], status="in_progress")
        .on_conflict_do_nothing()
    )
    return dict(conn.execute(select(Q).where(Q.c.id == attempt_id)).mappings().one())


def start_or_resume(
    conn: Connection, learner_id: str, lesson_id: str, rules: QuizRules, rng: random.Random
) -> tuple[dict[str, Any], bool]:
    """The learner's open attempt at this lesson, and whether this call opened it."""
    _lock(conn, learner_id, lesson_id)
    lessons = content_repo.served_lessons(conn)
    lesson = next((x for x in lessons if x["id"] == lesson_id), None)
    if lesson is None:
        raise NotFound("lesson not found")
    open_attempt = (
        conn.execute(
            select(Q).where(
                Q.c.learner_id == learner_id,
                Q.c.lesson_id == lesson_id,
                Q.c.submitted_at.is_(None),
            )
        )
        .mappings()
        .first()
    )
    if open_attempt is not None:
        return dict(open_attempt), False
    rows = _progress_rows(conn, learner_id)
    if rows.get(lesson_id, {}).get("status") == "passed":
        raise AlreadyPassed("this lesson is passed")
    if _is_locked(lessons, rows, lesson_id):
        raise Locked("pass the previous lesson first")
    pool = _servable_pool(conn, lesson_id)
    if not pool:
        raise NotFound("this lesson has no test questions")
    last = (
        conn.execute(
            select(Q)
            .where(Q.c.learner_id == learner_id, Q.c.lesson_id == lesson_id)
            .order_by(Q.c.number.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )
    return _open_attempt(
        conn, learner_id, lesson, rules, rng, pool, dict(last) if last else None
    ), True


# --- reading attempts ------------------------------------------------------------------------


def find_attempt(conn: Connection, learner_id: str, attempt_id: uuid.UUID) -> dict[str, Any]:
    """The learner's own attempt. Someone else's looks exactly like one that does not exist."""
    row = (
        conn.execute(select(Q).where(Q.c.id == attempt_id, Q.c.learner_id == learner_id))
        .mappings()
        .first()
    )
    if row is None:
        raise NotFound("attempt not found")
    return dict(row)


def _answer_rows(conn: Connection, attempt_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = conn.execute(select(A).where(A.c.attempt_id == attempt_id).order_by(A.c.position))
    return [dict(r) for r in rows.mappings()]


def _served_questions(conn: Connection, answers: list[dict[str, Any]]) -> dict[tuple, dict]:
    """The question versions an attempt served, whatever the content says today."""
    refs = [(a["question_id"], a["question_version"]) for a in answers]
    return content_repo.questions_by_version(conn, refs)


def _wrong_questions(conn: Connection, attempt_id: uuid.UUID) -> list[dict[str, Any]]:
    answers = [a for a in _answer_rows(conn, attempt_id) if a["is_correct"] is False]
    served = _served_questions(conn, answers)
    return [served[(a["question_id"], a["question_version"])] for a in answers]


def _missed_part(conn: Connection, attempt_id: uuid.UUID, lang: str) -> dict[str, Any] | None:
    """The lesson blocks to read again: those the wrong questions test (rule R2)."""
    wrong = _wrong_questions(conn, attempt_id)
    if not wrong:
        return None
    attempt = conn.execute(select(Q.c.lesson_id).where(Q.c.id == attempt_id)).scalar_one()
    lesson = content_repo.get_lesson(conn, attempt, lang)
    if lesson is None:
        return None
    whole = any(not q["blocks"] for q in wrong)
    names = [b for b in BLOCK_ORDER if whole or any(b in q["blocks"] for q in wrong)]
    return {
        "lesson_id": lesson["id"],
        "lesson_version": lesson["version"],
        "whole_lesson": whole,
        "blocks": {name: lesson["blocks"][name] for name in names},
        "question_ids": [q["id"] for q in wrong],
    }


def _retry_summary(
    conn: Connection, retry: dict[str, Any], previous: dict[str, Any]
) -> dict[str, Any]:
    """How a retry was filled: its size, its new questions, and whether the pool ran short.

    The missed critical questions always come back. They count toward the size, never as new.
    """
    forced = {q["id"] for q in _wrong_questions(conn, previous["id"]) if q["critical"]}
    earlier = {
        r.question_id
        for r in conn.execute(
            select(A.c.question_id)
            .join(Q, Q.c.id == A.c.attempt_id)
            .where(
                Q.c.learner_id == retry["learner_id"],
                Q.c.lesson_id == retry["lesson_id"],
                Q.c.number < retry["number"],
            )
        )
    }
    ids = [a["question_id"] for a in _answer_rows(conn, retry["id"])]
    new = sum(i not in earlier for i in ids)
    reused = sum(i in earlier and i not in forced for i in ids)
    requested = max(retry["rules"]["retry_questions"], len(forced))
    return {
        "requested": requested,
        "new_questions": new,
        "pool_too_small": reused > 0 or len(ids) < requested,
    }


def attempt_payload(
    conn: Connection, attempt: dict[str, Any], lang: str, *, nested: bool = False
) -> dict[str, Any]:
    """An attempt for the learner. Questions never carry answers or explanations."""
    answers = _answer_rows(conn, attempt["id"])
    served = _served_questions(conn, answers)
    module_id = conn.execute(
        select(T.lessons.c.module_id).where(
            T.lessons.c.id == attempt["lesson_id"],
            T.lessons.c.version == attempt["lesson_version"],
        )
    ).scalar_one()
    payload: dict[str, Any] = {
        "id": str(attempt["id"]),
        "lesson_id": attempt["lesson_id"],
        "lesson_version": attempt["lesson_version"],
        "kind": attempt["kind"],
        "number": attempt["number"],
        "state": "open" if attempt["submitted_at"] is None else "submitted",
        "started_at": attempt["started_at"].isoformat(),
        "questions": [
            public_question(
                served[(a["question_id"], a["question_version"])],
                lang,
                module_id,
                seed=f"{attempt['id']}:{a['question_id']}",
            )
            for a in answers
        ],
    }
    if nested:
        return payload
    if attempt["retry_of"] is not None:
        # A reload in the middle of a retry still shows what to read again.
        payload["missed_part"] = _missed_part(conn, attempt["retry_of"], lang)
    if attempt["submitted_at"] is not None:
        payload["result"] = build_result(conn, attempt, lang)
    return payload


def build_result(conn: Connection, attempt: dict[str, Any], lang: str) -> dict[str, Any]:
    """Feedback and rule outcome of a submitted attempt (LRN-06, LRN-11)."""
    answers = _answer_rows(conn, attempt["id"])
    served = _served_questions(conn, answers)
    rules = attempt["rules"]
    feedback = []
    for a in answers:
        q = served[(a["question_id"], a["question_version"])]
        feedback.append(
            {
                "question_id": q["id"],
                "question_version": q["version"],
                "correct": bool(a["is_correct"]),
                "critical": q["critical"],
                "explanation": q["explanation"][lang],
                "source": q["source"],
                # Where to read about it: a later "explain this, with sources" action starts here.
                "lesson_id": attempt["lesson_id"],
                "blocks": q["blocks"],
            }
        )
    lessons = content_repo.served_lessons(conn)
    lesson = next((x for x in lessons if x["id"] == attempt["lesson_id"]), None)
    rows = _progress_rows(conn, attempt["learner_id"])
    entry_source = lesson or _lesson_version_row(conn, attempt)
    total = attempt["total_count"]
    result: dict[str, Any] = {
        "attempt_id": str(attempt["id"]),
        "lesson_id": attempt["lesson_id"],
        "lesson_version": attempt["lesson_version"],
        "kind": attempt["kind"],
        "number": attempt["number"],
        "correct": attempt["correct_count"],
        "total": total,
        "score_percent": percent(attempt["correct_count"], total),
        "pass_mark_percent": QuizRules.from_record(rules, 0).mark_for(attempt["kind"]),
        "critical_total": sum(f["critical"] for f in feedback),
        "critical_missed": attempt["critical_missed"],
        "passed": attempt["passed"],
        "rules": rules,
        "feedback": feedback,
        "progress": _progress_entry(
            entry_source,
            rows.get(attempt["lesson_id"]),
            _is_locked(lessons, rows, attempt["lesson_id"]) if lesson else False,
            lang,
        ),
    }
    if attempt["passed"]:
        if lesson is not None and (nxt := _next_lesson(lessons, lesson["id"], lang)):
            result["next_lesson"] = nxt
        return result
    result["missed_part"] = _missed_part(conn, attempt["id"], lang)
    retry = conn.execute(select(Q).where(Q.c.retry_of == attempt["id"])).mappings().first()
    if retry is not None:
        result["retry"] = {
            "attempt": attempt_payload(conn, dict(retry), lang, nested=True),
            **_retry_summary(conn, dict(retry), attempt),
        }
    return result


def _lesson_version_row(conn: Connection, attempt: dict[str, Any]) -> dict[str, Any]:
    """A lesson no longer served (retired after the attempt): fall back to the version row."""
    row = (
        conn.execute(
            select(
                T.lessons.c.id, T.lessons.c.version, T.lessons.c.module_id, T.lessons.c.title
            ).where(
                T.lessons.c.id == attempt["lesson_id"],
                T.lessons.c.version == attempt["lesson_version"],
            )
        )
        .mappings()
        .one()
    )
    return dict(row)


# --- submitting ------------------------------------------------------------------------------


def submit(
    conn: Connection,
    learner_id: str,
    attempt_id: uuid.UUID,
    submitted: dict[str, Any],
    rules: QuizRules,
    rng: random.Random,
    lang: str,
) -> dict[str, Any]:
    """Grade an open attempt, store every answer with its versions, apply R1 or R2."""
    attempt = find_attempt(conn, learner_id, attempt_id)
    _lock(conn, learner_id, attempt["lesson_id"])
    attempt = dict(
        conn.execute(select(Q).where(Q.c.id == attempt_id).with_for_update()).mappings().one()
    )
    if attempt["submitted_at"] is not None:
        raise AlreadySubmitted("this attempt was submitted already")

    answers = _answer_rows(conn, attempt_id)
    served = _served_questions(conn, answers)
    if unknown := sorted(set(submitted) - {a["question_id"] for a in answers}):
        raise BadAnswer(f"question {unknown[0]} is not part of this attempt")
    parsed: dict[str, dict[str, Any]] = {}
    for a in answers:
        raw = submitted.get(a["question_id"])
        if raw is None:
            continue  # left out: counts as wrong
        try:
            parsed[a["question_id"]] = parse_answer(
                served[(a["question_id"], a["question_version"])], raw
            )
        except AnswerError as exc:
            raise BadAnswer(f"{a['question_id']}: {exc}") from exc

    now = _now()
    outcomes = []
    for a in answers:
        question = served[(a["question_id"], a["question_version"])]
        given = parsed.get(a["question_id"])
        right = given is not None and is_correct(question, given)
        outcomes.append(Outcome(correct=right, critical=question["critical"]))
        conn.execute(
            update(A)
            .where(A.c.attempt_id == attempt_id, A.c.question_id == a["question_id"])
            .values(
                submitted_answer=given,
                is_correct=right,
                answered_at=now if given is not None else None,
            )
        )

    graded_with = QuizRules.from_record(attempt["rules"], rules.test_size)
    verdict = evaluate(outcomes, graded_with, attempt["kind"])
    conn.execute(
        update(Q)
        .where(Q.c.id == attempt_id)
        .values(
            submitted_at=now,
            correct_count=verdict.correct,
            total_count=verdict.total,
            critical_missed=verdict.critical_missed,
            passed=verdict.passed,
        )
    )
    entry = pg_insert(P).values(
        learner_id=learner_id,
        lesson_id=attempt["lesson_id"],
        status="passed" if verdict.passed else "in_progress",
        attempts=1,
        last_score_percent=verdict.score_percent,
        passed_at=now if verdict.passed else None,
        passed_lesson_version=attempt["lesson_version"] if verdict.passed else None,
    )
    conn.execute(
        entry.on_conflict_do_update(
            index_elements=[P.c.learner_id, P.c.lesson_id],
            set_={
                "status": entry.excluded.status,
                "attempts": P.c.attempts + 1,
                "last_score_percent": entry.excluded.last_score_percent,
                "passed_at": entry.excluded.passed_at,
                "passed_lesson_version": entry.excluded.passed_lesson_version,
                "updated_at": func.now(),
            },
        )
    )

    if not verdict.passed:  # R2: open the retry now, so the result can hand it over
        lessons = content_repo.served_lessons(conn)
        lesson = next((x for x in lessons if x["id"] == attempt["lesson_id"]), None)
        pool = _servable_pool(conn, attempt["lesson_id"]) if lesson else []
        if lesson is not None and pool:
            submitted_attempt = dict(
                conn.execute(select(Q).where(Q.c.id == attempt_id)).mappings().one()
            )
            _open_attempt(conn, learner_id, lesson, rules, rng, pool, submitted_attempt)

    done = dict(conn.execute(select(Q).where(Q.c.id == attempt_id)).mappings().one())
    return build_result(conn, done, lang)
