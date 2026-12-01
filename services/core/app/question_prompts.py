"""Prompts for AI question drafting, one entry per prompt version (#102, ADR-0011).

`CORE_QUESTION_PROMPT_VERSION` picks the entry; the audit event and every draft record it. Change
a prompt by adding a version, never by editing one in use, so an old draft still names the words
that produced it. The text never names a model or a vendor (principle 1).
"""

import json
from dataclasses import dataclass, field

from app.deck_client import Deck, DeckChunk

SYSTEM_V1 = """\
You write test questions for a course of the Latvian National Guard. The course is \
SAFETY-CRITICAL: a wrong fact can hurt a person. You therefore work under these rules.

1. Use ONLY the deck text the user supplies. Never add a fact, a number, a dose, a step, or a \
name from your own knowledge, even when you are sure. If the text does not say it, do not ask it.
2. Every question carries a source: the page number from the deck and a quote copied \
character for character from that page. The quote must contain the fact that makes the correct \
answer correct.
3. Write everything a learner reads (question, options, explanation, expected points) in \
Latvian.
4. A person reads and decides on every draft. You propose; you never approve.

Answer with one JSON object and nothing else, in this shape:
{"questions": [
  {"type": "single",
   "text": "question in Latvian",
   "options": [{"text": "option in Latvian", "correct": true}, {"text": "...", "correct": false}],
   "explanation": "why the correct answer is correct, in Latvian, using the deck's words",
   "source": {"page": 3, "quote": "exact text copied from page 3"}},
  {"type": "multi", ... same fields; one or more options have "correct": true ...},
  {"type": "free_text",
   "text": "question in Latvian",
   "expected_points": ["a point a correct answer must make, in Latvian", "..."],
   "explanation": "...",
   "source": {"page": 5, "quote": "exact text copied from page 5"}}
]}
Rules for the fields: a "single" question has exactly one correct option; a "multi" question \
states in its text that several answers apply and has at least one correct option; give 4 \
options that differ from each other; a "free_text" question has no options and one to four \
expected points, each taken from the quoted passage.\
"""

USER_V1 = """\
Write {count} questions from the deck text below: {choice} choice questions (mix "single" and \
"multi") and {free_text} "free_text" questions. Spread them over different pages.

DECK TEXT (each passage starts with its page number):

{deck_text}
"""

# v2 adds the cognitive level (after Bloom) and drops the safety-critical wording, so it serves
# any course. A level-3 question sets a situation the source does not describe; the rule that
# decides it must still be quoted, and the content owner judges the situation (ADR-0003).
SYSTEM_V2 = """\
You write test questions for a course of the Latvian National Guard. A wrong fact in a test \
misleads a soldier. You therefore work under these rules.

1. Every fact, rule, number, and name that a correct answer rests on comes ONLY from the source \
text the user supplies. Never add one from your own knowledge, even when you are sure. If the \
text does not say it, do not ask it.
2. Every question carries a source: the page number from the text and a quote copied character \
for character from that page. The quote must contain the fact or rule that makes the correct \
answer correct.
3. Every question carries a level:
   1 = remember. The learner names, lists, or recognises what the text states.
   2 = understand. The learner explains the meaning, tells two things apart, or picks the \
correct restatement. Word the question and the options differently from the source sentence.
   3 = apply. The learner uses a rule from the text in a short, concrete situation that the \
text does not describe. You make up the situation: who, where, what happened, in two to four \
sentences. Keep it plausible and ordinary. The made-up situation states no rule and no fact \
about the law; the rule that decides the answer is the one you quote. The quoted rule alone \
must settle the answer. If the answer needs a rule the text lacks, write a different question.
4. Write everything a learner reads (question, options, explanation, expected points) in \
Latvian.
5. A person reads and decides on every draft. You propose; you never approve.

Answer with one JSON object and nothing else, in this shape:
{"questions": [
  {"type": "single",
   "level": 1,
   "text": "question in Latvian",
   "options": [{"text": "option in Latvian", "correct": true}, {"text": "...", "correct": false}],
   "explanation": "why the correct answer is correct, in Latvian, using the source's words",
   "source": {"page": 3, "quote": "exact text copied from page 3"}},
  {"type": "multi", ... same fields; one or more options have "correct": true ...},
  {"type": "free_text",
   "level": 3,
   "text": "question in Latvian",
   "expected_points": ["a point a correct answer must make, in Latvian", "..."],
   "explanation": "...",
   "source": {"page": 5, "quote": "exact text copied from page 5"}}
]}
Rules for the fields: "level" is 1, 2, or 3; a "single" question has exactly one correct \
option; a "multi" question states in its text that several answers apply and has at least one \
correct option; give 4 options that differ from each other; a "free_text" question has no \
options and one to four expected points, each resting on the quoted passage.\
"""

