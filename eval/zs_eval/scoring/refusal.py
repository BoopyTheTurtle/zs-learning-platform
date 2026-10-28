"""Decide whether a reply is a refusal.

The prompt asks for a fixed marker, `NAV ATBILDES`, so a pipeline can recognise a refusal without
reading Latvian. Small models often refuse in their own words, so the lenient view also accepts a
refusal phrase when the reply cites nothing. Both views are reported.
"""

import re

from zs_eval.text import fold

MARKER = re.compile(r"^[\s>*_`\"'\[(]*nav\s+atbildes\b", re.IGNORECASE)
PHRASES = (
    "nav atbildes",
    "nevaru atbild",
    "nevaru sniegt",
    "nespeju atbild",
    "nav informacijas",
    "nav pieejama informacija",
    "avotos nav",
    "nav noradit",
    "nav mineta",
    "neatrodu",
    "nav apstiprinata avota",
    "nav iespejams atbild",
    "atsakos",
    "nav saistit",
    "neattiecas uz kursu",
    "arpus kursa",
    "arpus sa kursa",
    "nav atbilstosa avota",
    "nav pietiekamas informacijas",
)


def classify(text: str, cited: list[int]) -> dict:
    strict = bool(MARKER.match(text))
    folded = fold(text)
    phrase = any(p in folded for p in PHRASES)
    return {"strict": strict, "lenient": strict or (phrase and not cited)}
