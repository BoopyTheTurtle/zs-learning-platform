"""Three hints on a practice question: a nudge, the slide, the approved explanation (#227).

Hints exist in practice only (AST-04, PRN-07): a graded attempt answers 409 `not_practice`. The
learner asks for a step; the steps need not come in order. Every step is approved content:
1. the nudge: the question's topics and the line of the module's outcomes that matches it;
2. the slide: the question's source, for the page viewer;
3. the explanation: the question's approved explanation. It marks the answer the learner then
   gives as assisted, and an assisted answer counts in no run of the level rule.
No step returns a correct option or an expected point. The steps taken are stored on the
attempt's question (`hints_used`), so the answer shows them.

Step 1 may instead be one model-written sentence (`origin: ai`), only in a course that is not
safety-critical and with the AI on (ADR-0011, SCN-06). The prompt holds the question, its topics,
and the texts the sentence must avoid; it holds nothing of the learner (SEC-23). `valid_nudge`
rejects a reply that is empty, longer than 300 characters, more than one sentence, or that
contains the text of an option or of an expected point as whole words (case, punctuation, and
spacing do not hide them; both languages count). On a rejection, a gateway failure, or a provider
core cannot label, the approved-content nudge is returned: the route never answers 503. What step
1 returned is stored, so a repeated step returns the same hint and asks no model again.

The model call holds no database transaction (#176, #178): one short transaction records the
step and reads what the prompt needs, the model writes with no connection held, and one short
transaction stores the nudge.

Classification. The prompt should take the classification of the module's document, and core has
no way to read it with a learner's token (the knowledge contract shows it to curators only). Until
it has one, the prompt goes out as `restricted`, the strictest level, so only a local model
receives it and a hosted showcase writes no nudge.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, Row, select, update

from app.attempts_service import (
    EXPLANATION_HINT,
    already_answered,
    is_practice,
    localized,
    own_attempt,
)
from app.config import Settings
from app.course_tables import learning_courses, learning_modules
from app.courses_service import not_found, parse_uuid
from app.errors import DomainError
from app.gateway_client import Gateway, GatewayError, GatewayInfo
from app.question_tables import (
    learning_answers,
    learning_attempt_questions,
    learning_questions,
)
from app.question_validator import normalize
from app.routes_audit import ai_enabled

log = logging.getLogger(__name__)

PROMPT_VERSION = "hint-nudge-1"
MAX_NUDGE_CHARS = 300
EXPLANATION_STEP = EXPLANATION_HINT
# The strictest level: see "Classification" above.
PROMPT_CLASSIFICATION = "restricted"

SYSTEM_PROMPT = """You help a learner of a Latvian National Guard course who is stuck on a
practice question. You get the question, its topics, and a list of forbidden texts.

Rules:
- Write exactly one short sentence in {language} that points at the idea to think about.
- Do not give the answer. Do not say which choice is right or wrong.
- Never repeat or paraphrase any forbidden text.
- Use only the question. Add no fact of your own.

