"""Load a folder of source documents into the knowledge service.

    python -m app.tools.bulk_ingest ingest DIR --as owner1
    python -m app.tools.bulk_ingest approve-pending --as owner1

`ingest` uploads each file through `POST /v1/documents`, the route the web upload page uses, so
every file is scanned, extracted, chunked, and published (ADR-0016), under the login of the
uploader. It never changes a classification or withdraws anything (principle 4). Re-running skips
files whose SHA-256 the service already holds. The service address, the login address, and the
password come from flags and the environment; no secret is written to a file.

`approve-pending` publishes the versions that still wait in review from before upload
published (status `processed`). It is a separate command for a human with a curator login. Each
publication goes through `POST /v1/versions/{id}/approve`, so the service audits it under that
curator. Nothing else in this module calls an approve, withdraw, or classification route.
"""

import argparse
import fnmatch
import getpass
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx

SUPPORTED = {".pdf", ".docx", ".pptx", ".txt", ".html", ".htm"}
ACRONYMS = {"tccc", "tfc", "cuf", "cls", "cpr", "iv", "io", "nato", "lv"}
COPY_MARKER = re.compile(r"\s*\(\d+\)$")
MODULE_NAME = re.compile(
    r"^(?P<assessment>tccc-cls-skills-assessment-)?module-?0*(?P<number>\d+)[-_ ](?P<rest>.+)$",
    re.I,
)
LANGUAGE_SUFFIX = re.compile(r"[-_ ]([a-z]{2})$")
# Latvian decks: `LV_10. modulis_cirkulācja un asiņošanas kontrole_2026.pptx`, and a double module
# as `LV_12.-13. modulis_...`. The language leads, the year trails.
LANGUAGE_PREFIX = re.compile(r"^(lv|en)[_ ]+", re.I)
LV_MODULE_NAME = re.compile(
    r"^(?P<number>\d+)\.?(?:\s*-\s*(?P<last>\d+)\.?)?\s*modul(?:is|i)[_ ]+(?P<rest>.+)$", re.I
)
YEAR_SUFFIX = re.compile(r"[-_ ]+20\d\d$")
# Typos in the owner's file names that would otherwise reach a title. Whole words, lower case.
NAME_CORRECTIONS = {"cirkulācja": "cirkulācija"}

COURSE_MODULE = "course module"
SKILLS_ASSESSMENT = "skills assessment"
OTHER = "document"

# Exit codes: 0 every file is in the service, 1 a file failed, 2 the run could not start.
EXIT_FAILED = 1
EXIT_SETUP = 2


class ToolError(Exception):
    """The run cannot continue: bad arguments, no login, a service that does not answer."""


# --- metadata from the file name ---


@dataclass(frozen=True)
class Meta:
    title: str
    language: str
    doc_type: str


def _words(slug: str) -> str:
    """Hyphens and underscores to spaces; acronyms upper-case; the first word capitalised."""
    words = [w for w in re.split(r"[-_\s]+", slug) if w]
    words = [w.upper() if w.lower() in ACRONYMS else w for w in words]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def _correct(words: str) -> str:
    return " ".join(NAME_CORRECTIONS.get(w.lower(), w) for w in words.split())


def derive_meta(path: Path, default_language: str = "en") -> Meta:
    """A title, language, and document type from the file name alone. A name such as
    `module-4-principles-and-application-of-tfc-en.pdf` becomes the course module
    "TCCC module 4: Principles and application of TFC", and
    `LV_10. modulis_cirkulācja un asiņošanas kontrole_2026.pptx` becomes the Latvian course
    module "TCCC modulis 10: Cirkulācija un asiņošanas kontrole". A double-module deck
    (`LV_12.-13. modulis_...`) becomes "TCCC moduļi 12–13: ...". The service has no field for
    the document type, so it travels in the title."""
    stem = COPY_MARKER.sub("", path.stem).strip()
    language = default_language
    prefix = LANGUAGE_PREFIX.match(stem)
    if prefix:
        language = prefix.group(1).lower()
        stem = stem[prefix.end() :]
        lv = LV_MODULE_NAME.match(YEAR_SUFFIX.sub("", stem))
        if lv:
            first, last = int(lv.group("number")), lv.group("last")
            topic = _words(_correct(re.sub(r"[-_\s]+", " ", lv.group("rest"))))
            label = f"moduļi {first}–{int(last)}" if last else f"modulis {first}"
            return Meta(f"TCCC {label}: {topic}", language, COURSE_MODULE)
    suffix = LANGUAGE_SUFFIX.search(stem)
    if suffix and suffix.group(1).lower() in {"en", "lv"}:
        language = suffix.group(1).lower()
        stem = stem[: suffix.start()]
    match = MODULE_NAME.match(stem)
    if not match:
        return Meta(_words(stem), language, OTHER)
    topic = _words(match.group("rest"))
    number = int(match.group("number"))
    if match.group("assessment"):
        return Meta(
            f"TCCC CLS skills assessment, module {number}: {topic}", language, SKILLS_ASSESSMENT
        )
    return Meta(f"TCCC module {number}: {topic}", language, COURSE_MODULE)


