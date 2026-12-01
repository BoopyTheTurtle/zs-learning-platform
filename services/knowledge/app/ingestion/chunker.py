"""Structure-aware chunking (spec 5.2).

A chunk never crosses a heading: a heading closes the current chunk and opens the next, and the
chunk keeps the path of headings above it. Inside a section, paragraphs pack into chunks of
roughly 400 to 800 tokens. A paragraph over 800 tokens splits on sentences. When a section needs
more than one chunk, each new chunk repeats the last 10% of the one before, so a fact that
straddles the cut stays whole in at least one chunk.

A numbered unit of a regulation or standard (`app/ingestion/units.py`: pants, punkts, pārejas
noteikumi, pielikums, decimal sections, annexes) closes the chunk the same way, and its number and
title join the heading path. A unit that fits is one chunk. A longer unit splits into windows with
overlap, all with the same path (so each carries the head in its index text) and the same
`unit_id`. Each chunk counts the characters it adds (`core_chars`), so the characters indexed can
be compared with the characters extracted.

Token counts are estimates (`text.estimate_tokens`); no tokenizer is loaded. A short section
yields a short chunk, because mixing two headings in one chunk would give it a wrong path.
"""

import re
from dataclasses import dataclass

from app.ingestion.extractors import Unit
from app.ingestion.text import CHARS_PER_TOKEN, estimate_tokens
from app.ingestion.units import RANK_SUB, UnitStart, heading_id, prepare, unit_start