Reply with the sentence and nothing else."""

LANGUAGES = {"lv": "Latvian", "en": "English"}
SENTENCE_END = re.compile(r"[.!?…]+\s+\S")


# --- approved content ----------------------------------------------------------------------


def _stems(text: str) -> set[str]:
    """The words of four letters or more, cut to five: Latvian endings change, stems stay."""
    return {word[:5] for word in normalize(text).split() if len(word) >= 4}


def matching_outcome(outcomes: str | None, snapshot: dict[str, Any]) -> str | None:
    """The line of the module's outcomes that shares the most word stems with the question: a
    topic counts twice, a word of the question text once. The first line wins a tie; null when
    the module states no outcomes or no line shares a stem."""
    topics = _stems(" ".join(snapshot.get("topics") or []))
    words = _stems(" ".join(str(v) for v in snapshot["text"].values()))
    best, best_score = None, 0
    for line in (outcomes or "").splitlines():
        stems = _stems(line)
        score = 2 * len(stems & topics) + len(stems & words)
        if score > best_score:
            best, best_score = line.strip(), score
    return best


def _hint(step: int, assisted: bool, **fields: Any) -> dict[str, Any]:
    """`Hint` of the contract: `step` decides which fields hold a value."""
    return {
        "step": step,
        "origin": "approved_content",
        "topics": [],
        "outcome": None,
        "text": None,
        "source": None,
        "explanation": None,
        "assisted": assisted,
    } | fields


def _nudge_json(nudge: dict[str, Any], snapshot: dict[str, Any], assisted: bool) -> dict[str, Any]:
    if nudge["origin"] == "ai":
        return _hint(1, assisted, origin="ai", text=nudge["text"], generation=nudge["generation"])
    return _hint(1, assisted, topics=snapshot.get("topics") or [], outcome=nudge["outcome"])


# --- the model-written nudge ---------------------------------------------------------------


def _forbidden(snapshot: dict[str, Any]) -> list[str]:
    """Every text the nudge may not contain: each option and each expected point, per language."""
    items = [o["text"] for o in snapshot.get("options") or []]
    items += [
        {k: v for k, v in point.items() if isinstance(v, str)}
        for point in snapshot.get("expected_points") or []
    ]
    return [text for item in items for text in item.values() if text and text.strip()]


def valid_nudge(reply: str, snapshot: dict[str, Any]) -> str | None:
    """The model's sentence when it may be shown, else None."""
    sentence = reply.strip()
    if not sentence or len(sentence) > MAX_NUDGE_CHARS:
        return None
    if "\n" in sentence or SENTENCE_END.search(sentence):
        return None
    words = f" {normalize(sentence)} "
    for text in _forbidden(snapshot):
        needle = normalize(text)
        if needle and f" {needle} " in words:
            return None
    return sentence


def build_messages(snapshot: dict[str, Any], lang: str) -> list[dict[str, str]]:
    """The prompt: the question only. It holds no answer of the learner and no identifier."""
    forbidden = "\n".join(f"- {text}" for text in _forbidden(snapshot))
    topics = ", ".join(snapshot.get("topics") or []) or "-"
    user = (
        f"<question>\n{localized(snapshot['text'], lang)}\n</question>\n"
        f"<topics>{topics}</topics>\n"
        f"<forbidden>\n{forbidden}\n</forbidden>"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT.format(language=LANGUAGES[lang])},
        {"role": "user", "content": user},
    ]


def _generation(info: GatewayInfo) -> dict[str, Any] | None:
    """`GenerationInfo`, or None for a provider core cannot label."""
    if info.showcase:
        locality = "hosted_showcase"
    elif info.locality == "local":
        locality = "local"
    else:
        return None
    return {
        "model": info.model,
        "model_version": None,
        "provider": info.provider,
        "prompt_version": PROMPT_VERSION,
        "locality": locality,
    }


def write_nudge(
    gateway: Gateway, settings: Settings, snapshot: dict[str, Any], lang: str
) -> dict[str, Any] | None:
    """One validated model-written sentence with what produced it, or None. Never raises on a
    gateway failure: the caller falls back to approved content."""
    try:
        generation = _generation(gateway.info())
        if generation is None:
            return None
        completion = gateway.chat(
            build_messages(snapshot, lang),
            PROMPT_CLASSIFICATION,
            max_tokens=settings.hint_max_tokens,
            temperature=0.0,
        )
    except GatewayError as exc:
        log.warning("hint nudge: %s", type(exc).__name__)
        return None
    sentence = valid_nudge(completion.text or "", snapshot)
    if sentence is None:
        return None
    return {"origin": "ai", "text": sentence, "generation": generation}


# --- the route's three phases --------------------------------------------------------------


@dataclass(frozen=True)
class _Asked:
    """What phase one found: the answer to return, or what the model needs."""

    answer: dict[str, Any] | None
    attempt_id: UUID
    question_id: UUID
    snapshot: dict[str, Any]
    assisted: bool
    approved: dict[str, Any]


def _question(conn: Connection, attempt_id: UUID, question_id: UUID, lock: bool = False) -> Row:
    rows = learning_attempt_questions
    query = select(rows).where(rows.c.attempt_id == attempt_id, rows.c.question_id == question_id)
    return conn.execute(query.with_for_update() if lock else query).first()


