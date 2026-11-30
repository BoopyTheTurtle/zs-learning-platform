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
SNIPPET_MAX = 400  # the contract's maxLength for `snippet`
SNIPPET_LEAD = 60  # characters of context before the first match
ELLIPSIS = "…"
# Private-use code points: PowerPoint bullets in Wingdings and Symbol arrive as U+F071, U+F0A7,
# U+F0E0 and the like, and draw as boxes in a browser.
PRIVATE_USE = re.compile("[-]")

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
    page: int
    page_start: int | None
    page_end: int | None
    snippet: str
    page_image_url: str
    heading_path: list[str]
    text: str
    score: float
    dense_similarity: float | None
    keyword_match: bool


# Short function words. A question typed in capitals must not turn them into search terms.
SHORT_STOPWORDS = frozenset(
    "kas ir un kā kad vai ar par no uz pie pa ko to tas tā tie tās šī šis šo es tu mēs jūs "
    "ja jo bet arī nav var ka lai gan līdz pret bez pēc kur cik "
    "the is are was a an of to in on at for and or not what how who why can do did it be by "
    "as".split()
)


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


def short_tokens(query: str) -> list[str]:
    """Abbreviations: tokens of two or three letters written in capitals (`ZS`, `NBS`, `CLS`),
    lower-cased. A function word stays out, also when the whole question is in capitals."""
    tokens: list[str] = []
    for word in WORD.findall(query):
        if not (2 <= len(word) <= 3 and word.isalpha() and word.isupper()):
            continue
        token = word.lower()
        if token not in SHORT_STOPWORDS and token not in tokens:
            tokens.append(token)
    return tokens


def keyword_query(query: str, stem_length: int) -> str:
    """A tsquery that ORs the stems, as prefixes, and the abbreviations, as whole words. Only
    letters and digits survive, so the string cannot carry tsquery syntax."""
    terms = [f"{stem}:*" for stem in content_stems(query, stem_length)]
    return " | ".join(terms + short_tokens(query))


def excerpt(text: str, stems: list[str], limit: int = SNIPPET_MAX) -> tuple[str, float]:
    """A short passage of `text` around the best match for the stems, and where in the text the
    match sits (0 at the start, 1 at the end). The window starts at the match that has the most
    distinct stems within `limit` characters after it, so the excerpt shows as much of the query
    as it can. With no match (a hit found by meaning alone) it is the start of the text. Cut at
    word boundaries, with an ellipsis where text is left out; no generated words (RAG-03)."""
    clean = " ".join(PRIVATE_USE.sub(" ", text).split())
    if not clean:
        return "", 0.0
    lowered = clean.lower()
    hits: list[tuple[int, int]] = []  # (position, stem number)
    for number, stem in enumerate(stems):
        for found in re.finditer(r"(?<![^\W_])" + re.escape(stem), lowered):
            hits.append((found.start(), number))
    hits.sort()
    anchor = 0
    if hits:
        reach = limit - SNIPPET_LEAD
        anchor = max(
            (pos for pos, _ in hits),
            key=lambda pos: (len({n for p, n in hits if pos <= p < pos + reach}), -pos),
        )
    start = max(0, anchor - SNIPPET_LEAD)
    if start > 0 and clean[start - 1] != " ":  # begin on a word, not in the middle of one
        space = clean.find(" ", start)
        start = space + 1 if 0 <= space <= anchor else start
    room = limit - (len(ELLIPSIS) if start > 0 else 0)
    end = start + room
    if end >= len(clean):
        end = len(clean)
    else:
        room -= len(ELLIPSIS)
        end = start + room
        space = clean.rfind(" ", start, end + 1)
        end = space if space > anchor else end
    body = clean[start:end].rstrip()
    snippet = (ELLIPSIS if start > 0 else "") + body + (ELLIPSIS if end < len(clean) else "")
    return snippet, anchor / len(clean)


def page_of(page_start: int | None, page_end: int | None, position: float) -> int:
    """The page that holds a point `position` of the way through a chunk. A chunk keeps no
    boundary between its pages, so a chunk over several pages is read as evenly spread over
    them. A chunk without page numbers answers 1, so the field always holds a valid page."""
    if page_start is None:
        return 1
    last = max(page_start, page_end if page_end is not None else page_start)
    return min(last, page_start + int(position * (last - page_start + 1)))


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
    stems = content_stems(query, settings.stem_length) + short_tokens(query)
    passages = []
    for cid in best:
        row = by_id.get(cid)
        if row is None:
            continue
        snippet, position = excerpt(row.text, stems)
        page = page_of(row.page_start, row.page_end, position)
        passages.append(
            Passage(
                chunk_id=cid,
                document_id=row.document_id,
                document_title=row.document_title,
                version_id=row.version_id,
                version_number=row.version_number,
                classification=row.classification,
                page=page,
                page_start=row.page_start,
                page_end=row.page_end,
                snippet=snippet,
                page_image_url=f"/v1/versions/{row.version_id}/pages/{page}/image",
                heading_path=list(row.heading_path),
                text=row.text,
                score=scores[cid],
                dense_similarity=dense.get(cid),
                keyword_match=bool(row.keyword_match),
            )
        )
    return passages