# --- the folder ---


@dataclass
class Source:
    path: Path
    sha256: str
    meta: Meta
    duplicate_of: Path | None = None


def find_files(directory: Path, include: Sequence[str] = ()) -> tuple[list[Path], int]:
    """Supported files under `directory`, sorted by name, and a count of files left alone. With
    `include`, only files whose name matches one of the patterns (`*.pptx`, any case)."""
    found, ignored = [], 0
    for path in sorted(directory.rglob("*"), key=lambda p: str(p).lower()):
        if not path.is_file() or path.name.startswith("."):
            continue
        wanted = not include or any(
            fnmatch.fnmatchcase(path.name.lower(), pattern.lower()) for pattern in include
        )
        if wanted and path.suffix.lower() in SUPPORTED:
            found.append(path)
        else:
            ignored += 1
    return found, ignored


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def collect(
    directory: Path, language: str, include: Sequence[str] = ()
) -> tuple[list[Source], int]:
    """Hash every file and mark byte-for-byte copies. Of identical files the one without a
    ` (1)` copy marker is kept, then the first by name."""
    paths, ignored = find_files(directory, include)
    paths.sort(key=lambda p: (bool(COPY_MARKER.search(p.stem)), str(p).lower()))
    first_by_hash: dict[str, Path] = {}
    sources = []
    for path in paths:
        digest = sha256_of(path)
        kept = first_by_hash.setdefault(digest, path)
        sources.append(
            Source(path, digest, derive_meta(path, language), None if kept == path else kept)
        )
    sources.sort(key=lambda s: str(s.path).lower())
    return sources, ignored


# --- the service ---


class Api:
    """The knowledge service behind one bearer token. `login` fetches a fresh token; a 401
    (core's tokens last 15 minutes) triggers one new login and a retry."""

    def __init__(self, client: httpx.Client, login: Callable[[], str]):
        self.client = client
        self.login = login
        self.token = ""

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        for _ in range(2):
            if not self.token:
                self.token = self.login()
            response = self.client.request(
                method, url, headers={"Authorization": f"Bearer {self.token}"}, **kwargs
            )
            if response.status_code != 401:
                break
            self.token = ""
        return response

    def documents(self) -> list[dict]:
        response = self.request("GET", "/v1/documents")
        if response.status_code != 200:
            raise ToolError(f"Listing documents failed: {describe(response)}")
        return response.json()


def describe(response: httpx.Response) -> str:
    """`code: message` from the service's error body, or the bare status."""
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"HTTP {response.status_code}"
    if isinstance(detail, dict):
        return f"{detail.get('code', response.status_code)}: {detail.get('message', '')}".strip()
    return f"HTTP {response.status_code}: {detail}"


def failure_note(exc: Exception) -> str:
    return str(exc) if isinstance(exc, ToolError) else f"connection: {exc.__class__.__name__}"


def code_of(response: httpx.Response) -> str:
    try:
        return str(response.json()["detail"]["code"])
    except (ValueError, KeyError, TypeError):
        return f"http_{response.status_code}"


def core_login(core_url: str, username: str, password: str) -> Callable[[], str]:
    def login() -> str:
        try:
            response = httpx.post(
                f"{core_url.rstrip('/')}/v1/auth/login",
                json={"username": username, "password": password},
                timeout=30,
            )
        except httpx.HTTPError as exc:
            raise ToolError(f"Cannot reach the login service at {core_url}: {exc}") from exc
        if response.status_code != 200:
            raise ToolError(f"Login as {username} failed (HTTP {response.status_code}).")
        return response.json()["access_token"]

    return login


# --- ingest ---


@dataclass
class Row:
    file: str
    title: str
    doc_type: str
    result: str  # ingested | skipped | failed | would-ingest
    note: str = ""
    document_id: str = ""
    version_id: str = ""
    status: str = ""
    pages: int | None = None
    chunks: int | None = None
    size_mb: float = 0.0
    sha256: str = ""
    extra: dict = field(default_factory=dict)