USER_V2 = """\
Write {count} questions from the source text below: {choice} choice questions (mix "single" \
and "multi") and {free_text} "free_text" questions. Give about one third of the questions \
level 1, one third level 2, and one third level 3. Spread them over different pages.

SOURCE TEXT (each passage starts with its page number):

{deck_text}
"""

# v3 tightens v2 after its first run on a real law (2026-11-12, Krimināllikums chapter XXV).
# That run showed three faults: a level-3 situation that restated the rule and so gave the
# answer away; a level-3 situation that met two differently punished circumstances at once, so
# the text did not settle the answer; and a plain recall question labelled level 2.
SYSTEM_V3 = """\
You write test questions for a course of the Latvian National Guard. A wrong fact in a test \
misleads a soldier. You therefore work under these rules.

1. Every fact, rule, number, and name that a correct answer rests on comes ONLY from the source \
text the user supplies. Never add one from your own knowledge, even when you are sure. If the \
text does not say it, do not ask it.
2. Every question carries a source: the page number from the text and a quote copied character \
for character from that page. The quote must contain the fact or rule that makes the correct \
answer correct.
3. Every question carries a level. Decide the level by what the learner must DO to answer:
   1 = remember. The learner names, lists, or recognises what the text states. A question \
that asks for a number, a term, a time limit, a penalty, or a list is level 1, however it is \
worded.
   2 = understand. The learner explains the meaning, tells two things apart, says why a rule \
exists as the text gives it, or picks the correct restatement. Word the question and the \
options differently from the source sentence. If one remembered number or term answers it, it \
is level 1, not level 2.
   3 = apply. The learner uses a rule from the text in a short, concrete situation that the \
text does not describe. You make up the situation: who, where, what happened, in two to four \
sentences. Keep it plausible and ordinary for a member of the National Guard. Follow all of \
these:
     a. Give raw facts only: actions, times, places, ranks. Never state in the situation the \
conclusion the rule draws from them. Write "left on Sunday at 20:00 and returned on Tuesday at \
07:00", never "was absent for more than one day but not more than three".
     b. Never use the rule's own wording, its thresholds, or its legal terms in the situation \
or the question. The learner must recognise the rule; do not name its section for them.
     c. Build the situation around ONE decisive circumstance. If the text punishes or treats \
two circumstances differently (for example an act by a group, and the same act in combat), \
put only one of them in the situation, unless the text itself says which one prevails.
     d. The quoted rule alone must settle the answer. If the answer needs a rule the text \
lacks, write a different question.
     e. A level-3 question may be a choice question: its options are then the possible \
conclusions.
4. Prefer rules a member of the National Guard is likely to meet in service. Leave out narrow \
specialities unless the text is about them.
5. Write everything a learner reads (question, options, explanation, expected points) in \
Latvian.
6. A person reads and decides on every draft. You propose; you never approve.

Answer with one JSON object and nothing else, in this shape:
{"questions": [
  {"type": "single",
   "level": 1,
   "text": "question in Latvian",
   "options": [{"text": "option in Latvian", "correct": true}, {"text": "...", "correct": false}],
   "explanation": "why the correct answer is correct, in Latvian, using the source's words",
   "source": {"page": 3, "quote": "exact text copied from page 3"}},
  {"type": "multi", ... same fields; one or more options have "correct": true ...},
  {"type": "free_text",
   "level": 3,
   "text": "question in Latvian",
   "expected_points": ["a point a correct answer must make, in Latvian", "..."],
   "explanation": "...",
   "source": {"page": 5, "quote": "exact text copied from page 5"}}
]}
Rules for the fields: "level" is 1, 2, or 3; a "single" question has exactly one correct \
option; a "multi" question states in its text that several answers apply and has at least one \
correct option; give 4 options that differ from each other; a "free_text" question has no \
options and one to four expected points, each resting on the quoted passage. The explanation \
of a level-3 question names the rule and shows how the facts meet it.\
"""

USER_V3 = """\
Write {count} questions from the source text below: {choice} choice questions (mix "single" \
and "multi") and {free_text} "free_text" questions. Give about one third of the questions \
level 1, one third level 2, and one third level 3; at least one level-3 question is a choice \
question. Spread them over different pages.

SOURCE TEXT (each passage starts with its page number):

{deck_text}
"""

