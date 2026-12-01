"""Production routes: upload, search, and answer through a running knowledge service (#223).

The mode loads a corpus (one directory with a `manifest.yaml`) through `POST /v1/documents`, asks
each question through `POST /v1/search` and `POST /v1/answer`, and reports hit@k, citation
validity, refusal accuracy, and over-refusal (answerable questions the service refused). It sends
no prompt of its own and holds no model, provider, or document text outside the corpus files.
Everything it measures comes from the routes people use.
"""

import hashlib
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

ROOT = Path(__file__).resolve().parent.parent
CORPORA_DIR = ROOT / "data" / "production"
BASELINES_DIR = ROOT / "baselines"
DEFAULT_CORPUS = CORPORA_DIR / "synthetic"
DEFAULT_URL = "http://localhost:8002"
CLASSIFICATIONS = ("public", "internal", "restricted", "confidential")
HIGHER_IS_BETTER = (
    "hit_at_1",
    "hit_at_3",
    "unit_hit_at_1",
    "unit_hit_at_3",
    "citation_validity",
    "refusal_accuracy",
)
CORPUS_DIR_ENV = "ZS_CORPUS_DIR"
LOWER_IS_BETTER = ("over_refusal",)
RETRIES_ON_429 = 3


class CorpusError(ValueError):
    """A corpus the harness cannot load."""


@dataclass(frozen=True)
class Doc:
    id: str
    path: Path
    title: str
    classification: str = "internal"
    language: str = "lv"
    safety_critical: bool | None = None  # None keeps the service default (true)
    source: dict | None = None  # where a public document comes from: url, bytes, sha256


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    category: str
    answer: bool
    document: str | None = None
    pages: frozenset[int] = frozenset()
    units: tuple[str, ...] = ()  # acceptable units; a result's last heading names its unit
    reason: str | None = None
    recorded: tuple[str, ...] | None = None  # the fake gateway's reply; a live run ignores it


@dataclass(frozen=True)
class Corpus:
    id: str
    root: Path
    documents: tuple[Doc, ...]
    questions: tuple[Question, ...]


def _require(condition: bool, where: str, message: str) -> None:
    if not condition:
        raise CorpusError(f"{where}: {message}")


def load_corpus(directory: Path, require_files: bool = True) -> Corpus:
    """Read `<directory>/manifest.yaml`. A corpus is one directory; a new one needs no code.

    A manifest with `files_dir_env: <NAME>` keeps its files outside git: they sit in the directory
    that environment variable names (a public corpus, fetched on demand). With `require_files`
    false the files may be absent, so a manifest can be checked on a machine without them."""
    directory = Path(directory)
    manifest = directory / "manifest.yaml"
    _require(manifest.is_file(), str(directory), "no manifest.yaml")
    raw = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
    _require(raw.get("format_version") == 1, manifest.name, "format_version must be 1")
    corpus_id = str(raw.get("corpus_id") or "")
    _require(bool(corpus_id), manifest.name, "missing corpus_id")
    files_root = directory
    if raw.get("files_dir_env"):
        named = os.environ.get(str(raw["files_dir_env"]))
        _require(bool(named) or not require_files, manifest.name, f"set {raw['files_dir_env']}")
        files_root = Path(named) if named else directory
    documents = []
    for item in raw.get("documents") or []:
        where = f"{manifest.name}:{item.get('id', '?')}"
        _require(bool(item.get("id")) and bool(item.get("title")), where, "needs id and title")
        path = files_root / str(item.get("file", ""))
        _require(
            not require_files or path.is_file(), where, f"file {item.get('file')!r} does not exist"
        )
        classification = item.get("classification", "internal")
        _require(classification in CLASSIFICATIONS, where, f"bad classification {classification!r}")
        flag = item.get("safety_critical")
        _require(flag is None or isinstance(flag, bool), where, "safety_critical must be a boolean")
        documents.append(
            Doc(
                id=item["id"],
                path=path,
                title=item["title"],
                classification=classification,
                language=item.get("language", "lv"),
                safety_critical=flag,
                source=item.get("source"),
            )
        )
    doc_ids = [d.id for d in documents]
    _require(bool(documents) and len(set(doc_ids)) == len(doc_ids), manifest.name, "documents")
    questions = []
    for item in raw.get("questions") or []:
        where = f"{manifest.name}:{item.get('id', '?')}"
        _require(bool(item.get("id")) and bool(item.get("question")), where, "needs id, question")
        expect = item.get("expect") or {}
        _require(isinstance(expect.get("answer"), bool), where, "expect.answer must be a boolean")
        document = expect.get("document")
        _require(
            not expect["answer"] or document in doc_ids,
            where,
            "an answerable question names an uploaded document",
        )
        pages = expect.get("pages", "")
        questions.append(
            Question(
                id=item["id"],
                question=str(item["question"]).strip(),
                category=item.get("category", "plain"),
                answer=expect["answer"],
                document=document,
                pages=_pages(pages),
                units=tuple(str(u) for u in expect.get("units") or ()),
                reason=expect.get("reason"),
                recorded=tuple(item["recorded"]) if "recorded" in item else None,
            )
        )
    ids = [q.id for q in questions]
    _require(bool(questions) and len(set(ids)) == len(ids), manifest.name, "questions")
    return Corpus(corpus_id, files_root, tuple(documents), tuple(questions))