def ingest_directory(
    api: Api,
    directory: Path,
    *,
    classification: str = "public",
    language: str = "en",
    dry_run: bool = False,
    include: Sequence[str] = (),
) -> tuple[list[Row], int]:
    sources, ignored = collect(directory, language, include)
    held = {
        doc["latest_version"]["sha256"]: doc for doc in api.documents() if doc.get("latest_version")
    }
    rows = []
    for source in sources:
        row = Row(
            file=str(source.path.relative_to(directory)),
            title=source.meta.title,
            doc_type=source.meta.doc_type,
            result="",
            size_mb=round(source.path.stat().st_size / 1048576, 1),
            sha256=source.sha256,
        )
        rows.append(row)
        if source.duplicate_of is not None:
            row.result = "skipped"
            row.note = f"same bytes as {source.duplicate_of.name}"
        elif source.sha256 in held:
            doc = held[source.sha256]
            version = doc["latest_version"]
            row.result = "skipped"
            row.note = f"already uploaded ({version['status']})"
            row.document_id, row.version_id = doc["id"], version["id"]
            row.status, row.pages, row.chunks = (
                version["status"],
                version["page_count"],
                version["chunk_count"],
            )
        elif dry_run:
            row.result = "would-ingest"
        else:
            upload(api, source, row, classification)
    return rows, ignored


WAIT_S = 1800.0  # how long one file may take to leave the queue and finish its stages
WAIT_POLL_S = 2.0