MIN_TOKENS = 400
TARGET_TOKENS = 600
MAX_TOKENS = 800
OVERLAP_RATIO = 0.10

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+(?=[A-ZĀČĒĢĪĶĻŅŠŪŽ0-9„“\"'(\[])")


@dataclass(frozen=True)
class ChunkDraft:
    ordinal: int  # position in the version, from 0
    text: str
    page_start: int | None
    page_end: int | None
    section_index: int  # 1-based count of sections; text before the first heading is section 1
    heading_path: tuple[str, ...]
    token_estimate: int
    # The unit the chunk belongs to: the ids of the headings above it and of the numbered units
    # inside them, joined by "/". Every window of one unit has the same id.
    unit_id: str = ""
    # Characters other than whitespace that this chunk holds and the one before it does not:
    # the text without the overlap. Their sum is the coverage count.
    core_chars: int = 0


def _split_words(text: str, max_chars: int) -> list[str]:
    parts: list[str] = []
    current = ""
    for word in text.split():
        if len(word) > max_chars:
            # One unbroken token (a base64 blob, a hash list, a URL run) has no place to split
            # on, so cut it at the limit. Nothing may exceed the chunk size.
            if current:
                parts.append(current)
                current = ""
            pieces = [word[i : i + max_chars] for i in range(0, len(word), max_chars)]
            parts.extend(pieces[:-1])
            current = pieces[-1]
            continue
        if current and len(current) + 1 + len(word) > max_chars:
            parts.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        parts.append(current)
    return parts


def split_long(text: str) -> list[str]:
    """Split a paragraph over MAX_TOKENS into pieces of about TARGET_TOKENS, on sentences first."""
    if estimate_tokens(text) <= MAX_TOKENS:
        return [text]
    max_chars = int(TARGET_TOKENS * CHARS_PER_TOKEN)
    sentences: list[str] = []
    for line in text.split("\n"):
        for sentence in _SENTENCE_END.split(line):
            if len(sentence) > max_chars:
                sentences += _split_words(sentence, max_chars)
            else:
                sentences.append(sentence)
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        if current and len(current) + 1 + len(sentence) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def overlap_tail(text: str, tokens: int) -> str:
    """The last `tokens` tokens of `text`, trimmed to start on a sentence or at least a word."""
    wanted = int(tokens * CHARS_PER_TOKEN)
    if wanted < 20 or wanted >= len(text):
        return ""
    tail = text[-wanted:]
    sentence = _SENTENCE_END.search(tail)
    if sentence and len(tail) - sentence.end() >= wanted // 2:
        return tail[sentence.end() :]
    space = tail.find(" ")
    return tail[space + 1 :] if space >= 0 else ""


def non_space(text: str) -> int:
    """Characters other than whitespace: the measure of coverage, which whitespace handling
    (joining lines, splitting on spaces) leaves alone."""
    return sum(1 for ch in text if not ch.isspace())


@dataclass(frozen=True)
class Chunked:
    chunks: list[ChunkDraft]
    heading_chars: int  # non-space characters of headings that sit in some chunk's path
    units: int  # numbered units and sections found


def chunk(units: list[Unit]) -> list[ChunkDraft]:
    return chunk_units(units).chunks


def chunk_units(units: list[Unit]) -> Chunked:
    units, points = prepare(units)
    chunks: list[ChunkDraft] = []
    # (level, title, id, index of the heading unit) of the headings above the current text
    path: list[tuple[int, str, str, int]] = []
    stack: list[
        tuple[int, UnitStart, str]
    ] = []  # (rank, unit, its id part)  # numbered units inside the current heading
    covered: set[int] = set()  # headings that some chunk's path shows
    seen: set[str] = set()  # unit ids met, to count them
    taken: dict[str, int] = {}  # id paths given out, so a repeated number stays distinct

    def distinct(parent: list[str], part: str) -> str:
        """`part`, or `part~2`, `part~3` when the same number repeats under the same parent
        (a numbering that restarts), so two units never share an id."""
        key = "/".join([*parent, part])
        taken[key] = taken.get(key, 0) + 1
        return part if taken[key] == 1 else f"{part}~{taken[key]}"

    headings = 0  # headings seen so far
    preamble = False  # text came before the first heading
    pieces: list[tuple[str, int | None]] = []  # (text, page) of the chunk being built
    fresh = False  # the chunk holds text not already in the previous chunk
    tokens = 0
    core = 0  # non-space characters added since the last chunk

    def unit_id() -> str:
        parts = [entry[2] for entry in path] + [ident for _, _, ident in stack]
        return "/".join(parts) or "preamble"

    def emit() -> str:
        nonlocal core
        text = "\n\n".join(piece for piece, _ in pieces)
        pages = [page for _, page in pieces if page is not None]
        covered.update(entry[3] for entry in path)
        current = unit_id()
        seen.add(current)
        chunks.append(
            ChunkDraft(
                ordinal=len(chunks),
                text=text,
                page_start=min(pages) if pages else None,
                page_end=max(pages) if pages else None,
                section_index=max(1, headings + (1 if preamble else 0)),
                heading_path=tuple(entry[1] for entry in path)
                + tuple(start.label for _, start, _ in stack),
                token_estimate=estimate_tokens(text),
                unit_id=current,
                core_chars=core,
            )
        )
        core = 0
        return text

    def close_section() -> None:
        nonlocal pieces, fresh, tokens
        if fresh:
            emit()
        pieces, fresh, tokens = [], False, 0

    def close_for_size() -> None:
        nonlocal pieces, fresh, tokens
        text = emit()
        page = pieces[-1][1]
        tail = overlap_tail(text, int(estimate_tokens(text) * OVERLAP_RATIO))
        pieces = [(tail, page)] if tail else []
        fresh, tokens = False, estimate_tokens(tail) if tail else 0

    heading_chars: dict[int, int] = {}
    for number, unit in enumerate(units):
        if unit.kind == "heading":
            close_section()
            stack.clear()
            while path and path[-1][0] >= unit.level:
                path.pop()
            path.append(
                (
                    unit.level,
                    unit.text,
                    distinct([entry[2] for entry in path], heading_id(unit.text)),
                    number,
                )
            )
            heading_chars[number] = non_space(unit.text)
            headings += 1
            continue
        preamble = preamble or headings == 0
        start = unit_start(unit.text, points=points)
        if start is not None and start.rank == RANK_SUB:
            # An apakšpunkts stays in its point. It is the preferred place to cut a long one.
            if fresh and tokens >= MIN_TOKENS:
                close_for_size()
        elif start is not None:
            close_section()
            while stack and stack[-1][0] >= start.rank:
                stack.pop()
            stack.append(
                (
                    start.rank,
                    start,
                    distinct([e[2] for e in path] + [i for _, _, i in stack], start.id),
                )
            )
        for piece in split_long(unit.text):
            size = estimate_tokens(piece)
            while pieces and (
                tokens + size > MAX_TOKENS
                or (tokens + size > TARGET_TOKENS and tokens >= MIN_TOKENS)
            ):
                if fresh:
                    close_for_size()
                else:  # only the overlap is left, and the new piece will not fit beside it
                    pieces, tokens = [], 0
            pieces.append((piece, unit.page))
            tokens += size
            core += non_space(piece)
            fresh = True
    close_section()
    return Chunked(
        chunks=chunks,
        heading_chars=sum(size for number, size in heading_chars.items() if number in covered),
        units=len(seen),
    )
