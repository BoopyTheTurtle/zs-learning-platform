"""A light Latvian suffix stemmer for keyword search (RAG-03, AST-07, #267).

Plain code, a table of endings, no model. It strips one case ending from a noun or an adjective,
so `tiesa`, `tiesas`, `tiesai`, `tiesu` and `tiesā` share the stem `ties`. Derivational suffixes
stay: `tiesība` keeps `-ība`, so its stem `tiesīb` differs from `ties`, and `tiesa` does not match
`tiesības`. The stem keeps at least three letters.

The stemmer works on folded text (diacritics removed, case folded: `fold` in `app.scope`), so the
endings below are written without diacritics, and `ām` is `am`. Index and query pass through the
same function, so a query typed without Latvian letters meets the same stems.
"""

import re

from app.scope import fold

MIN_STEM = 3

# Case and number endings of nouns and adjectives, folded. The longest ending that leaves a stem
# of MIN_STEM letters or more is cut; one ending only. The definite adjective endings come first
# in spirit (`-ajam`, `-ajai`) and win by length.
ENDINGS = (
    # definite adjectives
    "ajiem",
    "ajam",
    "ajai",
    "ajas",
    "ajos",
    # plural and long forms
    "iem",
    "ies",
    "ams",
    "ami",
    "ais",
    "ajs",
    # dative, locative, genitive, accusative, nominative
    "am",
    "ai",
    "as",
    "es",
    "os",
    "is",
    "us",
    "ie",
    "ei",
    "em",
    "ij",
    "s",
    "a",
    "e",
    "i",
    "u",
)
_BY_LENGTH = tuple(sorted(ENDINGS, key=lambda ending: (-len(ending), ending)))

WORD = re.compile(r"[^\W_]+")


def stem(word: str) -> str:
    """The stem of one folded word. Words with a digit, and words too short to lose an ending
    and keep three letters, come back unchanged."""
    if any(ch.isdigit() for ch in word):
        return word
    for ending in _BY_LENGTH:
        if word.endswith(ending) and len(word) - len(ending) >= MIN_STEM:
            return word[: -len(ending)]
    return word


def stem_text(text: str) -> str:
    """The stems of the words of `text`, folded, joined by single spaces. This is what the
    stemmed keyword vector is built from."""
    return " ".join(stem(word) for word in WORD.findall(fold(text)))
