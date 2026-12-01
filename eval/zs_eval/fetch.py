"""Fetch the public documents of a production corpus, on demand (#270).

The manifest of a public corpus names each document's source URL, size, and sha256. This module
downloads them into a directory outside git. It runs only when a developer starts it, never in
CI, and refuses in closed mode (ADR-0009): a closed host has no route out, and the fetch is the
one step that needs one. Downloaded files are data: this module never opens them beyond a
signature check, and the harness hands them to the knowledge service as uploads.
"""

import hashlib
import os
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from zs_eval import production

CLOSED_MODE_ENV = "ZS_CLOSED_MODE"
# Public sources the owner approved for #270. Nothing else is fetched.
ALLOWED_HOSTS = (
    "likumi.lv",
    "www.likumi.lv",
    "nato.int",
    "www.nato.int",
    "nso.nato.int",
    "assets.publishing.service.gov.uk",
    "coemed.org",
    "www.coemed.org",
)
USER_AGENT = "zs-eval-fetch/1 (public documents for a local eval)"
MAX_BYTES = 150 * 1024 * 1024
PAUSE_S = 2.0
REPO_ROOT = Path(__file__).resolve().parents[2]


class FetchRefused(Exception):
    """The fetch will not run, or will not take this file."""


@dataclass(frozen=True)
class Fetched:
    doc_id: str
    path: Path
    bytes: int
    sha256: str
    checked: bool  # the manifest recorded a checksum and the file matches it


def closed_mode() -> bool:
    return os.environ.get(CLOSED_MODE_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def _check_destination(dest: Path) -> None:
    resolved = dest.resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise FetchRefused(f"{dest} is inside the repository; fetched files stay out of git")


def _check_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise FetchRefused(f"{url}: only https from {', '.join(ALLOWED_HOSTS)}")


def _download(client: httpx.Client, url: str) -> bytes:
    _check_url(url)
    chunks, total = [], 0
    with client.stream("GET", url, headers={"User-Agent": USER_AGENT}) as response:
        if response.is_redirect:
            raise FetchRefused(f"{url}: redirected to {response.headers.get('location')}")
        response.raise_for_status()
        for block in response.iter_bytes():
            total += len(block)
            if total > MAX_BYTES:
                raise FetchRefused(f"{url}: larger than {MAX_BYTES} bytes")
            chunks.append(block)
    return b"".join(chunks)


def fetch(
    corpus: production.Corpus,
    dest: Path,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
    only: set[str] | None = None,
) -> list[Fetched]:
    """Download every document with a `source.url` into `dest`, under its manifest file name.

    A file whose recorded sha256 differs is deleted and reported: the source changed, or the
    download is not the document. A document with no recorded checksum is kept and its size and
    checksum are returned, for the manifest."""
    if closed_mode():
        raise FetchRefused(
            f"{CLOSED_MODE_ENV} is set: the fetch needs the network, which closed mode withholds"
        )
    _check_destination(dest)
    dest.mkdir(parents=True, exist_ok=True)
    done: list[Fetched] = []
    with httpx.Client(timeout=120.0, transport=transport) as client:
        for doc in corpus.documents:
            source = doc.source or {}
            if not source.get("url") or (only and doc.id not in only):
                continue
            if done:
                sleep(PAUSE_S)
            data = _download(client, source["url"])
            if doc.path.suffix.lower() == ".pdf" and not data.startswith(b"%PDF-"):
                raise FetchRefused(f"{doc.id}: the download is not a PDF")
            digest = hashlib.sha256(data).hexdigest()
            expected = source.get("sha256")
            if expected and digest != expected:
                raise FetchRefused(f"{doc.id}: sha256 {digest} differs from the manifest")
            target = dest / doc.path.name
            target.write_bytes(data)
            done.append(Fetched(doc.id, target, len(data), digest, bool(expected)))
    return done