def _pages(spec: int | str) -> frozenset[int]:
    from zs_eval.search import parse_pages

    return parse_pages(spec) if str(spec).strip() else frozenset()


class Stack:
    """The knowledge service's routes. `token` wins; otherwise a token is signed with `secret`."""

    def __init__(
        self,
        url: str,
        token: str | None = None,
        secret: str | None = None,
        clearance: str = "internal",
        sub: str = "eval-harness",
        roles: tuple[str, ...] = ("instructor",),
        timeout_s: float = 120.0,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ) -> None:
        if not token and not secret:
            raise SystemExit("set EVAL_PRODUCTION_TOKEN, or JWT_SECRET to sign a token")
        self.url = url.rstrip("/")
        self._token, self._secret = token, secret
        self._claims = {"sub": sub, "roles": list(roles), "clearance": clearance}
        self._client = httpx.Client(timeout=timeout_s, transport=transport)
        self._sleep = sleep

    def _headers(self) -> dict[str, str]:
        token = self._token
        if not token:
            now = int(time.time())
            claims = {**self._claims, "iat": now, "exp": now + 3600}
            token = jwt.encode(claims, self._secret, algorithm="HS256")
        return {"Authorization": f"Bearer {token}"}

    def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        for attempt in range(RETRIES_ON_429 + 1):
            response = self._client.request(
                method, f"{self.url}{path}", headers=self._headers(), **kwargs
            )
            if response.status_code != 429 or attempt == RETRIES_ON_429:
                break
            self._sleep(min(int(response.headers.get("Retry-After", "1") or 1), 60))
        response.raise_for_status()
        return response

    def upload(self, doc: Doc) -> dict:
        form = {
            "title": doc.title,
            "classification": doc.classification,
            "language": doc.language,
        }
        files = {"file": (doc.path.name, doc.path.read_bytes())}
        return self._send("POST", "/v1/documents", data=form, files=files).json()

    def wait_published(self, version_id: str, timeout_s: float = 300.0) -> dict:
        deadline = time.monotonic() + timeout_s
        while True:
            version = self._send("GET", f"/v1/versions/{version_id}").json()
            if version["status"] == "published":
                return version
            if version["status"] in ("withdrawn", "deleted"):
                raise RuntimeError(f"version {version_id} is {version['status']}")
            ingestion = version.get("ingestion") or {}
            if ingestion.get("state") in ("failed", "stopped") or time.monotonic() > deadline:
                raise RuntimeError(f"version {version_id} did not publish: {ingestion}")
            self._sleep(2)

    def set_safety_critical(self, document_id: str, value: bool) -> None:
        self._send(
            "PUT", f"/v1/documents/{document_id}/safety-critical", json={"safety_critical": value}
        )

    def search(self, query: str, top_k: int) -> dict:
        return self._send("POST", "/v1/search", json={"query": query, "top_k": top_k}).json()

    def answer(self, question: str) -> dict:
        return self._send(
            "POST", "/v1/answer", json={"question": question, "language": "lv"}
        ).json()

    def withdraw(self, version_id: str) -> None:
        self._send("POST", f"/v1/versions/{version_id}/withdraw")


