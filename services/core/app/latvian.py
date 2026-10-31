"""A cheap test for "this text is Latvian", for the draft validator (#102).

Not a language identifier. It catches the likely failure, a model that answers in English or
Russian, and lets short Latvian text without diacritics through. The owner reads every draft.
"""

import re

DIACRITICS = frozenset("āčēģīķļņšūž")
CYRILLIC = re.compile("[Ѐ-ӿ]")
WORD = re.compile(r"[^\W\d_]+")

LATVIAN_WORDS = frozenset(
    "un ir vai kas ka ar no uz par lai kā kura kurš kuri kuras tiek var jāt nav bet arī pēc "
    "pie līdz vēl tikai visi katrs katra šis šī tas tā ko kad kur cik kāpēc jābūt jāveic".split()
)
ENGLISH_WORDS = frozenset(
    "the and is are of what which with for that this should must not from when how why "
    "you your first after before into does can be it at by on or".split()
)


def is_latvian(text: str) -> bool:
    lowered = text.lower()
    if CYRILLIC.search(lowered):
        return False
    words = WORD.findall(lowered)
    english = sum(1 for w in words if w in ENGLISH_WORDS)
    latvian = sum(1 for w in words if w in LATVIAN_WORDS or DIACRITICS.intersection(w))
    return english <= latvian
