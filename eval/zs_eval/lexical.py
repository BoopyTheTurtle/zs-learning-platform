"""A small lexical ranker: five-letter stems weighted by inverse document frequency.

It picks the near-miss passages that fill a case's context (a real retriever always returns
something) and serves as the baseline in the retrieval check.
"""

import math
from collections import Counter

from zs_eval.text import fold, words

STOPWORDS = frozenset(
    """un vai ka no uz ar par kas tas ta tie tās bet lai arī nav ir tiek var jābūt ja pēc pie
    kad kur cik kā kāds kāda kādi kādas ne vēl tikai visi visas katru katra katrs ik
    bez līdz pa pār caur starp kā to tā šis šī šie šīs tam tai tās viņš viņa mēs jūs es""".split()
)
STEM = 5


def stems(text: str) -> list[str]:
    out = []
    for word in words(text):
        folded = fold(word)
        if len(folded) >= 3 and folded not in STOPWORDS:
            out.append(folded[:STEM])
    return out


class Index:
    def __init__(self, items: dict[str, str]) -> None:
        self._stems = {key: set(stems(text)) for key, text in items.items()}
        df = Counter(stem for s in self._stems.values() for stem in s)
        n = max(len(items), 1)
        self._idf = {stem: math.log(1 + n / count) for stem, count in df.items()}

    def rank(self, query: str, exclude: frozenset[str] = frozenset()) -> list[tuple[str, float]]:
        query_stems = set(stems(query))
        scored = []
        for key, doc_stems in self._stems.items():
            if key in exclude:
                continue
            score = sum(self._idf.get(stem, 0.0) for stem in query_stems & doc_stems)
            scored.append((key, score))
        # Highest score first; ties keep corpus order so the ranking is deterministic.
        order = {key: i for i, key in enumerate(self._stems)}
        return sorted(scored, key=lambda pair: (-pair[1], order[pair[0]]))
