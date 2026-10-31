"""Search acceptance: real Latvian queries against `POST /v1/search` (AST-07).

Each query names the document and pages where the answer sits. A result is a hit when its
`document_title` matches the expected document and its `page` is one of the expected pages. The
harness reports hit@1 and hit@3 and prints every query that misses the top three with what came
back. It talks to the knowledge service only; it holds no model, provider, or document text.
"""

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx
import jwt
import yaml

from zs_eval.text import fold, norm

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEFAULT_FILES = ("search_queries.yaml", "search_queries_pdf.yaml")
DEFAULT_URL = "http://localhost:8002"
STYLES = ("question", "keywords")
STATUSES = ("draft, unreviewed", "reviewed")
YEAR = re.compile(r"20\d\d")
FILLER = frozenset({"lv", "modulis", "moduli", "pptx", "ppt", "pdf", "docx", "txt", "html"})


class QueryFileError(ValueError):
    """A query file the harness cannot score."""


@dataclass(frozen=True)
class Expect:
    document: str
    pages: frozenset[int]
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Query:
    id: str
    query: str
    expect: tuple[Expect, ...]
    status: str
    style: str = "question"
    evidence: str = ""
    source: str = ""


def parse_pages(spec: int | str) -> frozenset[int]:
    """`13`, `"4,6,8"`, and `"10-12"` (inclusive) all give a set of page numbers."""
    if isinstance(spec, int):
        spec = str(spec)
    pages: set[int] = set()
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        low, dash, high = part.partition("-")
        try:
            first, last = int(low), int(high) if dash else int(low)
        except ValueError:
            raise QueryFileError(f"bad page spec {spec!r}") from None
        if first < 1 or last < first:
            raise QueryFileError(f"bad page spec {spec!r}")
        pages.update(range(first, last + 1))
    if not pages:
        raise QueryFileError(f"empty page spec {spec!r}")
    return frozenset(pages)


# Matching a title to a document. The upload title is whatever the loader chose: the file name,
# the file stem, or a name derived from it (the bulk tool turns `LV_10. modulis_cirkulācja ...pptx`
# into "TCCC modulis 10: Cirkulācija ..." and fixes typos on the way). So the match ignores case,
# diacritics, punctuation, the extension, the `LV_` prefix, the year, and the word `modulis`. What
# remains is the module numbers (a deck can cover two: `12.-13.`) and the topic words, compared by
# their first five letters, which absorbs Latvian endings and one-letter typos late in a word.
# Two names match when at least three quarters of the shorter topic are in the longer, and their
# module numbers overlap or one side has none.

STEM = 5
COVERAGE = 0.75


def _name_parts(name: str) -> tuple[frozenset[str], frozenset[str]]:
    tokens = re.findall(r"[a-z0-9]+", fold(name))
    numbers = frozenset(t for t in tokens if t.isdigit() and not YEAR.fullmatch(t))
    topic = frozenset(t[:STEM] for t in tokens if not t.isdigit() and t not in FILLER)
    return numbers, topic


def title_matches(title: str, document: str, aliases: tuple[str, ...] = ()) -> bool:
    if any(norm(title) == norm(alias) for alias in aliases):
        return True
    numbers, topic = _name_parts(title)
    want_numbers, want_topic = _name_parts(document)
    shorter, longer = sorted((topic, want_topic), key=len)
    if not shorter or len(shorter & longer) / len(shorter) < COVERAGE:
        return False
    return not numbers or not want_numbers or bool(numbers & want_numbers)


def matches(result: dict, expect: Expect) -> bool:
    return result.get("page") in expect.pages and title_matches(
        result.get("document_title", ""), expect.document, expect.aliases
    )


def matches_document(result: dict, expect: Expect) -> bool:
    return title_matches(result.get("document_title", ""), expect.document, expect.aliases)


def _require(condition: bool, where: str, message: str) -> None:
    if not condition:
        raise QueryFileError(f"{where}: {message}")


