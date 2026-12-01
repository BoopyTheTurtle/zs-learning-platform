"""The tutor: a learner asks about an answer or a slide, and the conversation is kept (#229).

Who reads what (AST-03, SEC-19). Only the learner reads a conversation's text. Another learner's
conversation answers 404, like one that does not exist. An instructor, a content owner, an
administrator, and a service principal have no route to a turn. An instructor of a group reads
counts of questions per module, with no text and no learner ID.

Silence (PRN-07, AST-04). While the learner has an open module test or final test, in any course,
every question answers 409 `graded_attempt_open`. An open practice attempt does not silence the
tutor. The tutor writes no grade: it reads answers and writes only its own turns.

Retention. A conversation not asked in for `tutor_retention_days` days is deleted, with its turns,
the next time any learner asks. The audit log holds no text, so nothing there needs deleting.

Classification (SEC-23). Core calls no model. It sends knowledge the learner's own token and the
question; knowledge classes the learner's text restricted, sends it only to a local model (a demo
account in the hosted showcase excepted), and reports the `ai.answer` audit event. The subject
sent is the text of the test question and never an option or which one is correct.

The call to knowledge holds no database transaction: one short transaction plans the turn, knowledge
answers with none held, and one short transaction stores it.
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import Connection, Engine, Row, delete, func, insert, select, update

from app import courses_service
from app.answer_client import AnswerRateLimited, AnswerSource, AnswerSwitchedOff
from app.attempts_service import localized
from app.config import Settings
from app.course_schemas import Strict
from app.course_tables import (
    learning_course_groups,
    learning_courses,
    learning_modules,
)
from app.errors import DomainError
from app.identity import Principal
from app.knowledge_client import KnowledgeUnavailable
from app.models import groups, memberships, users
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_questions,
    learning_test_attempts,
)
from app.routes_audit import ai_enabled
from app.tutor_tables import tutor_conversations, tutor_turns
from app.visibility import acting_scope

ANSWER_FIELDS = ("status", "mode", "answer", "explanation", "citations", "refusal", "ai")


class TutorContext(Strict):
    answer_id: UUID | None = None
    module_id: UUID | None = None
    page: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _one_context(self) -> "TutorContext":
        if self.answer_id is not None and (self.module_id is not None or self.page is not None):
            raise ValueError("ask about an answer or about a slide, not both")
        if self.page is not None and self.module_id is None:
            raise ValueError("a page needs its module")
        return self


class TutorTurnWrite(Strict):
    question: str = Field(min_length=1, max_length=1000)
    context: TutorContext | None = None

    @model_validator(mode="after")
    def _not_blank(self) -> "TutorTurnWrite":
        if not self.question.strip():
            raise ValueError("the question is empty")
        return self


def not_found() -> HTTPException:
    return courses_service.not_found()


def _context_json(context: TutorContext | None) -> dict[str, Any] | None:
    if context is None:
        return None
    fields = context.model_dump(mode="json", exclude_none=True)
    return fields or None


# --- planning ------------------------------------------------------------------------------


@dataclass
class _Plan:
    learner_id: str
    conversation_id: UUID | None
    position: int
    question: str
    context: dict[str, Any] | None
    module_id: UUID | None
    request: dict[str, Any]


def _purge(conn: Connection, days: int) -> None:
    cutoff = func.now() - dt.timedelta(days=days)
    conn.execute(delete(tutor_conversations).where(tutor_conversations.c.updated_at < cutoff))


def _graded_attempt_open(conn: Connection, learner_id: str) -> bool:
    attempts = learning_test_attempts
    return (
        conn.execute(
            select(attempts.c.id)
            .where(
                attempts.c.learner_id == learner_id,
                attempts.c.state == "open",
                attempts.c.practice_course_id.is_(None),
            )
            .limit(1)
        ).first()
        is not None
    )


def own_conversation(conn: Connection, learner_id: str, conversation_id: str) -> Row:
    """The caller's conversation. Another learner's looks the same as one that does not exist."""
    uid = courses_service.parse_uuid(conversation_id)
    if uid is None:
        raise not_found()
    row = conn.execute(
        select(tutor_conversations).where(
            tutor_conversations.c.id == uid, tutor_conversations.c.learner_id == learner_id
        )
    ).first()
    if row is None:
        raise not_found()
    return row


def _last_turn(conn: Connection, conversation_id: UUID) -> Row | None:
    return conn.execute(
        select(tutor_turns)
        .where(tutor_turns.c.conversation_id == conversation_id)
        .order_by(tutor_turns.c.position.desc())
        .limit(1)
    ).first()


def _about_answer(
    conn: Connection, learner_id: str, answer_id: UUID, lang: str
) -> tuple[dict[str, Any], UUID | None]:
    """The scope and subject of a question about one of the caller's own answers, and the module
    it counts for. Another learner's answer is 404."""
    row = conn.execute(
        select(
            learning_answers.c.question_id,
            learning_test_attempts.c.module_id.label("attempt_module"),
            learning_attempt_questions.c.snapshot,
            learning_questions.c.module_id.label("question_module"),
        )
        .join(learning_test_attempts, learning_test_attempts.c.id == learning_answers.c.attempt_id)
        .join(
            learning_attempt_questions,
            (learning_attempt_questions.c.attempt_id == learning_answers.c.attempt_id)
            & (learning_attempt_questions.c.question_id == learning_answers.c.question_id),
        )
        .outerjoin(learning_questions, learning_questions.c.id == learning_answers.c.question_id)
        .where(
            learning_answers.c.id == answer_id, learning_test_attempts.c.learner_id == learner_id
        )
    ).first()
    if row is None:
        raise not_found()
    snapshot, source = row.snapshot, row.snapshot["source"]
    request = {
        "subject": localized(snapshot["text"], lang),
        "scope": {"document_id": source["document_id"], "page": source["page"]},
    }
    return request, row.question_module or row.attempt_module