def wait_for_version(
    api: Api,
    version_id: str,
    timeout_s: float = WAIT_S,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Poll a version until its ingestion is done, failed, or stopped; the version, as last read."""
    deadline = time.monotonic() + timeout_s
    while True:
        response = api.request("GET", f"/v1/versions/{version_id}")
        if response.status_code != 200:
            raise ToolError(f"Reading the version failed: {describe(response)}")
        version = response.json()
        ingestion = version.get("ingestion") or {}
        if ingestion.get("state") in ("done", "failed", "stopped"):
            return version
        if time.monotonic() > deadline:
            raise ToolError("The service did not finish the file in time.")
        sleep(WAIT_POLL_S)


def upload(api: Api, source: Source, row: Row, classification: str) -> None:
    form = {
        "classification": classification,
        "title": source.meta.title,
        "language": source.meta.language,
    }
    data = source.path.read_bytes()
    try:
        response = api.request(
            "POST",
            "/v1/documents",
            data=form,
            files={"file": (source.path.name, data, "application/octet-stream")},
        )
    except (httpx.HTTPError, ToolError) as exc:
        row.result, row.note = "failed", failure_note(exc)
        return
    if response.status_code not in (201, 202):
        row.result, row.note = "failed", describe(response)
        row.extra["code"] = code_of(response)
        return
    body = response.json()
    version = body["version"]
    row.document_id, row.version_id = body["document"]["id"], version["id"]
    if response.status_code == 202:  # the service processes the file in the background (#254)
        try:
            version = wait_for_version(api, version["id"])
        except ToolError as exc:
            row.result, row.note = "failed", str(exc)
            return
        failed = next((s for s in version["ingestion"]["stages"] if s["status"] == "failed"), None)
        if version["ingestion"]["state"] != "done":
            error = (failed or {}).get("error") or {}
            row.result = "failed"
            row.note = f"{error.get('code', 'stopped')}: {error.get('message', '')}".strip()
            row.extra["code"] = error.get("code", "stopped")
            return
    row.result = "ingested"
    row.status, row.pages, row.chunks = (
        version["status"],
        version["page_count"],
        version["chunk_count"],
    )


# --- approve ---


def pending_versions(api: Api, match: str = "") -> list[tuple[dict, dict]]:
    """(document, latest version) pairs whose latest version waits in review."""
    needle = match.lower()
    return [
        (doc, doc["latest_version"])
        for doc in api.documents()
        if doc["latest_version"]["status"] == "processed" and needle in doc["title"].lower()
    ]


def approve_pending(api: Api, pending: list[tuple[dict, dict]]) -> list[Row]:
    rows = []
    for doc, version in pending:
        row = Row(
            file=version["filename"],
            title=doc["title"],
            doc_type="",
            result="",
            document_id=doc["id"],
            version_id=version["id"],
            pages=version["page_count"],
            chunks=version["chunk_count"],
        )
        rows.append(row)
        try:
            response = api.request("POST", f"/v1/versions/{version['id']}/approve")
        except (httpx.HTTPError, ToolError) as exc:
            row.result, row.note = "failed", failure_note(exc)
            continue
        if response.status_code == 200:
            row.result, row.status = "approved", response.json()["status"]
        else:
            row.result, row.note = "failed", describe(response)
    return rows


# --- output ---


def table(rows: Sequence[Row]) -> str:
    headers = ("RESULT", "FILE", "TITLE", "PAGES", "CHUNKS", "NOTE")
    body = [
        (
            r.result,
            r.file,
            r.title,
            "" if r.pages is None else str(r.pages),
            "" if r.chunks is None else str(r.chunks),
            r.note,
        )
        for r in rows
    ]
    widths = [max(len(str(cell)) for cell in column) for column in zip(headers, *body, strict=True)]
    lines = [
        "  ".join(str(c).ljust(w) for c, w in zip(line, widths, strict=True)).rstrip()
        for line in (headers, *body)
    ]
    return "\n".join(lines)


def summary(rows: Sequence[Row], ignored: int = 0) -> str:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.result] = counts.get(row.result, 0) + 1
    parts = [f"{n} {name}" for name, n in counts.items()]
    chunks = sum(r.chunks or 0 for r in rows if r.result in ("ingested", "approved"))
    parts.append(f"{chunks} chunks")
    if ignored:
        parts.append(f"{ignored} unsupported files left alone")
    return ", ".join(parts)


# --- command line ---


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.tools.bulk_ingest", description=__doc__)
    parser.add_argument(
        "--url",
        default=os.environ.get("ZS_KNOWLEDGE_URL", "http://localhost:8002"),
        help="knowledge service (env ZS_KNOWLEDGE_URL; default http://localhost:8002)",
    )
    parser.add_argument(
        "--core-url",
        default=os.environ.get("ZS_CORE_URL", "http://localhost:8001"),
        help="login service (env ZS_CORE_URL; default http://localhost:8001)",
    )
    parser.add_argument(
        "--as",
        dest="username",
        default=os.environ.get("ZS_USERNAME"),
        help="login name (env ZS_USERNAME); the password comes from ZS_PASSWORD or a prompt",
    )
    parser.add_argument("--timeout", type=float, default=600.0, help="seconds per request")
    commands = parser.add_subparsers(dest="command", required=True)

    ingest = commands.add_parser("ingest", help="upload a folder; every file is published")
    ingest.add_argument("directory", type=Path)
    ingest.add_argument(
        "--classification",
        default="public",
        choices=("public", "internal", "restricted"),
        help="classification of every file (default public)",
    )
    ingest.add_argument("--language", default="en", help="language when the name has no suffix")
    ingest.add_argument(
        "--include",
        action="append",
        default=[],
        metavar="PATTERN",
        help="only files whose name matches (repeatable), such as --include '*.pptx'",
    )
    ingest.add_argument("--dry-run", action="store_true", help="show what would be uploaded")
    ingest.add_argument("--json", type=Path, help="also write the results to this file")

    approve = commands.add_parser(
        "approve-pending",
        help="publish versions left in review before upload published; run it as a curator",
    )
    approve.add_argument("--match", default="", help="only titles that contain this text")
    approve.add_argument("--dry-run", action="store_true", help="list, approve nothing")
    approve.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    approve.add_argument("--json", type=Path, help="also write the results to this file")
    return parser


def make_api(args: argparse.Namespace) -> Api:
    if not args.username:
        raise ToolError("Name the login with --as USER (or ZS_USERNAME).")
    password = os.environ.get("ZS_PASSWORD") or getpass.getpass(f"Password for {args.username}: ")
    client = httpx.Client(base_url=args.url.rstrip("/"), timeout=args.timeout)
    return Api(client, core_login(args.core_url, args.username, password))


def write_json(path: Path | None, rows: Sequence[Row]) -> None:
    if path:
        path.write_text(json.dumps([asdict(r) for r in rows], indent=2), encoding="utf-8")


def run(args: argparse.Namespace, api: Api | None = None, out=sys.stdout, ask=input) -> int:
    try:
        api = api or make_api(args)
        if args.command == "ingest":
            if not args.directory.is_dir():
                raise ToolError(f"{args.directory} is not a directory.")
            rows, ignored = ingest_directory(
                api,
                args.directory,
                classification=args.classification,
                language=args.language,
                dry_run=args.dry_run,
                include=args.include,
            )
            if not rows:
                raise ToolError(f"No supported files under {args.directory}.")
        else:
            pending = pending_versions(api, args.match)
            if not pending:
                print("Nothing is waiting in review.", file=out)
                return 0
            print(f"{len(pending)} versions wait in review:", file=out)
            for doc, version in pending:
                print(f"  {doc['title']}  ({version['chunk_count']} chunks)", file=out)
            if args.dry_run:
                return 0
            if (
                not args.yes
                and ask(f"Approve all {len(pending)} as {args.username}? [y/N] ") != "y"
            ):
                print("Cancelled; nothing approved.", file=out)
                return 0
            rows, ignored = approve_pending(api, pending), 0
    except ToolError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_SETUP
    except httpx.HTTPError as exc:
        print(f"error: cannot reach the service: {exc}", file=sys.stderr)
        return EXIT_SETUP
    print(table(rows), file=out)
    print(summary(rows, ignored), file=out)
    write_json(args.json, rows)
    return EXIT_FAILED if any(r.result == "failed" for r in rows) else 0


def utf8_streams() -> None:
    """Latvian titles reach the table; a Windows console defaults to a code page that lacks
    their letters, and the run would end in a traceback after every upload succeeded."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    utf8_streams()
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
