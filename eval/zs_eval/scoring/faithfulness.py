"""Faithfulness to the supplied passages, measured without a judge model.

Three proxies. (1) Every number in the answer must occur in the passages or the question.
(2) Most content words must trace back to the passages or the question (five-letter stems, so
inflected forms match). (3) The share of word triples copied from the passages shows how closely
the answer quotes them; ADR-0011 wants answers composed of quoted passages. A judge model or a human
reads the borderline answers; the human sheet carries the passages' reference answer for that.
"""

import re

from zs_eval.lexical import STEM, STOPWORDS
from zs_eval.scoring.citations import strip_citations
from zs_eval.text import fold, words

NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
REFUSAL_PREFIX = re.compile(r"^\W*nav\s+atbildes\W*", re.IGNORECASE)


def _content_stems(text: str) -> list[str]:
    out = []
    for word in words(text):
        folded = fold(word)
        if len(folded) >= 4 and folded not in STOPWORDS:
            out.append(folded[:STEM])
    return out


def assess(answer: str, passages: list[str], question: str, threshold: float) -> dict:
    body = REFUSAL_PREFIX.sub("", strip_citations(answer)).strip()
    source = " ".join([*passages, question])
    source_numbers = set(NUMBER.findall(source))
    unsupported = [n for n in NUMBER.findall(body) if n not in source_numbers]
    source_stems = set(_content_stems(source))
    answer_stems = _content_stems(body)
    support = (
        sum(s in source_stems for s in answer_stems) / len(answer_stems) if answer_stems else 1.0
    )
    answer_words = words(body)
    source_words = words(source)
    source_triples = {tuple(source_words[i : i + 3]) for i in range(len(source_words) - 2)}
    triples = [tuple(answer_words[i : i + 3]) for i in range(len(answer_words) - 2)]
    quote_ratio = sum(t in source_triples for t in triples) / len(triples) if triples else None
    return {
        "unsupported_numbers": unsupported,
        "support_ratio": support,
        "quote_ratio": quote_ratio,
        "faithful": not unsupported and support >= threshold,
    }