def load_file(path: Path) -> list[Query]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    _require(raw.get("format_version") == 1, path.name, "format_version must be 1")
    queries = []
    for item in raw.get("queries") or []:
        where = f"{path.name}:{item.get('id', '?')}"
        _require(bool(item.get("id")), where, "missing id")
        _require(bool(str(item.get("query", "")).strip()), where, "missing query")
        _require(item.get("status") in STATUSES, where, f"status must be one of {STATUSES}")
        _require(item.get("style", "question") in STYLES, where, f"style must be one of {STYLES}")
        _require(bool(item.get("expect")), where, "expect needs at least one document")
        expects = []
        for entry in item["expect"]:
            _require(bool(entry.get("document")), where, "expect entry without document")
            expects.append(
                Expect(
                    document=entry["document"],
                    pages=parse_pages(entry.get("pages", "")),
                    aliases=tuple(entry.get("aliases") or ()),
                )
            )
        queries.append(
            Query(
                id=item["id"],
                query=str(item["query"]).strip(),
                expect=tuple(expects),
                status=item["status"],
                style=item.get("style", "question"),
                evidence=item.get("evidence", ""),
                source=path.name,
            )
        )
    return queries


def load(paths: list[Path] | None = None) -> list[Query]:
    queries: list[Query] = []
    for path in paths or [DATA_DIR / name for name in DEFAULT_FILES]:
        queries.extend(load_file(path))
    ids = [q.id for q in queries]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    _require(not duplicates, "queries", f"duplicate ids {duplicates}")
    return queries


