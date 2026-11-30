"""The answer validator (AST-02, RAG-05, ADR-0011).

The model never writes the answer. It picks quotes, and this module keeps a quote only when it is
a verbatim piece of a passage the model received. A quote that fails is dropped; the answer
stands on the quotes that pass and fails when none does. Whatever else the model wrote
(greetings, paraphrases, instructions it was talked into) is dropped and never reaches a caller.

Model output format, one entry per quote:

    [2] «exact text copied from passage 2»

or the single word NO_ANSWER. A quote may run over several lines, such as the items of one list:
it ends at the closing mark.
"""

import re
import unicodedata
from dataclasses import dataclass

NO_ANSWER = "NO_ANSWER"
_OPENERS = "«\"“„'"
_CLOSERS = "»\"”“'’"
# A whole quote on one line; the closing mark may be missing.
LINE = re.compile(rf"^\s*\[(\d{{1,3}})\]\s*[{_OPENERS}](.+?)[{_CLOSERS}]?\s*$", re.DOTALL)
# The first line of a quote that goes on: everything after the opening mark.
START = re.compile(rf"^\s*\[\d{{1,3}}\]\s*[{_OPENERS}](.*)$")
ENTRY = re.compile(r"^\s*\[\d{1,3}\]")
CLOSED = re.compile(rf"[{_CLOSERS}]\s*$")
MIN_QUOTE_CHARS = 8  # a short list item is a valid quote
MAX_QUOTE_CHARS = 1200
MAX_QUOTES = 5
MAX_QUOTE_LINES = 12  # how far a quote may run before its closing mark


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


def claims(output: str) -> list[tuple[int, str]]:
    """Every (passage number, quoted text) the output holds, in order. A quote that opens on one
    line and closes on a later one is read whole. A quote that never closes, or that a new entry
    interrupts, is read as its first line. Lines that belong to no quote are ignored."""
    lines = output.splitlines()
    found: list[tuple[int, str]] = []
    at = 0
    while at < len(lines):
        raw = lines[at]
        at += 1
        match = LINE.match(raw)
        if not match:
            continue
        number, quoted = int(match.group(1)), match.group(2)
        if not CLOSED.search(raw):
            for end in range(at, min(at + MAX_QUOTE_LINES, len(lines))):
                if ENTRY.match(lines[end]):
                    break
                if CLOSED.search(lines[end]):
                    whole = "\n".join([START.match(raw).group(1), *lines[at : end + 1]])
                    quoted = CLOSED.sub("", whole)
                    at = end + 1
                    break
        found.append((number, squash(quoted)))
    return found


def validate(output: str, passages: list[str]) -> list[Quote]:
    """Return the valid quotes in order, or raise InvalidAnswer when there is none.

    A quote is dropped when it cites a passage the model did not receive, is too short or too
    long, or is not a verbatim part of the cited passage. With no valid quote the answer fails,
    and `why` names the first fault. At most MAX_QUOTES quotes are kept; later ones are dropped.
    """
    squashed = [squash(p) for p in passages]
    quotes: list[Quote] = []
    faults: list[str] = []
    for number, claimed in claims(output):
        if not 1 <= number <= len(passages):
            faults.append("cites_unknown_passage")
        elif not MIN_QUOTE_CHARS <= len(claimed) <= MAX_QUOTE_CHARS:
            faults.append("quote_length")
        elif claimed not in squashed[number - 1]:
            faults.append("quote_not_verbatim")
        else:
            quote = Quote(number - 1, claimed)
            if quote not in quotes:
                quotes.append(quote)
    if not quotes:
        raise InvalidAnswer(faults[0] if faults else "no_citation")
    return quotes[:MAX_QUOTES]
