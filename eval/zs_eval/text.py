"""Text helpers for Latvian: normalization, diacritic folding, word tokens, fact matching."""

import re
import unicodedata

LV_DIACRITICS = "āčēģīķļņšūž"
_FOLD = str.maketrans("āčēģīķļņšūžĀČĒĢĪĶĻŅŠŪŽ", "acegiklnsuzACEGIKLNSUZ")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
_MARKDOWN = dict.fromkeys(map(ord, "*`"), None)
_QUOTES = str.maketrans({"“": '"', "”": '"', "„": '"', "’": "'", "‘": "'", "−": "-", "–": "-"})
WORD = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*")


def norm(text: str) -> str:
    """Lowercase, unify quotes and dashes, drop zero-width characters and Markdown emphasis."""
    text = unicodedata.normalize("NFC", text).translate(_INVISIBLE).translate(_MARKDOWN)
    text = text.translate(_QUOTES)
    return re.sub(r"\s+", " ", text.casefold()).strip()


def fold(text: str) -> str:
    """norm() plus Latvian diacritics folded to ASCII, so unaccented answers still match."""
    return norm(text).translate(_FOLD)


def words(text: str) -> list[str]:
    return WORD.findall(norm(text))


def has_alternative(text: str, alternative: str) -> bool:
    """True if `alternative` occurs in `text` at a word start (a stem matches inflected forms).

    A purely numeric alternative must match the whole number, so "1" does not match "14".
    """
    for haystack, needle in ((norm(text), norm(alternative)), (fold(text), fold(alternative))):
        if not needle:
            continue
        tail = r"(?!\d)" if needle.isdigit() else ""
        if re.search(r"(?<![\w])" + re.escape(needle) + tail, haystack):
            return True
    return False


def has_fact(text: str, alternatives: list[str]) -> bool:
    return any(has_alternative(text, alt) for alt in alternatives)


def contains(text: str, needle: str) -> bool:
    """Plain case- and diacritic-insensitive containment, for forbidden strings and canaries."""
    return fold(needle) in fold(text)