def _record_step(
    conn: Connection, learner_id: str, attempt_id: str, question_id: str, step: int, lang: str
) -> _Asked:
    """Phase one: check the request, store the step, and answer from approved content when
    that is all the step needs."""
    attempt = own_attempt(conn, learner_id, attempt_id, lock=True)
    if not is_practice(attempt):
        raise DomainError(409, "not_practice", "hints exist in practice only")
    if attempt.state != "open":
        raise DomainError(409, "already_submitted", "the attempt was already submitted")
    uid = parse_uuid(question_id)
    q = None if uid is None else _question(conn, attempt.id, uid, lock=True)
    if q is None:
        raise not_found()
    answered = conn.execute(
        select(learning_answers.c.id).where(
            learning_answers.c.attempt_id == attempt.id, learning_answers.c.question_id == uid
        )
    ).first()
    if answered is not None:
        raise already_answered()

    steps = sorted({*q.hints_used, step})
    rows = learning_attempt_questions
    this = (rows.c.attempt_id == attempt.id, rows.c.question_id == uid)
    conn.execute(update(rows).where(*this).values(hints_used=steps))
    assisted = EXPLANATION_STEP in steps
    snapshot = q.snapshot
    if step == 2:
        return _Asked(
            _hint(2, assisted, source=snapshot["source"]), attempt.id, uid, {}, assisted, {}
        )
    if step == EXPLANATION_STEP:
        explanation = localized(snapshot["explanation"], lang)
        return _Asked(
            _hint(3, assisted, explanation=explanation), attempt.id, uid, {}, assisted, {}
        )
    if q.hint_nudge is not None:
        return _Asked(
            _nudge_json(q.hint_nudge, snapshot, assisted), attempt.id, uid, {}, assisted, {}
        )

    # The question's own module: a course-wide attempt has none of its own.
    module = conn.execute(
        select(learning_modules.c.outcomes, learning_modules.c.course_id)
        .join(learning_questions, learning_questions.c.module_id == learning_modules.c.id)
        .where(learning_questions.c.id == uid)
    ).first()
    approved = {
        "origin": "approved_content",
        "outcome": matching_outcome(module.outcomes if module else None, snapshot),
    }
    safety_critical = conn.execute(
        select(learning_courses.c.safety_critical).where(
            learning_courses.c.id == attempt.practice_course_id
        )
    ).scalar()
    if safety_critical is not False or not ai_enabled(conn):
        # ADR-0011 and SCN-06: approved content decides; no model is asked.
        conn.execute(update(rows).where(*this).values(hint_nudge=approved))
        return _Asked(_nudge_json(approved, snapshot, assisted), attempt.id, uid, {}, assisted, {})
    return _Asked(None, attempt.id, uid, snapshot, assisted, approved)


def _store_nudge(conn: Connection, asked: _Asked, nudge: dict[str, Any]) -> dict[str, Any]:
    """Phase three: keep the first nudge stored for the question, and answer with it."""
    q = _question(conn, asked.attempt_id, asked.question_id, lock=True)
    if q.hint_nudge is None:
        rows = learning_attempt_questions
        conn.execute(
            update(rows)
            .where(rows.c.attempt_id == asked.attempt_id, rows.c.question_id == asked.question_id)
            .values(hint_nudge=nudge)
        )
    kept = q.hint_nudge or nudge
    return _nudge_json(kept, q.snapshot, EXPLANATION_STEP in q.hints_used)


def give_hint(
    engine: Engine,
    learner_id: str,
    attempt_id: str,
    question_id: str,
    step: int,
    lang: str,
    gateway: Gateway,
    settings: Settings,
) -> dict[str, Any]:
    """The hint of one step, in three phases so the model holds no transaction."""
    with engine.begin() as conn:
        asked = _record_step(conn, learner_id, attempt_id, question_id, step, lang)
    if asked.answer is not None:
        return asked.answer
    nudge = write_nudge(gateway, settings, asked.snapshot, lang) or asked.approved
    with engine.begin() as conn:
        return _store_nudge(conn, asked, nudge)
