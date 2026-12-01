"""Hybrid search over published chunks: dense vectors plus keyword matching, fused by rank
(RAG-03). Every query reads the view `published_chunks` through the read-only role, so only
published, current text can come back (RAG-01, ticket 33), and the access predicate sits in the
same statement (RAG-04, DOC-06, SEC-03): the clearance and the document's audience
(`app/access.py`). A document outside the caller's audience never comes back, never leads, and
brings no neighbour.

Keyword search reads the index of each chunk (`app/indexing.py`): the document title, the heading
path, and the text, as written, diacritic-folded, and stemmed (`app/stemmer.py`). A chunk matches
when the stemmed query meets its stemmed vector, so another case form of a word matches and a
different word with the same first letters does not. Words that also match as written score
higher, and a match in the title or the heading path is a ranking of its own in the fusion, so it
leads a match in the body (AST-07).

A document named in the question leads (AST-07, #269): its title, stemmed and folded, or its
designation (`AJP-3.2`), found in the question puts that document's best passages first. The
list of titles reads `published_chunks` with the same access predicate, so a document the caller
may not reach is never named and changes nothing (SEC-03).
"""

import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, text

from app.access import Reach, reach
from app.config import Settings
from app.embedding_store import active_config, vector_literal
from app.gateway import Embeddings
from app.identity import Principal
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