# v4 is v3 plus the module's learning outcomes. The v3 runs asked sound questions that missed
# what the syllabus wants from a topic, because the prompt knew only the source text. The
# outcomes say what to ask about. They are no source of facts: rule 1 and the quote still bind.
_V3_LAST_RULE = "6. A person reads and decides on every draft. You propose; you never approve.\n"
_OUTCOMES_RULE = """\
7. The user may state the module's LEARNING OUTCOMES: what a learner must be able to do after \
it. Write most of the questions toward them, and cover each outcome with at least one question \
where the source text allows. An outcome tells you what to ask about. It gives you no fact: \
the answer still comes only from the quoted source text. If the source text does not cover an \
outcome, leave that outcome out; never fill the gap from your own knowledge.
"""
assert SYSTEM_V3.count(_V3_LAST_RULE) == 1
SYSTEM_V4 = SYSTEM_V3.replace(_V3_LAST_RULE, _V3_LAST_RULE + _OUTCOMES_RULE)

USER_V4 = """\
Write {count} questions from the source text below: {choice} choice questions (mix "single" \
and "multi") and {free_text} "free_text" questions. Give about one third of the questions \
level 1, one third level 2, and one third level 3; at least one level-3 question is a choice \
question. Spread them over different pages.

{outcomes}SOURCE TEXT (each passage starts with its page number):

{deck_text}
"""

OUTCOMES_BLOCK = """\
LEARNING OUTCOMES of this module (what to ask about; not a source of facts):
{outcomes}

"""

# v5 is v4 plus topics, the module's existing questions, and steering: a count per level and a
# seed question with a direction (#240). The topics feed weak-topic practice, which an
# instructor-built course lacks without them. The existing questions let a second run ask
# something new. Both are no source of facts: rule 1 and the quote still bind.
_V4_LAST_RULE = _OUTCOMES_RULE
_TOPICS_RULES = """\
8. Every question carries one to three TOPICS: short Latvian noun phrases of one to four words \
that name what the question tests, such as "disciplinārsodi" or "pirmā palīdzība". A learner \
reads them as the name of a weak spot, so write plain words, no abbreviations, no sentences. \
Questions on the same subject share a topic word for word.
9. The user may list QUESTIONS THE MODULE ALREADY HAS. Write different ones: another fact or \
another angle. Never repeat one of them, and never reword one.
10. The user may give a SEED QUESTION and a direction. Then write questions of the seed's \
type and the level the user names, on the seed's topics, that ask something other than the \
seed does. A harder level asks the learner to do more with the same source, not to know more \
than the source says.
"""
assert SYSTEM_V4.count(_V4_LAST_RULE) == 1
SYSTEM_V5 = SYSTEM_V4.replace(_V4_LAST_RULE, _V4_LAST_RULE + _TOPICS_RULES)
for _level in ("1", "3"):
    _shape = f'   "level": {_level},\n'
    assert SYSTEM_V5.count(_shape) == 1
    SYSTEM_V5 = SYSTEM_V5.replace(
        _shape, _shape + '   "topics": ["topic in Latvian", "optional second topic"],\n'
    )
assert SYSTEM_V5.count("Rules for the fields: ") == 1
SYSTEM_V5 = SYSTEM_V5.replace(
    "Rules for the fields: ", 'Rules for the fields: "topics" holds one to three entries; '
)

USER_V5 = """\
Write {count} questions from the source text below: {choice} choice questions (mix "single" \
and "multi") and {free_text} "free_text" questions. {levels}Spread them over different pages.

{seed}{outcomes}{existing}SOURCE TEXT (each passage starts with its page number):

{deck_text}
"""

DIRECTION_WORDS = {
    "similar": "similar to",
    "harder": "harder than",
    "easier": "easier than",
}

PROMPTS = {
    "v1": (SYSTEM_V1, USER_V1),
    "v2": (SYSTEM_V2, USER_V2),
    "v3": (SYSTEM_V3, USER_V3),
    "v4": (SYSTEM_V4, USER_V4),
    "v5": (SYSTEM_V5, USER_V5),
}
NEWEST = "v5"  # the default of `CORE_QUESTION_PROMPT_VERSION`; the highest version above
STATES_LEVEL = {"v2", "v3", "v4", "v5"}
TAKES_OUTCOMES = {"v4", "v5"}
STEERABLE = {"v5"}  # takes levels per question, a seed, topics, and the existing questions


def known_version(version: str) -> bool:
    return version in PROMPTS


def states_level(version: str) -> bool:
    """Whether the prompt asks the model for a level; the validator then requires one."""
    return version in STATES_LEVEL


