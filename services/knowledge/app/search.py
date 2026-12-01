"""Hybrid search over published chunks: dense vectors plus keyword matching, fused by rank
(RAG-03). Every query reads the view `published_chunks` through the read-only role, so only
published, current text can come back (RAG-01, ticket 33), and the clearance filter sits in the
same statement (RAG-04).

Keyword search reads the index of each chunk (`app/indexing.py`): the document title, the heading
path, and the text, as written, diacritic-folded, and stemmed (`app/stemmer.py`). A chunk matches
when the stemmed query meets its stemmed vector, so another case form of a word matches and a
different word with the same first letters does not. Words that also match as written score
higher, and a match in the title or the heading path is a ranking of its own in the fusion, so it
leads a match in the body (AST-07).
"""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, text

from app.config import Settings
from app.gateway import Embeddings
from app.identity import CLEARANCES
from app.repo import vector_literal, visible_classifications
from app.scope import fold
from app.stemmer import stem as stem_word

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
# The same words as a learner types them without Latvian letters.
FOLDED_STOPWORDS = frozenset(fold(word) for word in STOPWORDS)
# Rank weights of a keyword vector, for the labels D, C, B, A: body, unused, title, heading path.
HEAD_ONLY = "{0, 0, 0.4, 1.0}"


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
    # The flag of the passage's document (ADR-0011). The answer route reads it; search results
    # do not carry it.
    safety_critical: bool = True
    # Where the chunk sits in its version: its position, from 0, and its section. The answer
    # route orders passages by them and fetches neighbours with them; search results do not
    # carry them.
    ordinal: int = 0
    section_index: int = 0
    # Set on a chunk the answer route fetched as the neighbour of a retrieved passage: that
    # passage's chunk.
    neighbour_of: uuid.UUID | None = None


# Short function words. A question typed in capitals must not turn them into search terms.
SHORT_STOPWORDS = frozenset(
    "kas ir un kā kad vai ar par no uz pie pa ko to tas tā tie tās šī šis šo es tu mēs jūs "
    "ja jo bet arī nav var ka lai gan līdz pret bez pēc kur cik "
    "the is are was a an of to in on at for and or not what how who why can do did it be by "
    "as".split()
)
FOLDED_SHORT_STOPWORDS = frozenset(fold(word) for word in SHORT_STOPWORDS)


def content_stems(query: str) -> list[str]:
    """The stem of every content word, folded (`app/stemmer.py`). Words shorter than four letters
    (Latvian function words such as `un`, `ir`, `kā`, `kad`) and the stop words, with or without
    their diacritics, are dropped unless they hold a digit."""
    stems: list[str] = []
    for word in WORD.findall(query.lower()):
        if len(word) < 4 and not any(ch.isdigit() for ch in word):
            continue
        if word in STOPWORDS or fold(word) in FOLDED_STOPWORDS:
            continue
        stemmed = stem_word(fold(word))
        if stemmed not in stems:
            stems.append(stemmed)
    return stems


def short_tokens(query: str) -> list[str]:
    """Abbreviations: tokens of two or three letters written in capitals (`ZS`, `NBS`, `CLS`),
    lower-cased. A function word stays out, also when the whole question is in capitals."""
    tokens: list[str] = []
    for word in WORD.findall(query):
        if not (2 <= len(word) <= 3 and word.isalpha() and word.isupper()):
            continue
        token = word.lower()
        if token in SHORT_STOPWORDS or fold(token) in FOLDED_SHORT_STOPWORDS:
            continue
        if token not in tokens:
            tokens.append(token)
    return tokens


def keyword_query(query: str) -> str:
    """A tsquery that ORs the stems and the abbreviations, as whole words, for the stemmed
    vector. Only letters and digits survive, so the string cannot carry tsquery syntax."""
    folded = [fold(token) for token in short_tokens(query)]
    return " | ".join(content_stems(query) + list(dict.fromkeys(folded)))


def written_keyword_query(query: str) -> str:
    """A tsquery over the vector of words as written: each content word cut to the length of its
    stem, as a prefix, and the abbreviations. A word typed with its diacritics scores here; one
    typed without them does not, so text as written ranks above text that matches only folded."""
    terms: list[str] = []
    for word in WORD.findall(query.lower()):
        if len(word) < 4 and not any(ch.isdigit() for ch in word):
            continue
        if word in STOPWORDS or fold(word) in FOLDED_STOPWORDS:
            continue
        folded = fold(word)
        size = len(stem_word(folded)) if len(folded) == len(word) else len(word)
        term = f"{word[:size]}:*"
        if term not in terms:
            terms.append(term)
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
    # Match without diacritics, as search does. Folding keeps the length of Latvian text; where
    # it does not (a ligature, `ß`), positions would shift, so match on lower case instead.
    lowered = fold(clean)
    if len(lowered) == len(clean):
        stems = list(dict.fromkeys(fold(stem) for stem in stems))
    else:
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