def best_per_unit(
    conn: Connection, ranked: list[uuid.UUID], principal: Principal
) -> list[uuid.UUID]:
    """The ranked chunks with each unit kept once, at its best window (#268). Windows of one
    unit share a `unit_id`; a chunk with none stands for itself. The statement applies the
    access predicate, so a chunk the caller may not read drops out here too."""
    allowed = reach(principal)
    rows = conn.execute(
        text(
            "SELECT chunk_id, version_id, unit_id FROM published_chunks"
            f" WHERE chunk_id = ANY(:ids) AND {allowed.sql}"
        ),
        {"ids": ranked, **allowed.params},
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


# A designation: a few letters and a number, as in `AJP-3.2` or `STANAG 2087`.
DESIGNATION = re.compile(r"(?<![^\W_])([a-z]{2,6})[- ]?(\d+(?:[.\-/]\d+)*)(?![^\W_])")
# A title of one content word names too little: it would lead whenever that word is asked about.
MIN_TITLE_STEMS = 2


def designations(title: str) -> list[str]:
    """The designations in a title, folded, as `letters-number`: `AJP-3.2 Doctrine` gives
    `ajp-3.2`."""
    found = [f"{a}-{b}" for a, b in DESIGNATION.findall(fold(title))]
    return list(dict.fromkeys(found))


def title_stems(title: str) -> list[str]:
    """The stems of a title's content words, designations left out."""
    return content_stems(DESIGNATION.sub(" ", fold(title)))


def names_designation(question: str, designation: str) -> bool:
    """Whether the folded question holds the designation exactly: `ajp-3.2` is not in
    `ajp-3.21` or `ajp-3.2.1`, and the hyphen or a space between letters and number may vary."""
    letters, number = designation.split("-", 1)
    pattern = rf"(?<![^\W_]){letters}[- ]?{re.escape(number)}(?![^\W_])(?!\.?\d)"
    return re.search(pattern, fold(question)) is not None


def named_documents(conn: Connection, query: str, principal: Principal) -> list[uuid.UUID]:
    """The documents the question names, the best match first: a designation, then the most
    title words. One statement over `published_chunks` with the access predicate."""
    asked = set(content_stems(query))
    allowed = reach(principal)
    rows = conn.execute(
        text(
            f"SELECT DISTINCT document_id, document_title FROM published_chunks WHERE {allowed.sql}"
        ),
        allowed.params,
    )
    matches: list[tuple[int, int, str, uuid.UUID]] = []
    for row in rows:
        by_number = any(names_designation(query, d) for d in designations(row.document_title))
        stems = title_stems(row.document_title)
        by_words = len(stems) >= MIN_TITLE_STEMS and all(s in asked for s in stems)
        if by_number or by_words:
            matches.append((-int(by_number), -len(stems), str(row.document_id), row.document_id))
    return [match[3] for match in sorted(matches)]


log = logging.getLogger("knowledge.search")

# The dense half (#253). The nearest chunks come from the approximate (HNSW) index of the active
# embedding table, through the alias `active_embeddings`. That statement returns chunk ids and
# distances, no text; the next one keeps the ids the caller may reach, with the access predicate
# (`app/access.py`: clearance and audience). When too few survive, the index is asked for more,
# up to the most it returns in one scan; when that is still too few, an exact scan over the
# reachable chunks answers. A low-clearance caller, or one outside most audiences, therefore gets
# as full a page as the exact scan gives (SEC-03).
OVERFETCH = 4  # candidates per wanted result, and the growth of each further round
MIN_CANDIDATES = 40  # pgvector's default hnsw.ef_search
MAX_CANDIDATES = 1000  # the largest hnsw.ef_search pgvector accepts
DISTANCE = "embedding OPERATOR(public.<=>) CAST(:q AS public.vector)"
NEAREST_SQL = (
    f"SELECT chunk_id, {DISTANCE} AS distance FROM active_embeddings ORDER BY {DISTANCE} LIMIT :m"
)
SCOPE = "(CAST(:doc AS uuid) IS NULL OR document_id = CAST(:doc AS uuid))"


def readable_sql(allowed: Reach) -> str:
    return (
        "SELECT chunk_id FROM published_chunks"
        f" WHERE chunk_id = ANY(:ids) AND {allowed.sql} AND {SCOPE}"
    )


def exact_sql(allowed: Reach) -> str:
    """`+ 0` keeps the planner off the index, so the scan is exact over every reachable chunk.
    `USING` leaves `chunk_id`, `document_id`, and `classification` unqualified for the
    predicate; the alias holds only `chunk_id` and `embedding`."""
    return (
        f"SELECT chunk_id, {DISTANCE} AS distance"
        " FROM published_chunks JOIN active_embeddings USING (chunk_id)"
        f" WHERE {allowed.sql} AND {SCOPE}"
        f" ORDER BY ({DISTANCE}) + 0, chunk_id LIMIT :n"
    )


def exact_ranking(
    conn: Connection,
    vector: str,
    *,
    allowed: Reach,
    limit: int,
    document_id: uuid.UUID | None = None,
) -> list[tuple[uuid.UUID, float]]:
    """The nearest reachable chunks by an exact scan, nearest first, as (chunk id, similarity)."""
    rows = conn.execute(
        text(exact_sql(allowed)),
        {**allowed.params, "q": vector, "doc": document_id, "n": limit},
    )
    return [(row.chunk_id, 1.0 - float(row.distance)) for row in rows]


def dense_ranking(
    conn: Connection,
    query_embedding: Embeddings,
    *,
    allowed: Reach,
    limit: int,
    ef_search: int = 100,
    document_id: uuid.UUID | None = None,
) -> list[tuple[uuid.UUID, float]]:
    """The `limit` chunks nearest the query that the caller may reach, nearest first, as (chunk
    id, similarity). Empty when the query's model or size is not the active table's: during a
    model swap, search runs on keywords alone."""
    config = active_config(conn)
    query = query_embedding.vectors[0]
    if config is None:
        return []
    if (query_embedding.model, len(query)) != (config.model_id, config.dimensions):
        log.warning(
            "dense search skipped: the query embedding is %r (%d dimensions), the active"
            " embedding table holds %r (%d dimensions)",
            query_embedding.model,
            len(query),
            config.model_id,
            config.dimensions,
        )
        return []
    vector = vector_literal(query)
    exact = {"allowed": allowed, "limit": limit, "document_id": document_id}
    if document_id is not None:  # one document: its chunks are few, and the index sees all
        return exact_ranking(conn, vector, **exact)
    wanted = min(max(limit * OVERFETCH, MIN_CANDIDATES), MAX_CANDIDATES)
    while True:
        # The index examines `hnsw.ef_search` candidates per scan and returns no more than that.
        # The setting holds for this transaction only.
        ef = min(max(wanted, ef_search), MAX_CANDIDATES)
        conn.execute(text("SELECT set_config('hnsw.ef_search', :ef, true)"), {"ef": str(ef)})
        near = conn.execute(text(NEAREST_SQL), {"q": vector, "m": wanted}).all()
        readable = set(
            conn.execute(
                text(readable_sql(allowed)),
                {**allowed.params, "ids": [row.chunk_id for row in near], "doc": None},
            ).scalars()
        )
        found = sorted(
            ((row.chunk_id, float(row.distance)) for row in near if row.chunk_id in readable),
            key=lambda pair: (pair[1], str(pair[0])),
        )
        if len(found) >= limit:
            return [(cid, 1.0 - distance) for cid, distance in found[:limit]]
        if len(near) < wanted or wanted >= MAX_CANDIDATES:
            return exact_ranking(conn, vector, **exact)
        wanted = min(wanted * OVERFETCH, MAX_CANDIDATES)


def search_passages(
    conn: Connection,
    *,
    query: str,
    principal: Principal,
    top_k: int,
    settings: Settings,
    query_embedding: Embeddings | None = None,
    document_id: uuid.UUID | None = None,
) -> list[Passage]:
    """Best passages first; those of a document the question names lead. `conn` should belong
    to the read-only role."""
    found = rank_passages(
        conn,
        query=query,
        principal=principal,
        top_k=top_k,
        settings=settings,
        query_embedding=query_embedding,
        document_id=document_id,
    )
    if document_id is not None:
        return found
    lead: list[Passage] = []
    for named in named_documents(conn, query, principal):
        lead += rank_passages(
            conn,
            query=query,
            principal=principal,
            top_k=top_k,
            settings=settings,
            query_embedding=query_embedding,
            document_id=named,
        )
    if not lead:
        return found
    seen = {p.chunk_id for p in lead}
    return (lead + [p for p in found if p.chunk_id not in seen])[:top_k]


def rank_passages(
    conn: Connection,
    *,
    query: str,
    principal: Principal,
    top_k: int,
    settings: Settings,
    query_embedding: Embeddings | None = None,
    document_id: uuid.UUID | None = None,
) -> list[Passage]:
    """Best passages first. `conn` should belong to the read-only role."""
    allowed = reach(principal)
    limit = max(settings.search_candidates, top_k)
    scope = "AND (CAST(:doc AS uuid) IS NULL OR document_id = CAST(:doc AS uuid))"
    base = {**allowed.params, "doc": document_id, "n": limit}

    dense: dict[uuid.UUID, float] = {}
    if query_embedding is not None and query_embedding.vectors:
        dense = dict(
            dense_ranking(
                conn,
                query_embedding,
                allowed=allowed,
                limit=limit,
                ef_search=settings.search_ef,
                document_id=document_id,
            )
        )
    dense_order = list(dense)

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
                f" WHERE {allowed.sql} AND tsv_stem @@ q {scope}"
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
    best = best_per_unit(conn, ranked, principal)[:top_k]

    # Fetch the winners with the access predicate applied again; the match flag is exact.
    match = "coalesce(tsv_stem @@ to_tsquery('simple', :tsq), false)" if tsquery else "false"
    details = conn.execute(
        text(
            "SELECT chunk_id, document_id, document_title, version_id, version_number,"
            " classification, page_start, page_end, heading_path, text, safety_critical,"
            " ordinal, section_index,"
            f" {match} AS keyword_match FROM published_chunks"
            f" WHERE chunk_id = ANY(:ids) AND {allowed.sql}"
        ),
        {"ids": best, **allowed.params, **({"tsq": tsquery} if tsquery else {})},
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
    conn: Connection, *, chunk_ids: list[uuid.UUID], principal: Principal
) -> dict[uuid.UUID, list[Passage]]:
    """For each given chunk, the previous and the next chunk of its section: the same version,
    the same section, the adjacent position. Previous first. `conn` should belong to the
    read-only role.

    One statement, and it carries the access predicate for the given chunk and for the neighbour
    (RAG-04, SEC-03, DOC-06): a neighbour the caller may not reach is not returned, and a chunk
    the caller may not read brings no neighbour. Both sides read `published_chunks`, so a
    neighbour is published text of the current version (RAG-01)."""
    if not chunk_ids:
        return {}
    given = reach(principal, document="p.document_id", classification="p.classification")
    near = reach(principal, document="n.document_id", classification="n.classification")
    rows = conn.execute(
        text(
            "SELECT p.chunk_id AS of_chunk, n.chunk_id, n.document_id, n.document_title,"
            " n.version_id, n.version_number, n.classification, n.page_start, n.page_end,"
            " n.heading_path, n.text, n.safety_critical, n.ordinal, n.section_index"
            " FROM published_chunks p JOIN published_chunks n"
            " ON n.version_id = p.version_id AND n.section_index = p.section_index"
            " AND n.ordinal IN (p.ordinal - 1, p.ordinal + 1)"
            f" WHERE p.chunk_id = ANY(:ids) AND {given.sql} AND {near.sql}"
            " ORDER BY n.ordinal"
        ),
        {"ids": chunk_ids, **given.params, **near.params},
    )
    found: dict[uuid.UUID, list[Passage]] = {}
    for row in rows:
        found.setdefault(row.of_chunk, []).append(_plain_passage(row, row.of_chunk))
    return found


def _plain_passage(row, neighbour_of: uuid.UUID | None) -> Passage:
    """A passage read by id, not found by a search: it carries no rank."""
    page = page_of(row.page_start, row.page_end, 0.0)
    return Passage(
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
        neighbour_of=neighbour_of,
    )


def chunks_by_id(
    conn: Connection, *, chunk_ids: list[uuid.UUID], principal: Principal
) -> list[Passage]:
    """The given chunks, read again: only published text of the current version that the
    caller reaches (RAG-01, RAG-04, SEC-03, DOC-06). An id that fails either filter, or that
    names no chunk, is left out without an error. In the order of the given ids. `conn` should
    belong to the read-only role."""
    if not chunk_ids:
        return []
    allowed = reach(principal)
    rows = conn.execute(
        text(
            "SELECT chunk_id, document_id, document_title, version_id, version_number,"
            " classification, page_start, page_end, heading_path, text, safety_critical,"
            " ordinal, section_index"
            " FROM published_chunks"
            f" WHERE chunk_id = ANY(:ids) AND {allowed.sql}"
        ),
        {"ids": chunk_ids, **allowed.params},
    )
    by_id = {row.chunk_id: _plain_passage(row, None) for row in rows}
    return [by_id[i] for i in dict.fromkeys(chunk_ids) if i in by_id]