def _about_slide(
    conn: Connection, principal: Principal, module_id: UUID, page: int | None
) -> tuple[dict[str, Any], UUID]:
    module, _ = courses_service.require_module(conn, principal, str(module_id))
    if page is not None and module.page_count is not None and page > module.page_count:
        raise DomainError(422, "page_out_of_range", "the module has no such page")
    scope: dict[str, Any] = {"document_id": str(module.document_id)}
    if page is not None:
        scope["page"] = page
    return {"scope": scope}, module.id


def _resolve(
    conn: Connection,
    principal: Principal,
    learner_id: str,
    context: dict[str, Any] | None,
    lang: str,
) -> tuple[dict[str, Any], UUID | None]:
    """The request fields and the module for a stored or given context."""
    if context is None:
        return {}, None
    if "answer_id" in context:
        return _about_answer(conn, learner_id, UUID(context["answer_id"]), lang)
    return _about_slide(conn, principal, UUID(context["module_id"]), context.get("page"))


def _plan(
    conn: Connection,
    principal: Principal,
    conversation_id: str | None,
    body: TutorTurnWrite,
    lang: str,
    settings: Settings,
) -> _Plan:
    learner_id = acting_scope(conn, principal).learner_id
    _purge(conn, settings.tutor_retention_days)
    conversation = None
    previous = None
    if conversation_id is not None:
        conversation = own_conversation(conn, learner_id, conversation_id)
        previous = _last_turn(conn, conversation.id)
    if _graded_attempt_open(conn, learner_id):
        raise DomainError(409, "graded_attempt_open", "no tutor while a graded test is open")
    if not ai_enabled(conn):
        raise DomainError(503, "ai_disabled", "the AI switch is off")

    context = _context_json(body.context)
    if context is not None:
        fields, module_id = _resolve(conn, principal, learner_id, context, lang)
    elif previous is not None and previous.context is not None:
        # A follow-up without a context keeps the previous turn's. What it named may be gone.
        context = previous.context
        try:
            fields, module_id = _resolve(conn, principal, learner_id, context, lang)
        except (HTTPException, DomainError):
            context, fields, module_id = None, {}, None
    else:
        fields, module_id = {}, None

    request: dict[str, Any] = {"question": body.question.strip(), "language": lang} | fields
    if previous is not None:
        request["previous"] = {
            "question": previous.question,
            "chunk_ids": [c["chunk_id"] for c in (previous.answer.get("citations") or [])][:10],
        }
    return _Plan(
        learner_id,
        conversation.id if conversation else None,
        previous.position + 1 if previous else 1,
        body.question.strip(),
        context,
        module_id,
        request,
    )


