"""Hybrid search over published chunks: dense vectors plus keyword matching, fused by rank
(RAG-03). Every query reads the view `published_chunks` through the read-only role, so only
published, current text can come back (RAG-01, ticket 33), and the clearance filter sits in the
same statement (RAG-04).
"""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, text

from app.config import Settings
from app.gateway import Embeddings
from app.identity import CLEARANCES
from app.repo import vector_literal, visible_classifications

RRF_K = 60  # the usual reciprocal-rank-fusion constant
WORD = re.compile(r"[^\W_]+")

# Question words and other function words that would match nearly any passage. A long list is not
# the goal: these are the ones learners type most.
STOPWORDS = frozenset(
    "kāda kāds kādi kādas kādā kādu kādiem kurš kura kuru kuri kuras kurā kāpēc kādēļ lūdzu "
    "vajag jāveic jādara tiek būtu bija ārī jābūt kopā tikai vairāk mazāk starp pēc kamēr "
    "kādreiz katru katrs visu viss mums jums viņš viņa viņi "
    "what which when where does with that this have should into from about please "
    "explain tell mean".split()
)


@dataclass(frozen=True)
class Passage:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    version_id: uuid.UUID
    version_number: int
    classification: str
    page_start: int | None
    page_end: int | None
    heading_path: list[str]
    text: str
    score: float
    dense_similarity: float | None
    keyword_match: bool


def content_stems(query: str, stem_length: int) -> list[str]:
    """The prefix of every content word. Words shorter than four letters (Latvian function words
    such as `un`, `ir`, `kā`, `kad`) and the stop words are dropped unless they hold a digit."""
    stems: list[str] = []
    for word in WORD.findall(query.lower()):
        if word in STOPWORDS or (len(word) < 4 and not any(ch.isdigit() for ch in word)):
            continue
        stem = word[:stem_length]
        if stem not in stems:
            stems.append(stem)
    return stems


def keyword_query(query: str, stem_length: int) -> str:
    """A tsquery that ORs the stems. Only letters and digits survive, so the string cannot carry
    tsquery syntax."""
    return " | ".join(f"{stem}:*" for stem in content_stems(query, stem_length))


def search_passages(
    conn: Connection,
    *,
    query: str,
    clearance: str,
    top_k: int,
    settings: Settings,
    query_embedding: Embeddings | None = None,
    document_id: uuid.UUID | None = None,
) -> list[Passage]:
    """Best passages first. `conn` should belong to the read-only role."""
    if clearance not in CLEARANCES:
        return []
    classes = visible_classifications(clearance)
    limit = max(settings.search_candidates, top_k)
    scope = "AND (CAST(:doc AS uuid) IS NULL OR document_id = CAST(:doc AS uuid))"
    base = {"classes": classes, "doc": document_id, "n": limit}

    dense: dict[uuid.UUID, float] = {}
    dense_order: list[uuid.UUID] = []
    if query_embedding is not None and query_embedding.vectors:
        vector = vector_literal(query_embedding.vectors[0])
        rows = conn.execute(
            text(
                "SELECT chunk_id, 1 - (embedding OPERATOR(public.<=>) CAST(:q AS public.vector))"
                " AS similarity FROM published_chunks"
                f" WHERE classification = ANY(:classes) AND embedding_model = :model {scope}"
                " ORDER BY embedding OPERATOR(public.<=>) CAST(:q AS public.vector), chunk_id"
                " LIMIT :n"
            ),
            {**base, "q": vector, "model": query_embedding.model},
        )
        for row in rows:
            dense[row.chunk_id] = float(row.similarity)
            dense_order.append(row.chunk_id)

    tsquery = keyword_query(query, settings.stem_length)
    keyword_order: list[uuid.UUID] = []
    if tsquery:
        rows = conn.execute(
            text(
                "SELECT chunk_id, ts_rank_cd(tsv, q) AS rank FROM published_chunks,"
                " to_tsquery('simple', :tsq) AS q"
                f" WHERE classification = ANY(:classes) AND tsv @@ q {scope}"
                " ORDER BY rank DESC, chunk_id LIMIT :n"
            ),
            {**base, "tsq": tsquery},
        )
        keyword_order = [row.chunk_id for row in rows]

    scores: dict[uuid.UUID, float] = {}
    for ranking in (dense_order, keyword_order):
        for position, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + position)
    if not scores:
        return []
    best = sorted(scores, key=lambda cid: (-scores[cid], str(cid)))[:top_k]

    # Fetch the winners with the clearance filter applied again; the match flag is exact.
    match = "tsv @@ to_tsquery('simple', :tsq)" if tsquery else "false"
    details = conn.execute(
        text(
            "SELECT chunk_id, document_id, document_title, version_id, version_number,"
            " classification, page_start, page_end, heading_path, text,"
            f" {match} AS keyword_match FROM published_chunks"
            " WHERE chunk_id = ANY(:ids) AND classification = ANY(:classes)"
        ),
        {"ids": best, "classes": classes, **({"tsq": tsquery} if tsquery else {})},
    )
    by_id = {row.chunk_id: row for row in details}
    return [
        Passage(
            chunk_id=cid,
            document_id=by_id[cid].document_id,
            document_title=by_id[cid].document_title,
            version_id=by_id[cid].version_id,
            version_number=by_id[cid].version_number,
            classification=by_id[cid].classification,
            page_start=by_id[cid].page_start,
            page_end=by_id[cid].page_end,
            heading_path=list(by_id[cid].heading_path),
            text=by_id[cid].text,
            score=scores[cid],
            dense_similarity=dense.get(cid),
            keyword_match=bool(by_id[cid].keyword_match),
        )
        for cid in best
        if cid in by_id
    ]
