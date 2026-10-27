"""State-secret material never enters the platform (spec 4.3, SEC-01).

Two checks catch it. A declared classification that names a state-secret level is refused at
the form. A document whose own text carries a state-secret marking on a line of its own (a
banner or page header, the way these documents are marked) is refused after extraction.
Matching whole lines keeps ordinary prose that merely uses the word "secret" from tripping it.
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

_NON_LETTERS = re.compile(r"[^a-z]")


def _reduce(value: str) -> str:
    """Lowercase, strip diacritics, and keep letters only: "Slepeni!" and "SLEPENI" match."""
    decomposed = unicodedata.normalize("NFKD", value.lower())
    return _NON_LETTERS.sub("", "".join(c for c in decomposed if not unicodedata.combining(c)))


_DECLARED = frozenset(_reduce(v) for v in DECLARED)
_MARKINGS = frozenset(_reduce(v) for v in MARKINGS)


def is_declared_classified(value: str) -> bool:
    return _reduce(value) in _DECLARED


def find_marking(lines: list[str]) -> str | None:
    """The first line that is only a state-secret marking, or None."""
    for line in lines:
        if len(line) <= 40 and _reduce(line) in _MARKINGS:
            return line
    return None