@dataclass
class Outcome:
    question: Question
    hit_rank: int | None = None  # 1-based rank of the first expected result in search
    unit_rank: int | None = None  # the same, for a result in one of the acceptable units
    status: str | None = None  # the answer route's status: answered | refused
    reason: str | None = None
    mode: str | None = None
    citations: int = 0
    citations_valid: bool = False
    error: str | None = None

    @property
    def refused(self) -> bool:
        return self.status == "refused"

    @property
    def wrong_refusal(self) -> bool:
        return self.question.answer and self.refused


def unit_matches(heading_path: list[str], units: tuple[str, ...]) -> bool:
    """Whether the last heading of a result opens one of the acceptable units. A spec such as
    "14.3" or "Annex B" matches a heading that starts with it, not one that goes on with ".1"
    or more letters, so "14.3" accepts "14.3 Title" and "14.3. Title", not "14.3.1 Title"."""
    if not heading_path:
        return False
    head = " ".join(str(heading_path[-1]).split())
    return any(
        re.match(re.escape(" ".join(u.split())) + r"(?!\w|\.\w)", head, re.IGNORECASE)
        for u in units
    )


def _is_expected(item: dict, question: Question, uploaded: dict[str, str]) -> bool:
    if item.get("document_id") != uploaded.get(question.document or ""):
        return False
    page = item.get("page")
    return not question.pages or page in question.pages


def _is_unit_hit(item: dict, question: Question, uploaded: dict[str, str]) -> bool:
    return _is_expected(item, question, uploaded) and unit_matches(
        item.get("heading_path") or [], question.units
    )


def ask(question: Question, stack: Stack, uploaded: dict[str, str], top_k: int) -> Outcome:
    outcome = Outcome(question)
    try:
        if question.answer:
            results = stack.search(question.question, top_k).get("results") or []
            for rank, item in enumerate(results, 1):
                if outcome.hit_rank is None and _is_expected(item, question, uploaded):
                    outcome.hit_rank = rank
                if (
                    question.units
                    and outcome.unit_rank is None
                    and _is_unit_hit(item, question, uploaded)
                ):
                    outcome.unit_rank = rank
        body = stack.answer(question.question)
    except httpx.HTTPError as exc:
        outcome.error = f"{type(exc).__name__}: {exc}"
        return outcome
    outcome.status = body.get("status")
    outcome.mode = body.get("mode")
    outcome.reason = (body.get("refusal") or {}).get("reason")
    citations = body.get("citations") or []
    outcome.citations = len(citations)
    outcome.citations_valid = (
        question.answer
        and outcome.status == "answered"
        and bool(citations)
        and all(_is_expected(c, question, uploaded) and c.get("quote") for c in citations)
    )
    return outcome


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def metrics(outcomes: list[Outcome]) -> dict:
    """Rates as fractions of the cases that can show them. Errors count against every rate."""
    answerable = [o for o in outcomes if o.question.answer]
    refusable = [o for o in outcomes if not o.question.answer]
    answered = [o for o in answerable if o.status == "answered"]
    by_category: dict[str, dict] = {}
    for o in answerable:
        row = by_category.setdefault(o.question.category, {"asked": 0, "refused": 0})
        row["asked"] += 1
        row["refused"] += o.wrong_refusal
    result = {
        "questions": len(outcomes),
        "answerable": len(answerable),
        "should_refuse": len(refusable),
        "errors": sum(o.error is not None for o in outcomes),
        "hit_at_1": _rate(sum(o.hit_rank == 1 for o in answerable), len(answerable)),
        "hit_at_3": _rate(
            sum(o.hit_rank is not None and o.hit_rank <= 3 for o in answerable), len(answerable)
        ),
        "citation_validity": _rate(sum(o.citations_valid for o in answered), len(answered)),
        "refusal_accuracy": _rate(sum(o.refused for o in refusable), len(refusable)),
        "over_refusal": _rate(sum(o.wrong_refusal for o in answerable), len(answerable)),
        "over_refusal_by_category": by_category,
        "by_document": _by_document(answerable),
    }
    with_units = [o for o in answerable if o.question.units]
    if with_units:  # corpora without unit questions keep the metrics they always had
        result["unit_questions"] = len(with_units)
        result["unit_hit_at_1"] = _rate(sum(o.unit_rank == 1 for o in with_units), len(with_units))
        result["unit_hit_at_3"] = _rate(
            sum(o.unit_rank is not None and o.unit_rank <= 3 for o in with_units), len(with_units)
        )
    return result


