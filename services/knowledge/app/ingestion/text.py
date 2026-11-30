"""Text helpers shared by the extractors and the chunker.

Everything that reaches a chunk passes through `normalize`, so Latvian diacritics arrive in
one form (NFC) whatever the source file used.
"""

import math
import re
import unicodedata

# Characters that carry no meaning in running text: C0/C1 controls (not tab or newline), the soft
# hyphen, zero-width characters, and the byte-order mark.
_JUNK = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f­​‌‍⁠﻿]")
_SPACES = re.compile(r"[ \t  -   　]+")


def normalize(text: str) -> str:
    """NFC, unified line endings, no control characters, single spaces, no trailing blanks."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _JUNK.sub("", text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


# What a broken text layer leaves behind: control codes other than tab, line breaks, and the
# form feed, and the replacement character. Real text holds none.
_CONTROLS = re.compile("[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\ufffd]")


def count_controls(text: str) -> int:
    """Control codes in raw text. A scanner whose font map lost the Latvian letters writes one
    for each lost letter, and `normalize` then drops them without a trace."""
    return len(_CONTROLS.findall(text))


def inline(text: str) -> str:
    """Normalize and flatten to one line."""
    return " ".join(normalize(text).split())


CHARS_PER_TOKEN = 3.5


def estimate_tokens(text: str) -> int:
    """A cheap token estimate. No tokenizer is loaded; 3.5 characters per token errs high for
    Latvian, whose long inflected words split into more tokens than English ones."""
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN)) if text else 0


_LV_LETTERS = set("āčēģīķļņšūžĀČĒĢĪĶĻŅŠŪŽ")
_LV_WORDS = {
    "un",
    "ir",
    "ar",
    "no",
    "uz",
    "par",
    "kā",
    "vai",
    "tas",
    "tā",
    "ka",
    "lai",
    "pie",
    "bet",
}
_EN_WORDS = {"the", "and", "of", "to", "in", "is", "for", "with", "that", "are", "on", "as"}


def detect_language(text: str) -> str:
    """`lv`, `en`, or `und` (undetermined). A small word-and-letter heuristic: the prototype
    handles these two languages, and the uploader can always declare the language."""
    sample = text[:20000].lower()
    words = re.findall(r"[^\W\d_]+", sample)
    if not words:
        return "und"
    lv = sum(w in _LV_WORDS for w in words) + 3 * sum(c in _LV_LETTERS for c in sample) / len(words)
    en = sum(w in _EN_WORDS for w in words)
    if lv == 0 and en == 0:
        return "und"
    return "lv" if lv > en else "en" if en > lv else "und"


_NUMBERED = re.compile(r"^(\d+(?:\.\d+){0,3})[.)]?\s+(\S.{0,78})$")
_BULLET = re.compile(r"^([-*•–]|\d+[.)])\s")


def heading_level(line: str) -> int | None:
    """Guess whether a one-line paragraph is a heading, for sources without style information
    (plain text and PDF). Numbered headings ("2.1 Title") and short all-capital lines count."""
    if not line or len(line) > 80 or line[-1] in ".,;:!?":
        return None
    numbered = _NUMBERED.match(line)
    if numbered and numbered.group(2)[0].isupper():
        return numbered.group(1).count(".") + 1
    letters = [c for c in line if c.isalpha()]
    if len(letters) >= 3 and line == line.upper() and len(line) <= 60:
        return 1
    return None


def paragraphs(text: str) -> list[str]:
    """Split on blank lines. Lines inside a paragraph join with a space, except list items,
    which stay on their own lines."""
    out: list[str] = []
    for raw in re.split(r"\n\s*\n", normalize(text)):
        lines = [line for line in raw.split("\n") if line]
        if not lines:
            continue
        joined = lines[0]
        for line in lines[1:]:
            joined += ("\n" if _BULLET.match(line) else " ") + line
        out.append(joined)
    return out
