"""The gate every AI-drafted question passes before core stores it (#102, AUT-02, ADR-0011).

In a safety-critical course the approved deck decides, so a draft must prove it came from the
deck: its source page exists, the passage it quotes appears on that page (spacing aside; see
`_quoted`), and the question is well formed (type rules, Latvian, distinct options). A draft
that fails is dropped and counted under one code; nothing is saved. The check is mechanical.
It cannot tell whether the quote supports the answer: the content owner reads every draft
before it counts (ADR-0003).

A draft may state a cognitive level, 1 to 3 (remember, understand, apply). A level-3 draft
sets a situation the source does not describe, so no check here can cover the situation: the
quote rule still holds for the rule the draft applies, and the content owner judges the rest.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from app.deck_client import Deck
from app.latvian import is_latvian

SOURCE_PAGE_MISSING = "source_page_missing"
QUOTE_NOT_FOUND = "quote_not_found"
EXPECTED_POINTS_MISSING = "expected_points_missing"
MALFORMED = "malformed"
DUPLICATE = "duplicate"
PAGE_OUT_OF_RANGE = "page_out_of_range"

MIN_QUOTE_CHARS = 12  # after normalisation; a shorter quote proves nothing
MAX_OPTIONS = 8
LEVELS = (1, 2, 3)
MAX_TOPICS = 3
MAX_TOPIC_CHARS = 60
NON_WORD = re.compile(r"[\W_]+")


class Rejected(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Draft:
    """A draft that passed: question fields in the shape `QuestionWrite` has, minus the source."""

    fields: dict[str, Any]
    page: int
    quote: str


def normalize(text: str) -> str:
    """Case, accents' composition, punctuation, and spacing do not make a quote different."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return NON_WORD.sub(" ", folded).strip()


def squeeze(text: str) -> str:
    """`normalize` with the spacing gone: the letters and digits, in order."""
    return normalize(text).replace(" ", "")


def _quoted(quote: str, page_text: str) -> bool:
    """Whether the page holds the quote.

    The words must match in order. Spacing alone is forgiven: the text layer of a PDF breaks
    words ("48 stundu l aikā"), and a model that copies such a line mends it. A changed letter,
    digit, or word order still fails, and so does a quote too short to prove anything.
    """
    wanted = normalize(quote)
    if len(wanted) >= MIN_QUOTE_CHARS and wanted in normalize(page_text):
        return True
    packed = squeeze(quote)
    return len(packed) >= MIN_QUOTE_CHARS and packed in squeeze(page_text)


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Rejected(MALFORMED)
    return value.strip()


def _bilingual(value: Any) -> dict[str, str]:
    return {"lv": _text(value), "en": ""}


def _options(raw: Any, kind: str) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not 2 <= len(raw) <= MAX_OPTIONS:
        raise Rejected(MALFORMED)
    options = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("correct"), bool):
            raise Rejected(MALFORMED)
        options.append({"text": _bilingual(item.get("text")), "correct": item["correct"]})
    if len({normalize(o["text"]["lv"]) for o in options}) != len(options):
        raise Rejected(MALFORMED)  # options must be distinct
    correct = sum(1 for o in options if o["correct"])
    if (kind == "single" and correct != 1) or (kind == "multi" and correct < 1):
        raise Rejected(MALFORMED)
    return options


def _points(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        raise Rejected(EXPECTED_POINTS_MISSING)
    points = [p for p in raw if isinstance(p, str) and p.strip()]
    if not points:
        raise Rejected(EXPECTED_POINTS_MISSING)
    return [_bilingual(p) for p in points]


def _level(raw: Any, required: bool) -> int | None:
    if raw is None and not required:
        return None
    if isinstance(raw, bool) or raw not in LEVELS:
        raise Rejected(MALFORMED)
    return raw


def _topics(raw: Any) -> list[str]:
    """One to three short topics, spacing mended, repeats dropped."""
    if not isinstance(raw, list):
        raise Rejected(MALFORMED)
    topics: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise Rejected(MALFORMED)
        topic = " ".join(item.split())
        if len(topic) > MAX_TOPIC_CHARS or not is_latvian(topic):
            raise Rejected(MALFORMED)
        if normalize(topic) not in {normalize(t) for t in topics}:
            topics.append(topic)
    if not 1 <= len(topics) <= MAX_TOPICS:
        raise Rejected(MALFORMED)
    return topics


def validate(
    raw: Any,
    deck: Deck,
    page_count: int | None,
    *,
    require_level: bool = False,
    require_topics: bool = False,
    pages: tuple[int, int] | None = None,
) -> Draft:
    """The draft as a `Draft`, or raise `Rejected` with the code of the first rule it breaks.

    `require_level` is set for a prompt that asks the model to state a level, `require_topics`
    for one that asks for topics, and `pages` (first, last) when the run drafts from a page
    range: a source page outside it is dropped."""
    if not isinstance(raw, dict):
        raise Rejected(MALFORMED)
    kind = raw.get("type")
    if kind not in ("single", "multi", "free_text"):
        raise Rejected(MALFORMED)
    source = raw.get("source")
    if not isinstance(source, dict):
        raise Rejected(MALFORMED)
    page, quote = source.get("page"), source.get("quote")
    if isinstance(page, bool) or not isinstance(page, int) or not isinstance(quote, str):
        raise Rejected(MALFORMED)

    last_page = page_count if page_count is not None else deck.last_page
    if not 1 <= page <= last_page:
        raise Rejected(SOURCE_PAGE_MISSING)
    if pages is not None and not pages[0] <= page <= pages[1]:
        raise Rejected(PAGE_OUT_OF_RANGE)
    if not _quoted(quote, deck.page_text(page)):
        raise Rejected(QUOTE_NOT_FOUND)

    fields: dict[str, Any] = {
        "type": kind,
        "level": _level(raw.get("level"), require_level),
        "text": _bilingual(raw.get("text")),
        "explanation": _bilingual(raw.get("explanation")),
    }
    if require_topics:
        fields["topics"] = _topics(raw.get("topics"))
    if kind == "free_text":
        if raw.get("options"):
            raise Rejected(MALFORMED)
        fields["expected_points"] = _points(raw.get("expected_points"))
        fields["grader"] = "ai"
    else:
        if raw.get("expected_points"):
            raise Rejected(MALFORMED)
        fields["options"] = _options(raw.get("options"), kind)
        fields["grader"] = "human"

    spoken = [fields["text"]["lv"], fields["explanation"]["lv"]]
    spoken += [o["text"]["lv"] for o in fields.get("options", [])]
    spoken += [p["lv"] for p in fields.get("expected_points", [])]
    spoken += fields.get("topics", [])
    if not is_latvian(" ".join(spoken)):
        raise Rejected(MALFORMED)
    return Draft(fields, page, quote.strip())


quoted = _quoted  # the summary validator checks its quotes the same way (#243)
