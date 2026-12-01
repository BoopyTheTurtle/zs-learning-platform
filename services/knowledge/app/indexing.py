"""What search and the embedding read for one chunk (RAG-03, AST-07, #221).

A chunk's `text` stays as extracted: a quote is validated against it. The index reads more: the
document title, the heading path, then the text. A section whose text never repeats its heading
is then found by that heading, in every format.

Keyword vectors hold the three parts. `tsv_index` has the words as written. `tsv_folded` has
them with diacritics removed and case folded (`fold`), and the query is folded the same way, so a
query typed without Latvian letters finds text with them, and the reverse. Folding happens here,
in Python, on both sides; the database needs no extension for it. A third vector,
`tsv_stem`, holds the stems of the folded words (`app/stemmer.py`), so one case form of a word
finds the others; keyword matching reads it. In every vector the heading path carries weight A,
the title B, and the body the default, so a heading or title match outranks a body match.
"""

import uuid
from dataclasses import dataclass

from app.scope import fold
from app.stemmer import stem_text


@dataclass(frozen=True)
class IndexEntry:
    chunk_id: uuid.UUID
    title: str
    headings: str  # the heading path, space-joined
    body: str
    index_text: str  # what the embedding is computed from


def _line(text: str) -> str:
    return " ".join(text.split())


def index_text(title: str, heading_path: list[str] | tuple[str, ...], text: str) -> str:
    """The title on one line, the heading path on the next, a blank line, then the chunk text."""
    headings = " > ".join(_line(h) for h in heading_path if h.strip())
    head = "\n".join(part for part in (_line(title), headings) if part)
    return f"{head}\n\n{text}" if head else text


def entry(
    chunk_id: uuid.UUID, title: str, heading_path: list[str] | tuple[str, ...], text: str
) -> IndexEntry:
    return IndexEntry(
        chunk_id=chunk_id,
        title=_line(title),
        headings=" ".join(_line(h) for h in heading_path if h.strip()),
        body=text,
        index_text=index_text(title, heading_path, text),
    )


def _vector(prefix: str) -> str:
    return (
        f"setweight(to_tsvector('simple', :{prefix}title), 'B')"
        f" || setweight(to_tsvector('simple', :{prefix}headings), 'A')"
        f" || to_tsvector('simple', :{prefix}body)"
    )


# One statement writes all four columns of a chunk, so they cannot drift apart.
WRITE_SQL = (
    "UPDATE chunks SET index_text = :index_text,"
    f" tsv_index = {_vector('')}, tsv_folded = {_vector('f_')},"
    f" tsv_stem = {_vector('s_')} WHERE id = :id"
)


def parameters(item: IndexEntry) -> dict:
    return {
        "id": item.chunk_id,
        "index_text": item.index_text,
        "title": item.title,
        "headings": item.headings,
        "body": item.body,
        "f_title": fold(item.title),
        "f_headings": fold(item.headings),
        "f_body": fold(item.body),
        "s_title": stem_text(item.title),
        "s_headings": stem_text(item.headings),
        "s_body": stem_text(item.body),
    }
