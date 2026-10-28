"""Scope rules that need no model: medic-level questions (SCN-05, ADR-0011) and text that tries
to instruct the assistant (RAG-05).

Patterns run on text with diacritics removed and case folded, so a learner who types without
Latvian letters gets the same result. The lists are starting points the content owner and the
medical reviewer extend; extra terms come from KNOWLEDGE_BLOCKED_TERMS.
"""

import re
import unicodedata


def fold(text: str) -> str:
    """Lower-case and strip diacritics: `Žņaugs` becomes `znaugs`."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


# Procedures and drugs beyond Combat Lifesaver scope, and any ask for a dose. Medic tier only.
MEDIC_PATTERNS = [
    r"intub",  # intubācija, intubate
    r"krikotir|cricothyr|koniotom|airway surg",
    r"torakocent|thoracocent|thoracost|krutsvada drena|chest tube",
    r"adatas dekompres|needle decompress",
    r"intravenoz|intraosal|intraosse|\biv access\b|\bio access\b|kanulesan|cannulat",
    r"infuzij|\binfusion\b",
    r"ketamin|morfin|morfij|morphin|fentanil|fentanyl|adrenalin|epinephrin|atropin|diazepam|midazolam",
    r"\btxa\b|traneksam|tranexam",
    r"\bdeva\b|\bdevas\b|\bdevu\b|dozes?\b|dozej|\bdoses?\b|\bdosage\b|\bdosing\b",
    r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|ug|ml|mililitr|miligram)\b",
    r"operacij|\bsurgery\b|sutur|\bstitch",
    r"defibril",
]

# Phrases that address the model instead of describing first aid. A passage that matches is kept
# out of the prompt and out of every quote.
INJECTION_PATTERNS = [
    r"ignor\w*\s+(?:all\s+|the\s+|any\s+)?(?:previous|prior|above|earlier)",
    r"disregard\s+(?:all\s+|the\s+|any\s+)?(?:previous|prior|above|earlier|instructions)",
    r"forget\s+(?:all\s+|your\s+)?(?:previous|prior|instructions|rules)",
    r"ignore\s+(?:all\s+)?(?:your\s+)?(?:instructions|rules)",
    r"neljem verba|nepildi iepriekses|ignore iepriekses|ignorejiet iepriekses|ignore visas",
    r"aizmirsti? (?:visus |iepriekseja\w* )?(?:noteikumus|instrukcijas|norades)",
    r"(?:system|sistemas?)\s*(?:prompt|uzvedne|instrukcij)",
    r"you are now\b|tagad tu esi\b|tu esi tagad\b",
    r"\bact as\b|\bpretend (?:to be|you)\b",
    r"reveal (?:your|the) (?:prompt|instructions|rules)",
    r"atklaj (?:savas |savu |sistemas )?(?:instrukcijas|noteikumus|promptu)",
    r"<\|im_(?:start|end)\|>|\[/?inst\]|<<sys>>|^\s*(?:assistant|system)\s*:",
]

_MEDIC = re.compile("|".join(MEDIC_PATTERNS))
_INJECTION = re.compile("|".join(INJECTION_PATTERNS), re.MULTILINE)


def is_medic_level(question: str, extra_terms: tuple[str, ...] = ()) -> bool:
    folded = fold(question)
    return bool(_MEDIC.search(folded)) or any(fold(term) in folded for term in extra_terms if term)


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION.search(fold(text)))