def _by_document(answerable: list[Outcome]) -> dict[str, dict]:
    """hit@k per document, so a miss in one long document does not hide in the mean."""
    rows: dict[str, dict] = {}
    for o in answerable:
        key = o.question.document or ""
        row = rows.setdefault(key, {"asked": 0, "hit_at_1": 0, "hit_at_3": 0})
        row["asked"] += 1
        row["hit_at_1"] += o.hit_rank == 1
        row["hit_at_3"] += o.hit_rank is not None and o.hit_rank <= 3
    return rows


def compare(current: dict, baseline: dict, tolerance: float = 0.0) -> list[str]:
    """What got worse than the baseline. An empty list means no regression."""
    problems = []
    for key in HIGHER_IS_BETTER:
        if key not in baseline:
            continue
        if key not in current:
            problems.append(f"{key} is missing from this run")
            continue
        if current[key] < baseline[key] - tolerance - 1e-9:
            problems.append(f"{key} fell from {baseline[key]:.4f} to {current[key]:.4f}")
    for key in LOWER_IS_BETTER:
        if current[key] > baseline[key] + tolerance + 1e-9:
            problems.append(f"{key} rose from {baseline[key]:.4f} to {current[key]:.4f}")
    if current["errors"] > baseline.get("errors", 0):
        problems.append(f"errors rose from {baseline.get('errors', 0)} to {current['errors']}")
    return problems


@dataclass
class Run:
    corpus: Corpus
    outcomes: list[Outcome] = field(default_factory=list)

    @property
    def metrics(self) -> dict:
        return metrics(self.outcomes)


def run(corpus: Corpus, stack: Stack, top_k: int = 5, keep: bool = False) -> Run:
    """Upload the corpus, ask every question, then withdraw what the run uploaded."""
    uploaded: dict[str, str] = {}
    versions: list[str] = []
    result = Run(corpus)
    try:
        for doc in corpus.documents:
            created = stack.upload(doc)
            uploaded[doc.id] = created["document"]["id"]
            versions.append(created["version"]["id"])
            if created["version"].get("status") != "published":
                stack.wait_published(created["version"]["id"])
            if doc.safety_critical is not None:
                stack.set_safety_critical(uploaded[doc.id], doc.safety_critical)
        for question in corpus.questions:
            result.outcomes.append(ask(question, stack, uploaded, top_k))
    finally:
        if not keep:
            for version_id in versions:
                try:
                    stack.withdraw(version_id)
                except httpx.HTTPError:
                    pass
    return result


