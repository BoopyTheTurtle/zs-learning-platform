"""State-secret material never enters the platform (spec 4.3, SEC-01).

Two checks catch it. A declared classification that names a state-secret level is refused at
the form. A document whose own text carries a state-secret marking (a banner or a page header
or footer, the way these documents are marked) is refused after extraction. A marking counts
when it opens or closes a short line, so ordinary prose that merely uses the word stays clear.
The extractors hand over every line they can find: DOCX headers, footers, footnotes, and text
boxes, the HTML title, and the raw lines of PDF and TXT.
Both checks fail closed: when in doubt, a person removes the marking or asks the security
specialists, and uploads again.
"""

import re
import unicodedata

# Placeholder lists: the customer's security specialists confirm the real terms (open question
# O1). Entries are compared after reduction (see `_reduce`), so case and diacritics do not matter.
# Declared values that denote classified material:
DECLARED = (
    "classified",
    "state secret",
    "secret",
    "top secret",
    "cosmic top secret",
    "valsts noslēpums",
    "slepeni",
    "pilnīgi slepeni",
    "sevišķi slepeni",
    "konfidenciāli",
)

# Markings that, alone on a line, show the document is classified:
MARKINGS = (
    "valsts noslēpums",
    "state secret",
    "sevišķi slepeni",
    "pilnīgi slepeni",
    "slepeni",
    "konfidenciāli",
    "top secret",
    "cosmic top secret",
    "nato secret",
    "nato confidential",
    "eu secret",
    "eu top secret",
    "eu confidential",
)

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
# A marking sits in a banner or a page header or footer: a short line. Longer lines are prose.
MAX_MARKING_LINE = 200


def _reduce(value: str) -> str:
    """Lowercase, strip diacritics, and turn every run of other characters into one space:
    "Slepeni!" and "SLEPENI" give "slepeni"; "Top-Secret" gives "top secret"."""
    decomposed = unicodedata.normalize("NFKD", value.lower())
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _NON_ALNUM.sub(" ", stripped).strip()


_DECLARED = frozenset(_reduce(v) for v in DECLARED)
_MARKINGS = tuple(_reduce(v) for v in MARKINGS)


def is_declared_classified(value: str) -> bool:
    return _reduce(value) in _DECLARED


def _carries_marking(line: str) -> bool:
    reduced = _reduce(line)
    return any(
        reduced == marking or reduced.startswith(marking + " ") or reduced.endswith(" " + marking)
        for marking in _MARKINGS
    )


def find_marking(lines: list[str]) -> str | None:
    """The first short line that opens or closes with a state-secret marking, or None. Text
    after the marking is allowed ("SLEPENI - dienesta vajadzībām"), because banners carry it."""
    for line in lines:
        if len(line) <= MAX_MARKING_LINE and _carries_marking(line):
            return line
    return None