def best_per_unit(conn: Connection, ranked: list[uuid.UUID], classes: list[str]) -> list[uuid.UUID]:
    """The ranked chunks with each unit kept once, at its best window (#268). Windows of one
    unit share a `unit_id`; a chunk with none stands for itself. The statement applies the
    clearance filter, so a chunk the caller may not read drops out here too."""
    rows = conn.execute(
        text(
            "SELECT chunk_id, version_id, unit_id FROM published_chunks"
            " WHERE chunk_id = ANY(:ids) AND classification = ANY(:classes)"
        ),
        {"ids": ranked, "classes": classes},
    )
    units = {row.chunk_id: (row.version_id, row.unit_id) for row in rows}
    seen: set[tuple[uuid.UUID, str]] = set()
    best = []
    for cid in ranked:
        if cid not in units:
            continue
        version_id, unit_id = units[cid]
        if unit_id:
            if (version_id, unit_id) in seen:
                continue
            seen.add((version_id, unit_id))
        best.append(cid)
    return best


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

    # A chunk matches when the folded query meets its folded vector; every word that matches as
    # written matches folded too. The rank adds the two, so text as written leads text that
    # matches only when folded. `head` is the rank of the title and heading path alone.
    tsquery = keyword_query(query)
    written = written_keyword_query(query) or tsquery
    keyword_order: list[uuid.UUID] = []
    head_order: list[uuid.UUID] = []
    if tsquery:
        rows = conn.execute(
            text(
                "SELECT chunk_id,"
                " ts_rank_cd(tsv_index, w) + ts_rank_cd(tsv_stem, q) AS rank,"
                f" ts_rank_cd('{HEAD_ONLY}', tsv_index, w)"
                f" + ts_rank_cd('{HEAD_ONLY}', tsv_stem, q) AS head"
                " FROM published_chunks, to_tsquery('simple', :tsq) AS q,"
                " to_tsquery('simple', :written) AS w"
                f" WHERE classification = ANY(:classes) AND tsv_stem @@ q {scope}"
                " ORDER BY rank DESC, chunk_id LIMIT :n"
            ),
            {**base, "tsq": tsquery, "written": written},
        ).all()
        keyword_order = [row.chunk_id for row in rows]
        heads = [row for row in rows if row.head > 0]
        head_order = [
            row.chunk_id for row in sorted(heads, key=lambda r: (-r.head, -r.rank, str(r.chunk_id)))
        ]

    scores: dict[uuid.UUID, float] = {}
    for ranking in (dense_order, keyword_order, head_order):
        for position, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + position)
    if not scores:
        return []
    ranked = sorted(scores, key=lambda cid: (-scores[cid], str(cid)))
    best = best_per_unit(conn, ranked, classes)[:top_k]

    # Fetch the winners with the clearance filter applied again; the match flag is exact.
    match = "coalesce(tsv_stem @@ to_tsquery('simple', :tsq), false)" if tsquery else "false"
    details = conn.execute(
        text(
            "SELECT chunk_id, document_id, document_title, version_id, version_number,"
            " classification, page_start, page_end, heading_path, text, safety_critical,"
            " ordinal, section_index,"
            f" {match} AS keyword_match FROM published_chunks"
            " WHERE chunk_id = ANY(:ids) AND classification = ANY(:classes)"
        ),
        {"ids": best, "classes": classes, **({"tsq": tsquery} if tsquery else {})},
    )
    by_id = {row.chunk_id: row for row in details}
    stems = content_stems(query) + short_tokens(query)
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
                safety_critical=bool(row.safety_critical),
                ordinal=row.ordinal,
                section_index=row.section_index,
            )
        )
    return passages


def neighbours(
    conn: Connection, *, chunk_ids: list[uuid.UUID], clearance: str
) -> dict[uuid.UUID, list[Passage]]:
    """For each given chunk, the previous and the next chunk of its section: the same version,
    the same section, the adjacent position. Previous first. `conn` should belong to the
    read-only role.

    One statement, and it carries the clearance filter for the given chunk and for the neighbour
    (RAG-04, SEC-03): a neighbour above the caller's clearance is not returned, and a chunk the
    caller may not read brings no neighbour. Both sides read `published_chunks`, so a neighbour
    is published text of the current version (RAG-01)."""
    if clearance not in CLEARANCES or not chunk_ids:
        return {}
    rows = conn.execute(
        text(
            "SELECT p.chunk_id AS of_chunk, n.chunk_id, n.document_id, n.document_title,"
            " n.version_id, n.version_number, n.classification, n.page_start, n.page_end,"
            " n.heading_path, n.text, n.safety_critical, n.ordinal, n.section_index"
            " FROM published_chunks p JOIN published_chunks n"
            " ON n.version_id = p.version_id AND n.section_index = p.section_index"
            " AND n.ordinal IN (p.ordinal - 1, p.ordinal + 1)"
            " WHERE p.chunk_id = ANY(:ids) AND p.classification = ANY(:classes)"
            " AND n.classification = ANY(:classes)"
            " ORDER BY n.ordinal"
        ),
        {"ids": chunk_ids, "classes": visible_classifications(clearance)},
    )
    found: dict[uuid.UUID, list[Passage]] = {}
    for row in rows:
        page = page_of(row.page_start, row.page_end, 0.0)
        found.setdefault(row.of_chunk, []).append(
            Passage(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                document_title=row.document_title,
                version_id=row.version_id,
                version_number=row.version_number,
                classification=row.classification,
                page=page,
                page_start=row.page_start,
                page_end=row.page_end,
                snippet="",
                page_image_url=f"/v1/versions/{row.version_id}/pages/{page}/image",
                heading_path=list(row.heading_path),
                text=row.text,
                score=0.0,
                dense_similarity=None,
                keyword_match=False,
                safety_critical=bool(row.safety_critical),
                ordinal=row.ordinal,
                section_index=row.section_index,
                neighbour_of=row.of_chunk,
            )
        )
    return found