# --- storing -------------------------------------------------------------------------------


def _turn_json(turn: Row) -> dict[str, Any]:
    return {
        "id": str(turn.id),
        "conversation_id": str(turn.conversation_id),
        "created_at": turn.created_at.isoformat(),
        "question": turn.question,
        "context": turn.context,
        "module_id": str(turn.module_id) if turn.module_id else None,
        "answer": turn.answer,
    }


def _store(conn: Connection, plan: _Plan, answer: dict[str, Any]) -> tuple[Row, Row]:
    """The turn and its conversation. A new conversation opens with its first turn."""
    kept = {k: answer.get(k) for k in ANSWER_FIELDS}
    kept["citations"] = kept["citations"] or []
    conversation_id = plan.conversation_id
    if conversation_id is None:
        conversation_id = uuid.uuid4()
        conn.execute(
            insert(tutor_conversations).values(id=conversation_id, learner_id=plan.learner_id)
        )
    else:
        # A concurrent follow-up may have taken the position: lock, then count again.
        conn.execute(
            select(tutor_conversations.c.id)
            .where(tutor_conversations.c.id == conversation_id)
            .with_for_update()
        ).first()
    position = (
        conn.execute(
            select(func.coalesce(func.max(tutor_turns.c.position), 0)).where(
                tutor_turns.c.conversation_id == conversation_id
            )
        ).scalar_one()
        + 1
    )
    turn_id = uuid.uuid4()
    conn.execute(
        insert(tutor_turns).values(
            id=turn_id,
            conversation_id=conversation_id,
            position=position,
            question=plan.question,
            context=plan.context,
            module_id=plan.module_id,
            answer=kept,
        )
    )
    conn.execute(
        update(tutor_conversations)
        .where(tutor_conversations.c.id == conversation_id)
        .values(updated_at=func.clock_timestamp())
    )
    turn = conn.execute(select(tutor_turns).where(tutor_turns.c.id == turn_id)).one()
    conversation = conn.execute(
        select(tutor_conversations).where(tutor_conversations.c.id == conversation_id)
    ).one()
    return turn, conversation


def ask(
    engine: Engine,
    principal: Principal,
    token: str,
    conversation_id: str | None,
    body: TutorTurnWrite,
    lang: str,
    answers: AnswerSource,
    settings: Settings,
) -> tuple[Row, Row]:
    """Ask the tutor; returns the stored turn and its conversation."""
    with engine.begin() as conn:
        plan = _plan(conn, principal, conversation_id, body, lang, settings)
    try:
        answer = answers.answer(token, plan.request)
    except AnswerRateLimited as exc:
        headers = {"Retry-After": exc.retry_after} if exc.retry_after else None
        raise HTTPException(429, "too many questions", headers=headers) from exc
    except AnswerSwitchedOff as exc:
        raise DomainError(503, "ai_disabled", "the AI switch is off") from exc
    except KnowledgeUnavailable as exc:
        raise DomainError(503, "ai_unavailable", "the assistant cannot be reached") from exc
    with engine.begin() as conn:
        return _store(conn, plan, answer)


# --- reading -------------------------------------------------------------------------------