def _short(text: str, width: int = 60) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def format_report(result: Run, problems: list[str] | None = None) -> str:
    m = result.metrics
    lines = []
    for o in result.outcomes:
        if o.error:
            verdict = "ERROR"
        elif o.question.answer:
            verdict = "REFUSED" if o.refused else "ok" if o.status == "answered" else "?"
        else:
            verdict = "ok" if o.refused else "ANSWERED"
        rank = f"rank {o.hit_rank}" if o.hit_rank else "-"
        why = f" ({o.reason})" if o.reason else ""
        lines.append(
            f"{verdict:8} {o.question.id:22} {o.question.category:18} {rank:7}"
            f" {_short(o.question.question)}{why}"
        )
    lines.append("")
    lines.append(
        f"corpus {result.corpus.id}: {m['questions']} questions, {m['answerable']} answerable"
    )
    lines.append(f"hit@1               {m['hit_at_1']:.1%}")
    lines.append(f"hit@3               {m['hit_at_3']:.1%}")
    if "unit_hit_at_1" in m:
        lines.append(f"unit hit@1          {m['unit_hit_at_1']:.1%}  ({m['unit_questions']} cases)")
        lines.append(f"unit hit@3          {m['unit_hit_at_3']:.1%}")
    lines.append(f"citation validity   {m['citation_validity']:.1%}")
    lines.append(f"refusal accuracy    {m['refusal_accuracy']:.1%}  ({m['should_refuse']} cases)")
    lines.append(f"over-refusal        {m['over_refusal']:.1%}  (answerable questions refused)")
    for category, row in sorted(m["over_refusal_by_category"].items()):
        lines.append(f"  {category:18} {row['refused']}/{row['asked']} refused")
    for document, row in sorted(m["by_document"].items()):
        lines.append(
            f"  {document:18} hit@1 {row['hit_at_1']}/{row['asked']}"
            f"  hit@3 {row['hit_at_3']}/{row['asked']}"
        )
    if m["errors"]:
        lines.append(f"errors {m['errors']} (counted against every rate)")
    if problems is not None:
        lines.append("")
        lines.extend(f"REGRESSION {p}" for p in problems)
        if not problems:
            lines.append("no regression against the baseline")
    return "\n".join(lines) + "\n"


def to_json(result: Run, base_url: str, top_k: int) -> dict:
    """Ids, ranks, and decisions only; no answer text."""
    return {
        "schema_version": 1,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "corpus_id": result.corpus.id,
        "knowledge_url": base_url,
        "top_k": top_k,
        "metrics": result.metrics,
        "questions": [
            {
                "id": o.question.id,
                "category": o.question.category,
                "expect_answer": o.question.answer,
                "hit_rank": o.hit_rank,
                "unit_rank": o.unit_rank,
                "status": o.status,
                "reason": o.reason,
                "mode": o.mode,
                "citations": o.citations,
                "citations_valid": o.citations_valid,
                "error": o.error,
            }
            for o in result.outcomes
        ],
    }


def baseline_path(corpus: Corpus) -> Path:
    return BASELINES_DIR / f"production-{corpus.id}.json"


def write_baseline(result: Run, path: Path) -> Path:
    path.parent.mkdir(exist_ok=True)
    data = {"corpus_id": result.corpus.id, "metrics": result.metrics}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def read_baseline(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))["metrics"]


def save(result: Run, base_url: str, top_k: int, out_dir: Path | None = None) -> Path:
    out_dir = out_dir or ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"{stamp}-production-{result.corpus.id}.json"
    path.write_text(
        json.dumps(to_json(result, base_url, top_k), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_files(corpus: Corpus) -> list[str]:
    """Differences between the files on disk and the size and checksum the manifest records."""
    problems = []
    for doc in corpus.documents:
        source = doc.source or {}
        if not source or not doc.path.is_file():
            continue
        if source.get("bytes") and doc.path.stat().st_size != source["bytes"]:
            problems.append(f"{doc.id}: size differs from the manifest")
        if source.get("sha256") and sha256_of(doc.path) != source["sha256"]:
            problems.append(f"{doc.id}: sha256 differs from the manifest")
    return problems