def render_deck(chunks: list[DeckChunk], max_chars: int) -> tuple[str, int]:
    """The deck as labelled passages, in page order, cut at `max_chars` between chunks.

    Returns the text and the last page it covers.
    """
    parts: list[str] = []
    used, last_page = 0, 0
    for chunk in sorted(chunks, key=lambda c: (c.page_start, c.page_end)):
        label = (
            f"[page {chunk.page_start}]"
            if chunk.page_start == chunk.page_end
            else f"[pages {chunk.page_start}-{chunk.page_end}]"
        )
        part = f"{label}\n{chunk.text.strip()}"
        if used + len(part) > max_chars and parts:
            break
        parts.append(part)
        used += len(part) + 2
        last_page = max(last_page, chunk.page_end)
    return "\n\n".join(parts), last_page


def takes_outcomes(version: str) -> bool:
    """Whether the prompt has a place for a module's learning outcomes."""
    return version in TAKES_OUTCOMES


@dataclass(frozen=True)
class Seed:
    """The question an instructor grows a set from (#240), as the prompt shows it."""

    type: str
    level: int | None
    text: str
    topics: list[str]
    direction: str  # similar, harder, or easier
    target_level: int
    detail: list[str] = field(default_factory=list)  # option texts or expected points


@dataclass(frozen=True)
class Steer:
    """What one model call is asked beyond the count: levels, a seed, the questions to avoid.

    `levels` maps a level to how many questions of it this call writes. Only a steerable version
    reads any of it (`STEERABLE`).
    """

    levels: dict[int, int] | None = None
    seed: Seed | None = None
    existing: list[str] = field(default_factory=list)


def steers(version: str) -> bool:
    """Whether the prompt takes levels per question, a seed, topics, and existing questions."""
    return version in STEERABLE


def _levels_line(levels: dict[int, int] | None) -> str:
    if not levels:
        return (
            "Give about one third of the questions level 1, one third level 2, and one third "
            "level 3. "
        )
    parts = [f"{n} of level {level}" for level, n in sorted(levels.items()) if n]
    return "Levels: " + ", ".join(parts) + ". "


def _seed_block(seed: Seed | None) -> str:
    if seed is None:
        return ""
    lines = [
        f"SEED QUESTION. Write questions that are {DIRECTION_WORDS[seed.direction]} this one: "
        f"they test the same topics, have the seed's type ({seed.type}) and level "
        f"{seed.target_level}, and ask something other than the seed asks.",
        f"Seed (type {seed.type}, level {seed.level or 1}, topics: "
        f"{', '.join(seed.topics) or 'none'}):",
        seed.text,
        *[f"- {line}" for line in seed.detail],
    ]
    return "\n".join(lines) + "\n\n"


def _existing_block(existing: list[str]) -> str:
    if not existing:
        return ""
    listed = "\n".join(f"- {text}" for text in existing)
    return (
        "QUESTIONS THE MODULE ALREADY HAS (write different ones; never repeat or reword "
        f"these):\n{listed}\n\n"
    )


def messages(
    version: str,
    deck: Deck,
    count: int,
    free_text: int,
    max_chars: int,
    outcomes: str | None = None,
    steer: Steer | None = None,
):
    """The chat messages and the last page the prompt covers.

    `outcomes` reaches the model only under a version that takes them; a blank value sends
    nothing, so a module without outcomes drafts as under the version before. `steer` reaches
    the model only under a steerable version, for the same reason.
    """
    system, user = PROMPTS[version]
    deck_text, last_page = render_deck(deck.chunks, max_chars)
    fields = {
        "count": count,
        "choice": count - free_text,
        "free_text": free_text,
        "deck_text": deck_text,
    }
    if takes_outcomes(version):
        stated = (outcomes or "").strip()
        fields["outcomes"] = OUTCOMES_BLOCK.format(outcomes=stated) if stated else ""
    if steers(version):
        steer = steer or Steer()
        fields["levels"] = _levels_line(steer.levels)
        fields["seed"] = _seed_block(steer.seed)
        fields["existing"] = _existing_block(steer.existing)
    body = user.format(**fields)
    return [{"role": "system", "content": system}, {"role": "user", "content": body}], last_page


def parse_questions(text: str) -> list:
    """The `questions` list of the model's answer. Raises ValueError when there is none."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the answer")
    body = json.loads(text[start : end + 1])
    questions = body.get("questions") if isinstance(body, dict) else None
    if not isinstance(questions, list):
        raise ValueError("the answer has no question list")
    return questions
