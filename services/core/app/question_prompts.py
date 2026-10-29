"""Prompts for AI question drafting, one entry per prompt version (#102, ADR-0011).

`CORE_QUESTION_PROMPT_VERSION` picks the entry; the audit event and every draft record it. Change
a prompt by adding a version, never by editing one in use, so an old draft still names the words
that produced it. The text never names a model or a vendor (principle 1).
"""

import json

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

PROMPTS = {"v1": (SYSTEM_V1, USER_V1)}


def known_version(version: str) -> bool:
    return version in PROMPTS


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


def messages(version: str, deck: Deck, count: int, free_text: int, max_chars: int):
    """The chat messages and the last page the prompt covers."""
    system, user = PROMPTS[version]
    deck_text, last_page = render_deck(deck.chunks, max_chars)
    body = user.format(
        count=count, choice=count - free_text, free_text=free_text, deck_text=deck_text
    )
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