class SearchClient:
    """`POST /v1/search` with a bearer token. `token` wins; otherwise it signs one with `secret`."""

    def __init__(
        self,
        url: str,
        token: str | None = None,
        secret: str | None = None,
        clearance: str = "public",
        caller: str = "service:eval",
        timeout_s: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not token and not secret:
            raise SystemExit("set EVAL_SEARCH_TOKEN, or JWT_SECRET to sign a token")
        self.url = url.rstrip("/")
        self._token = token
        self._secret = secret
        self._clearance = clearance
        self._caller = caller
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def _headers(self) -> dict[str, str]:
        token = self._token
        if not token:
            now = int(time.time())
            claims = {
                "sub": self._caller,
                "roles": ["ai_service"],
                "clearance": self._clearance,
                "iat": now,
                "exp": now + 3600,
            }
            token = jwt.encode(claims, self._secret, algorithm="HS256")
        return {"Authorization": f"Bearer {token}"}

    def search(self, query: str, top_k: int = 5) -> dict:
        response = self._client.post(
            f"{self.url}/v1/search",
            json={"query": query, "top_k": top_k},
            headers=self._headers(),
        )
        response.raise_for_status()
        return response.json()


def make_client(config: dict) -> SearchClient:
    from zs_eval.run import find_secret

    s = config["search"]
    token = os.environ.get(s["token_env"])
    secret = None
    if not token:
        secret = find_secret(s["secret_env"])
    return SearchClient(
        url=os.environ.get(s["url_env"], DEFAULT_URL),
        token=token,
        secret=secret,
        clearance=os.environ.get(s["clearance_env"], "public"),
        caller=s.get("caller", "service:eval"),
        timeout_s=s.get("timeout_s", 60),
    )


@dataclass
class QueryResult:
    query: Query
    results: list[dict] = field(default_factory=list)
    mode: str | None = None
    error: str | None = None

    @property
    def rank(self) -> int | None:
        """1-based rank of the first result that matches an expected document and page."""
        for i, result in enumerate(self.results, 1):
            if any(matches(result, e) for e in self.query.expect):
                return i
        return None

    @property
    def document_rank(self) -> int | None:
        for i, result in enumerate(self.results, 1):
            if any(matches_document(result, e) for e in self.query.expect):
                return i
        return None

    def hit_at(self, k: int) -> bool:
        return self.rank is not None and self.rank <= k


def run(queries: list[Query], client, top_k: int = 5) -> list[QueryResult]:
    outcomes = []
    for query in queries:
        try:
            response = client.search(query.query, top_k)
            outcomes.append(
                QueryResult(query, list(response.get("results") or []), response.get("mode"))
            )
        except httpx.HTTPError as exc:
            outcomes.append(QueryResult(query, error=f"{type(exc).__name__}: {exc}"))
    return outcomes


def summary(outcomes: list[QueryResult]) -> dict:
    n = len(outcomes)
    return {
        "queries": n,
        "hit_at_1": sum(o.hit_at(1) for o in outcomes),
        "hit_at_3": sum(o.hit_at(3) for o in outcomes),
        "errors": sum(o.error is not None for o in outcomes),
        "keyword_mode": sum(o.mode == "keyword" for o in outcomes),
        "draft": sum(o.query.status != "reviewed" for o in outcomes),
    }


def _short(text: str, width: int = 90) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= width else text[: width - 1] + "…"


def _expected(query: Query) -> str:
    parts = []
    for e in query.expect:
        pages = ",".join(str(p) for p in sorted(e.pages))
        parts.append(f"{e.document} p.{pages}")
    return "; ".join(parts)


def format_report(outcomes: list[QueryResult], top_k: int = 5) -> str:
    s = summary(outcomes)
    lines = []
    for o in outcomes:
        mark = "hit" if o.hit_at(3) else "MISS"
        where = f"rank {o.rank}" if o.rank else "not in results"
        lines.append(f"{mark:4} {o.query.id}  {where:15} {_short(o.query.query, 70)}")
    lines.append("")
    for k in (1, 3):
        hits = s[f"hit_at_{k}"]
        share = f"{100 * hits / s['queries']:.0f}%" if s["queries"] else "n/a"
        lines.append(f"hit@{k}  {hits}/{s['queries']}  ({share})")
    if s["errors"]:
        lines.append(f"errors {s['errors']} (counted as misses)")
    if s["keyword_mode"]:
        lines.append(f"keyword-only mode on {s['keyword_mode']} queries (embedding unavailable)")
    if s["draft"]:
        lines.append(f"{s['draft']} of {s['queries']} queries are still draft, unreviewed")
    misses = [o for o in outcomes if not o.hit_at(3)]
    if misses:
        lines.append("")
        lines.append("Misses")
    for o in misses:
        lines.append("")
        lines.append(f"{o.query.id}  {o.query.query}")
        lines.append(f"  expected: {_expected(o.query)}")
        if o.error:
            lines.append(f"  error: {o.error}")
        elif not o.results:
            lines.append("  returned: nothing")
        else:
            if o.rank:
                lines.append(f"  the right slide came at rank {o.rank}, below the top 3")
            elif o.document_rank:
                lines.append(f"  right document at rank {o.document_rank}, wrong page")
            for i, r in enumerate(o.results[:top_k], 1):
                lines.append(
                    f"  {i}. {r.get('document_title')} p.{r.get('page')}  "
                    f"score {r.get('score', 0):.3f}  {_short(r.get('snippet', ''))}"
                )
    return "\n".join(lines) + "\n"


def to_json(outcomes: list[QueryResult], base_url: str, top_k: int) -> dict:
    """The saved run holds ranks, titles, and pages, never snippets: deck text stays out of git."""
    return {
        "schema_version": 1,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "search_url": base_url,
        "top_k": top_k,
        "summary": summary(outcomes),
        "queries": [
            {
                "id": o.query.id,
                "status": o.query.status,
                "query": o.query.query,
                "rank": o.rank,
                "error": o.error,
                "results": [
                    {"document_title": r.get("document_title"), "page": r.get("page")}
                    for r in o.results
                ],
            }
            for o in outcomes
        ],
    }


def save(outcomes: list[QueryResult], base_url: str, top_k: int, out_dir: Path | None = None):
    out_dir = out_dir or ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"{stamp}-search.json"
    path.write_text(
        json.dumps(to_json(outcomes, base_url, top_k), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path
