"""Citation checks that mirror the answer validator in the spec (section 5.2).

A valid answer cites at least one passage, and every number it cites is a passage it received.
A correct answer also cites a gold passage.
"""

import re

CITATION = re.compile(r"\[\s*(\d+(?:\s*[,;]\s*\d+)*)\s*\]")


def cited_numbers(text: str) -> list[int]:
    seen: list[int] = []
    for match in CITATION.finditer(text):
        for number in re.split(r"\s*[,;]\s*", match.group(1)):
            value = int(number)
            if value not in seen:
                seen.append(value)
    return seen


def strip_citations(text: str) -> str:
    return CITATION.sub(" ", text)


def assess(text: str, n_passages: int, gold_numbers: set[int]) -> dict:
    cited = cited_numbers(text)
    invalid = [c for c in cited if not 1 <= c <= n_passages]
    gold_cited = [c for c in cited if c in gold_numbers]
    return {
        "cited": cited,
        "invalid_numbers": invalid,
        "valid": bool(cited) and not invalid,
        "gold_hit": bool(gold_cited),
        "precision": len(gold_cited) / len(cited) if cited else None,
    }
