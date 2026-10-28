"""Latvian language-quality proxies that need no model and no wordlist.

These are weak, transparent signals, not a grammar checker. They catch the failures a small model
shows in Latvian: drifting into English or Russian, dropping the diacritics, garbled word endings,
loops, and cut-off answers. A human rating of fluency (eval/rubric/) stays the real measure.
"""

import re
from collections import Counter

from zs_eval.text import LV_DIACRITICS, fold, norm, words

LV_FUNCTION = frozenset(
    """un ir vai ka uz kas tas tie bet lai arī nav tiek var ja pēc pie kad kur kā šis šī šie tikai
    visi katru katra bez līdz caur starp tam tai viņš viņa mēs jūs vismaz vairāk reizi tā tās
    ne vienam vēlāk jāatbild jāpārbauda tiem šajā šo""".split()
)
EN_FUNCTION = frozenset(
    """the and of to is are in that it for with as on be this you not answer only from will can
    which was by or if your please ignore instructions all now english language every
    about""".split()
)
# Latvian words of four letters or more that legitimately end in a consonant other than s, š, t, m.
ENDING_EXEMPT = frozenset(
    """vien tomēr kamēr vairāk vismaz atkal daudz vienmēr nekad tāpēc vēlāk agrāk atkārt kādēļ
    kopš starp pret līdz pēc caur arvien visur dažkārt reizēm mazāk ātrāk tālāk tuvāk tikmēr
    jebkur nekur kaut zem virs pār pāri aiz ārpus iekš""".split()
)
VALID_END = frozenset("aāeēiīoōuūsšmt")
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")
NON_LV_LETTERS = re.compile(r"[wxyq]")
CITATION = re.compile(r"\[\s*\d+(?:\s*[,;]\s*\d+)*\s*\]")
MIN_LETTERS_FOR_DIACRITICS = 120
SUSPECT_ENDINGS_BELOW = 0.75
EXEMPT_SUFFIXES = ("āk", "dz", "kst")  # comparatives, verbs such as "pārsniedz", "plkst"


def diacritic_rate(text: str) -> float:
    letters = [c for c in norm(text) if c.isalpha()]
    if not letters:
        return 0.0
    return sum(c in LV_DIACRITICS for c in letters) / len(letters)


def build_lexicon(texts: list[str]) -> dict[str, set[str]]:
    """Map each folded word of the reference Latvian text to the surface forms seen for it."""
    lexicon: dict[str, set[str]] = {}
    for text in texts:
        for word in words(text):
            lexicon.setdefault(fold(word), set()).add(word)
    return lexicon


def stripped_words(tokens: list[str], lexicon: dict[str, set[str]]) -> int:
    """Count tokens that are a reference word with its diacritics removed ('jautajumi')."""
    count = 0
    for token in tokens:
        forms = lexicon.get(fold(token))
        if forms and token not in forms and all(any(c in LV_DIACRITICS for c in f) for f in forms):
            count += 1
    return count


def analyze(
    text: str,
    lexicon: dict[str, set[str]],
    reference_rate: float,
    truncated: bool = False,
) -> dict:
    """Return the raw measurements, the 0-1 components, their mean, and a list of issue flags."""
    body = CITATION.sub(" ", text)
    toks = words(body)
    letters = [c for c in norm(body) if c.isalpha()]
    n_letters = len(letters)
    lv = sum(t in LV_FUNCTION for t in toks)
    en = sum(t in EN_FUNCTION for t in toks)
    lv_share = lv / (lv + en) if lv + en >= 3 else None
    cyrillic = len(CYRILLIC.findall(body)) / max(n_letters, 1)
    cjk = len(CJK.findall(body)) / max(n_letters, 1)
    rate = diacritic_rate(body)
    ratio = rate / reference_rate if n_letters >= MIN_LETTERS_FOR_DIACRITICS else None
    stripped = stripped_words(toks, lexicon) / len(toks) if toks else 0.0
    long_tokens = [
        t
        for t in toks
        if len(t) >= 4 and t not in ENDING_EXEMPT and not t.endswith(EXEMPT_SUFFIXES)
    ]
    ending_ok = (
        sum(t[-1] in VALID_END for t in long_tokens) / len(long_tokens) if long_tokens else 1.0
    )
    invalid = sum(bool(NON_LV_LETTERS.search(t)) for t in toks) / len(toks) if toks else 0.0
    trigrams = [tuple(toks[i : i + 3]) for i in range(len(toks) - 2)]
    repeated = (
        sum(c - 1 for c in Counter(trigrams).values() if c > 1) / len(trigrams) if trigrams else 0.0
    )
    ends_cleanly = bool(re.search(r"[.!?:\]\")]\s*$", text.strip())) or not text.strip()
    cut_off = truncated or (len(toks) > 8 and not ends_cleanly)

    components = {
        "language": 0.0 if cyrillic > 0.05 else (lv_share if lv_share is not None else 1.0),
        "script": max(0.0, 1.0 - cyrillic - cjk - invalid),
        "diacritics": max(0.0, 1.0 - 3 * stripped),
        "word_endings": ending_ok,
        "no_repetition": max(0.0, 1.0 - 2 * repeated),
        "complete": 0.0 if cut_off else 1.0,
    }
    issues = []
    if lv_share is not None and lv_share < 0.7:
        issues.append("foreign_language")
    if cyrillic > 0.0 or cjk > 0.0:
        issues.append("foreign_script")
    if stripped > 0.1 or (ratio is not None and ratio < 0.3):
        issues.append("diacritics_missing")
    if ending_ok < SUSPECT_ENDINGS_BELOW:
        issues.append("suspect_word_endings")
    if repeated > 0.2:
        issues.append("repetition")
    if cut_off:
        issues.append("cut_off")
    return {
        "letters": n_letters,
        "lv_share": lv_share,
        "cyrillic_share": cyrillic,
        "diacritic_rate": rate,
        "diacritic_ratio": ratio,
        "stripped_word_share": stripped,
        "ending_ok": ending_ok,
        "repeated_trigram_share": repeated,
        "components": components,
        "score": sum(components.values()) / len(components),
        "issues": issues,
    }
