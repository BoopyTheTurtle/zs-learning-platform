"""Structure-aware chunking (spec 5.2).

A chunk never crosses a heading: a heading closes the current chunk and opens the next, and the
chunk keeps the path of headings above it. Inside a section, paragraphs pack into chunks of
roughly 400 to 800 tokens. A paragraph over 800 tokens splits on sentences. When a section needs
more than one chunk, each new chunk repeats the last 10% of the one before, so a fact that
straddles the cut stays whole in at least one chunk.

Token counts are estimates (`text.estimate_tokens`); no tokenizer is loaded. A short section
yields a short chunk, because mixing two headings in one chunk would give it a wrong path.
"""

import re
from dataclasses import dataclass

from app.ingestion.extractors import Unit
from app.ingestion.text import CHARS_PER_TOKEN, estimate_tokens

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


def chunk(units: list[Unit]) -> list[ChunkDraft]:
    chunks: list[ChunkDraft] = []
    path: list[tuple[int, str]] = []  # (level, title) of the headings above the current text
    headings = 0  # headings seen so far
    preamble = False  # text came before the first heading
    pieces: list[tuple[str, int | None]] = []  # (text, page) of the chunk being built
    fresh = False  # the chunk holds text not already in the previous chunk
    tokens = 0

    def emit() -> str:
        text = "\n\n".join(piece for piece, _ in pieces)
        pages = [page for _, page in pieces if page is not None]
        chunks.append(
            ChunkDraft(
                ordinal=len(chunks),
                text=text,
                page_start=min(pages) if pages else None,
                page_end=max(pages) if pages else None,
                section_index=max(1, headings + (1 if preamble else 0)),
                heading_path=tuple(title for _, title in path),
                token_estimate=estimate_tokens(text),
            )
        )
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

    for unit in units:
        if unit.kind == "heading":
            close_section()
            while path and path[-1][0] >= unit.level:
                path.pop()
            path.append((unit.level, unit.text))
            headings += 1
            continue
        preamble = preamble or headings == 0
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
            fresh = True
    close_section()
    return chunks
