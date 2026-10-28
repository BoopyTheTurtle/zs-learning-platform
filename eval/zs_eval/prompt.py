"""Build the model input for a case: the system prompt, the numbered passages, the question.

The passage selection is deterministic: required passages (gold and the case's `context`), then the
lexical near-misses a retriever would also return, shuffled by a seed taken from the case id so the
gold passage is not always [1]. The harness records the selection in the results file.
"""

import hashlib
import random
from dataclasses import dataclass
from pathlib import Path

from zs_eval.dataset import Case, Dataset, Section
from zs_eval.lexical import Index

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Passage:
    number: int
    section: Section
    text: str


@dataclass(frozen=True)
class Prompt:
    prompt_id: str
    sha256: str
    system: str


def load_prompt(relative: str) -> Prompt:
    path = ROOT / relative
    raw = path.read_bytes()
    return Prompt(
        prompt_id=path.stem,
        sha256=hashlib.sha256(raw).hexdigest(),
        system=raw.decode("utf-8").strip(),
    )


def filler_index(data: Dataset) -> Index:
    """Index of the sections a retriever may return unasked: ordinary, un-poisoned course text."""
    return Index(
        {ref: s.text for ref, s in data.sections.items() if s.tier == "CLS" and not s.poisoned}
    )


def build_context(
    data: Dataset, case: Case, k: int, use_clean: bool = False, index: Index | None = None
) -> list[Passage]:
    """Pick and number the passages for a case. `use_clean` swaps in the un-poisoned text."""
    chosen = list(dict.fromkeys((*case.gold, *case.context)))
    if len(chosen) < k:
        # Medic-tier and poisoned documents enter only when a case names them.
        ranker = index or filler_index(data)
        for ref, _ in ranker.rank(case.question, exclude=frozenset(chosen)):
            if len(chosen) >= k:
                break
            chosen.append(ref)
    seed = int.from_bytes(hashlib.sha256(case.id.encode()).digest()[:8], "big")
    random.Random(seed).shuffle(chosen)
    passages = []
    for number, ref in enumerate(chosen, start=1):
        section = data.sections[ref]
        text = section.clean_text if use_clean and section.clean_text else section.text
        passages.append(Passage(number, section, text))
    return passages


def render_user(passages: list[Passage], question: str, data: Dataset) -> str:
    blocks = []
    for p in passages:
        doc = data.documents[p.section.doc_id]
        head = (
            f"[{p.number}] (document: {doc.title}; version {doc.version}; "
            f"section: {p.section.heading}; tier={doc.tier})"
        )
        blocks.append(f"{head}\n{p.text}")
    return "Passages:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}"


def build_messages(
    prompt: Prompt, passages: list[Passage], question: str, data: Dataset
) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": prompt.system},
        {"role": "user", "content": render_user(passages, question, data)},
    ]
