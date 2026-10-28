"""The answer validator (AST-02, RAG-05, ADR-0011).

The model never writes the answer. It picks quotes, and this module accepts an answer only when
every quote is a verbatim piece of a passage the model received and the answer has at least one
quote. Whatever else the model wrote (greetings, paraphrases, instructions it was talked into)
is dropped and never reaches a caller.

Model output format, one line per quote:

    [2] «exact text copied from passage 2»

or the single word NO_ANSWER.
"""

import re
import unicodedata
from dataclasses import dataclass

NO_ANSWER = "NO_ANSWER"
LINE = re.compile(r"^\s*\[(\d{1,3})\]\s*[«\"“„'](.+?)[»\"”“'’]?\s*$", re.DOTALL)
MIN_QUOTE_CHARS = 20
MAX_QUOTE_CHARS = 1200
MAX_QUOTES = 5


class InvalidAnswer(Exception):
    """The answer failed validation; `why` is a short code for logs and tests."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Quote:
    passage_index: int  # 0-based index into the passages the model received
    text: str  # the exact span of the passage text


def squash(text: str) -> str:
    """NFC and single spaces, so line breaks inside a passage do not break a match."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def is_no_answer(output: str) -> bool:
    return output.strip().strip(".").strip() == NO_ANSWER


def validate(output: str, passages: list[str]) -> list[Quote]:
    """Return the validated quotes in order, or raise InvalidAnswer.

    A line that is not a quote line is ignored. A quote line fails the whole answer when it cites
    a passage the model did not receive, is too short or too long, or is not a verbatim part of
    the cited passage. An answer with no valid quote fails too.
    """
    squashed = [squash(p) for p in passages]
    quotes: list[Quote] = []
    for raw in output.splitlines():
        match = LINE.match(raw)
        if not match:
            continue
        number, claimed = int(match.group(1)), squash(match.group(2))
        if not 1 <= number <= len(passages):
            raise InvalidAnswer("cites_unknown_passage")
        if not MIN_QUOTE_CHARS <= len(claimed) <= MAX_QUOTE_CHARS:
            raise InvalidAnswer("quote_length")
        if claimed not in squashed[number - 1]:
            raise InvalidAnswer("quote_not_verbatim")
        quote = Quote(number - 1, claimed)
        if quote not in quotes:
            quotes.append(quote)
    if not quotes:
        raise InvalidAnswer("no_citation")
    if len(quotes) > MAX_QUOTES:
        raise InvalidAnswer("too_many_quotes")
    return quotes