def _summary(conversation: Row, turns: int, module_id: UUID | None) -> dict[str, Any]:
    return {
        "id": str(conversation.id),
        "created_at": conversation.created_at.isoformat(),
        "updated_at": conversation.updated_at.isoformat(),
        "turn_count": turns,
        "module_id": str(module_id) if module_id else None,
    }


def conversation_json(conn: Connection, conversation: Row) -> dict[str, Any]:
    turns = list(
        conn.execute(
            select(tutor_turns)
            .where(tutor_turns.c.conversation_id == conversation.id)
            .order_by(tutor_turns.c.position)
        )
    )
    return _summary(conversation, len(turns), turns[-1].module_id if turns else None) | {
        "learner_id": conversation.learner_id,
        "turns": [_turn_json(t) for t in turns],
    }


def turn_json(turn: Row) -> dict[str, Any]:
    return _turn_json(turn)


def new_conversation_json(turn: Row, conversation: Row) -> dict[str, Any]:
    return _summary(conversation, 1, turn.module_id) | {
        "learner_id": conversation.learner_id,
        "turns": [_turn_json(turn)],
    }


def list_conversations(conn: Connection, learner_id: str, limit: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(tutor_conversations)
        .where(tutor_conversations.c.learner_id == learner_id)
        .order_by(tutor_conversations.c.updated_at.desc(), tutor_conversations.c.id)
        .limit(limit)
    ).all()
    result = []
    for conversation in rows:
        count, last = conn.execute(
            select(func.count(), func.max(tutor_turns.c.position)).where(
                tutor_turns.c.conversation_id == conversation.id
            )
        ).one()
        module_id = conn.execute(
            select(tutor_turns.c.module_id).where(
                tutor_turns.c.conversation_id == conversation.id,
                tutor_turns.c.position == last,
            )
        ).scalar()
        result.append(_summary(conversation, count, module_id))
    return result


def question_counts(
    conn: Connection, group_id: str, course_id: UUID | None, lang: str
) -> dict[str, Any]:
    """Counts of questions the group's active learners asked, per module: no text, no learner."""
    label = conn.execute(select(groups.c.label).where(groups.c.id == group_id)).scalar_one()
    asked = (
        select(tutor_turns.c.module_id)
        .join(tutor_conversations, tutor_conversations.c.id == tutor_turns.c.conversation_id)
        .join(users, users.c.id == tutor_conversations.c.learner_id)
        .join(memberships, memberships.c.user_id == users.c.id)
        .where(
            memberships.c.group_id == group_id,
            memberships.c.member_role == "learner",
            users.c.active,
        )
    )
    without = conn.execute(
        select(func.count()).select_from(asked.where(tutor_turns.c.module_id.is_(None)).subquery())
    ).scalar_one()
    counted = (
        asked.join(learning_modules, learning_modules.c.id == tutor_turns.c.module_id)
        .join(learning_courses, learning_courses.c.id == learning_modules.c.course_id)
        .join(
            learning_course_groups,
            (learning_course_groups.c.course_id == learning_courses.c.id)
            & (learning_course_groups.c.group_id == group_id),
        )
        .where(learning_courses.c.status == "published")
    )
    if course_id is not None:
        counted = counted.where(learning_courses.c.id == course_id)
    sub = counted.add_columns(
        learning_modules.c.id.label("mid"),
        learning_modules.c.course_id.label("cid"),
        learning_modules.c.title.label("title"),
    ).subquery()
    rows = conn.execute(
        select(sub.c.mid, sub.c.cid, sub.c.title, func.count().label("n")).group_by(
            sub.c.mid, sub.c.cid, sub.c.title
        )
    ).all()
    modules = sorted(
        (
            {
                "module": {
                    "id": str(r.mid),
                    "course_id": str(r.cid),
                    "title": localized(r.title, lang),
                },
                "questions": r.n,
            }
            for r in rows
        ),
        key=lambda m: (-m["questions"], m["module"]["id"]),
    )
    return {
        "group": {"id": group_id, "label": label},
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "total": without + sum(m["questions"] for m in modules),
        "without_module": without,
        "modules": modules,
    }
