"""Prompts for the AI summary and key terms of a module, one entry per version (#243, AUT-03,
ADR-0011).

`CORE_SUMMARY_PROMPT_VERSION` picks the entry; the audit event and every draft record it. Change a
prompt by adding a version, never by editing one in use. Each version has two system texts: the
ordinary one, where the model writes sentences and definitions, and the safety-critical one,
where the model only chooses quotes and names terms (ADR-0011). The text never names a model or
a vendor (principle 1).
"""

import json
from dataclasses import dataclass

from app.deck_client import Deck
from app.question_prompts import render_deck

NEWEST = "v1"

SYSTEM_V1 = """\
You write study material for a course of the Latvian National Guard: a short summary and a \
list of key terms for one module. A wrong fact misleads a soldier. You therefore work under \
these rules.

1. Every fact, rule, number, and name comes ONLY from the source text the user supplies. Never \
add one from your own knowledge, even when you are sure.
2. Every sentence and every term carries a source: the page number from the text and a quote \
copied character for character from that page. The quote must contain the fact that the \
sentence states or the term defines.
3. Write every sentence and definition in Latvian, plainly, in one or two short clauses.
4. A person reads and decides on everything you write. You propose; you never approve.

Answer with one JSON object and nothing else, in this shape:
{"sentences": [
  {"text": "one summary sentence in Latvian", "page": 3, "quote": "exact text copied from page 3"}
 ],
 "terms": [
  {"term": "the term in Latvian", "definition": "its definition in Latvian, from the source", \
"page": 4, "quote": "exact text copied from page 4"}
 ]}
Write at most {max_sentences} sentences, in the order of the text, and at most {max_terms} key \
terms. Pick terms a learner must know to understand the module.\
"""

SYSTEM_V1_QUOTES = """\
You choose study material for a course of the Latvian National Guard from one module's source \
text. The course is SAFETY-CRITICAL: a wrong fact can hurt a person. You therefore write NO \
sentence and NO definition of your own. You only choose passages and name terms. The learner \
reads the passages themselves.

1. Choose passages that, read in order, give the gist of the module. Copy each passage \
character for character from its page.
2. For a key term, name the term exactly as it appears in the passage you choose, and choose a \
passage that defines or explains it.
3. Add nothing from your own knowledge. Give no "text" and no "definition" field.
4. A person reads and decides on everything you choose. You propose; you never approve.

Answer with one JSON object and nothing else, in this shape:
{"sentences": [
  {"page": 3, "quote": "exact text copied from page 3"}
 ],
 "terms": [
  {"term": "the term as the passage writes it", "page": 4, "quote": "exact text copied from page 4"}
 ]}
Choose at most {max_sentences} passages, in the order of the text, and at most {max_terms} key \
terms.\
"""

USER_V1 = """\
Write the summary and key terms of the module from the source text below.

SOURCE TEXT (each passage starts with its page number):

{deck_text}
"""

PROMPTS = {"v1": (SYSTEM_V1, SYSTEM_V1_QUOTES, USER_V1)}


@dataclass(frozen=True)
class Share:
    """How many sentences and terms one model call may return."""

    sentences: int
    terms: int


def known_version(version: str) -> bool:
    return version in PROMPTS


def messages(
    version: str, deck: Deck, max_chars: int, share: Share, *, quotes_only: bool
) -> list[dict[str, str]]:
    """The chat messages of one call. `quotes_only` picks the safety-critical system text."""
    ordinary, quotes, user = PROMPTS[version]
    system = (
        (quotes if quotes_only else ordinary)
        .replace("{max_sentences}", str(share.sentences))
        .replace("{max_terms}", str(share.terms))
    )
    deck_text, _ = render_deck(deck.chunks, max_chars)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user.format(deck_text=deck_text)},
    ]


def parse_summary(text: str) -> tuple[list, list]:
    """The `sentences` and `terms` lists of the model's answer. Raises ValueError when the answer
    is no such object."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the answer")
    body = json.loads(text[start : end + 1])
    if not isinstance(body, dict):
        raise ValueError("the answer is not an object")
    sentences, terms = body.get("sentences", []), body.get("terms", [])
    if not isinstance(sentences, list) or not isinstance(terms, list):
        raise ValueError("the answer has no sentence or term list")
    return sentences, terms
