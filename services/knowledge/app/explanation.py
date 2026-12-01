"""The explanation validator (AST-03, ADR-0011, ticket #222).

In explanation mode the model writes its quotes as always and, after a line that holds only the
word EXPLANATION, up to five sentences. A sentence is model text, so it reaches a caller only
when it is tied to validated quotes:

1. It ends with, or holds, at least one marker `[n]`, the number of a passage.
2. Every marker names a passage that has at least one validated quote in the answer.
3. With the markers taken out, the text is not empty and holds no square bracket: nothing that
   reads as a marker is left in what the caller sees.
4. The text is at most MAX_SENTENCE_CHARS long. Control characters are stripped first.
5. Every run of digits in the text occurs, as a whole run, in one of the quotes the sentence
   cites. A sentence cannot introduce a number (a count, a date, a paragraph number, a dose)
   that its quotes do not hold. This stands in for a check on proper names, which no simple
   rule can make.

One failing sentence fails the explanation, and the answer falls back to quotes mode: the
quotes still stand, the model's prose is dropped. Sentences after the fifth are dropped.
"""

import re
import unicodedata
from dataclasses import dataclass

from app.validator import Quote

SEPARATOR = "EXPLANATION"
_SEPARATOR_LINE = re.compile(rf"^[\s#*:=-]*{SEPARATOR}[\s#*:=-]*$")
MARKER = re.compile(r"\[(\d{1,3})\]")
DIGITS = re.compile(r"\d+")
# A list sign the model put in front of a sentence. A leading number stays: `5. pants` is text.
_LEAD = re.compile(r"^\s*[-*•–]\s+")
_SPACE_BEFORE_MARK = re.compile(r"\s+([.,;:!?])")
MAX_SENTENCES = 5
MAX_SENTENCE_CHARS = 400


class InvalidExplanation(Exception):
    """The explanation failed validation; `why` is a short code for logs and tests."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Sentence:
    text: str  # plain text, without markers
    markers: tuple[int, ...]  # citation markers (1-based positions in the validated quotes)


def split(output: str) -> tuple[str, list[str]]:
    """The quotes part and the lines after the EXPLANATION line. Without that line the whole
    output is the quotes part."""
    lines = output.splitlines()
    for at, line in enumerate(lines):
        if _SEPARATOR_LINE.match(line):
            return "\n".join(lines[:at]), lines[at + 1 :]
    return output, []


def clean(line: str) -> str:
    """No control, format, or private-use characters; NFC; single spaces."""
    kept = "".join(
        " " if ch in "\t\r\n" else ch
        for ch in unicodedata.normalize("NFC", line)
        if ch in "\t\r\n" or unicodedata.category(ch)[0] != "C"
    )
    return " ".join(kept.split())


def explain(lines: list[str], quotes: list[Quote]) -> list[Sentence]:
    """The validated sentences, or InvalidExplanation. `quotes` are the validated quotes in
    citation order: the quote at position i has the citation marker i + 1."""
    by_passage: dict[int, list[int]] = {}
    for marker, quote in enumerate(quotes, start=1):
        by_passage.setdefault(quote.passage_index + 1, []).append(marker)
    sentences: list[Sentence] = []
    for raw in lines:
        line = _LEAD.sub("", clean(raw))
        if not line:
            continue
        if len(sentences) == MAX_SENTENCES:
            break
        numbers = list(dict.fromkeys(int(n) for n in MARKER.findall(line)))
        text = _SPACE_BEFORE_MARK.sub(r"\1", " ".join(MARKER.sub(" ", line).split()))
        if not numbers:
            raise InvalidExplanation("sentence_without_marker")
        if any(number not in by_passage for number in numbers):
            raise InvalidExplanation("marker_without_quote")
        if not any(ch.isalnum() for ch in text) or "[" in text or "]" in text:
            raise InvalidExplanation("marker_in_text")
        if len(text) > MAX_SENTENCE_CHARS:
            raise InvalidExplanation("sentence_length")
        markers = tuple(dict.fromkeys(m for number in numbers for m in by_passage[number]))
        quoted = {run for m in markers for run in DIGITS.findall(quotes[m - 1].text)}
        if any(run not in quoted for run in DIGITS.findall(text)):
            raise InvalidExplanation("number_not_in_quote")
        sentences.append(Sentence(text, markers))
    if not sentences:
        raise InvalidExplanation("no_sentence")
    return sentences
