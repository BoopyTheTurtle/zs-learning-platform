"""Index and embed the published versions again, in place (#221, RAG-03).

    python -m app.tools.reindex            # every published version
    python -m app.tools.reindex --dry-run  # count them and change nothing

Run it once after a change to what the index reads (`app/indexing.py`, `app/stemmer.py`) or to
the embedding model, so documents already uploaded gain the change. For each published
version it rebuilds the index text and the keyword vectors of the chunks and replaces their
embeddings, computed from the index text. A chunk keeps its id, its text, and its
classification; no version changes status, and nothing is published, withdrawn, or reclassified.

It does not chunk again. A chunk keeps the boundaries it was cut with, so a document stored before
unit chunking (#268) keeps its old chunks, with no `unit_id`, until its file is uploaded again as
a new version.

One version is one transaction. A version the gateway cannot embed stays exactly as it was and
is reported; the run goes on and exits 1. A second run writes the same index again, so the
command is safe to repeat. Each version is embedded under its document's classification, and the
gateway refuses what its provider may not receive.

It connects as `knowledge_rw` (KNOWLEDGE_DATABASE_URL_RW) and calls the gateway as the service
does (KNOWLEDGE_GATEWAY_URL, JWT_SECRET). In the stack:

    docker compose exec knowledge uv run --no-dev python -m app.tools.reindex
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import Engine

from app import repo
from app.config import Settings, get_settings
from app.db import get_rw_engine
from app.gateway import Gateway, GatewayError, HttpGateway
from app.publication import embed_batches

EXIT_FAILED = 1


@dataclass
class Report:
    versions: int = 0  # versions indexed and embedded again (counted, in a dry run)
    chunks: int = 0
    skipped: int = 0  # no longer published when their turn came
    failed: int = 0  # the gateway could not embed them; unchanged


def run(
    engine: Engine,
    gateway: Gateway,
    settings: Settings,
    *,
    dry_run: bool = False,
    say: Callable[[str], None] = lambda line: None,
) -> Report:
    report = Report()
    with engine.connect() as conn:
        versions = repo.published_versions(conn)
    for version in versions:
        name = f"{version.document_id} v{version.version_number}"
        with engine.connect() as conn:
            entries = repo.index_entries(conn, version.id, version.title)
        if dry_run:
            report.versions += 1
            report.chunks += len(entries)
            say(f"would index {name}: {len(entries)} chunks")
            continue
        rows = [(item.chunk_id, item.index_text) for item in entries]
        # The model call happens before the transaction opens, so no row stays locked while it
        # runs.
        try:
            model, vectors = embed_batches(
                gateway,
                [item.index_text for item in entries],
                version.classification,
                settings.embed_batch_size,
            )
        except GatewayError as exc:
            report.failed += 1
            say(f"FAILED {name}: {exc}")
            continue
        with engine.begin() as conn:
            # A version withdrawn or superseded since the list was read has lost its chunks.
            if not repo.lock_published_version(conn, version.id):
                report.skipped += 1
                say(f"skipped {name}: no longer published")
                continue
            repo.write_index(conn, entries)
            repo.replace_embeddings(conn, rows, vectors, model)
        report.versions += 1
        report.chunks += len(entries)
        say(f"indexed {name}: {len(entries)} chunks, embedding model {model}")
    return report


def exit_code(report: Report) -> int:
    return EXIT_FAILED if report.failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.tools.reindex",
        description="Index and embed the published versions again, in place.",
    )
    parser.add_argument("--dry-run", action="store_true", help="count, change nothing")
    args = parser.parse_args(argv)
    settings = get_settings()
    report = run(get_rw_engine(), HttpGateway(settings), settings, dry_run=args.dry_run, say=print)
    verb = "would index" if args.dry_run else "indexed"
    print(
        f"{verb} {report.versions} versions ({report.chunks} chunks); "
        f"skipped {report.skipped}; failed {report.failed}"
    )
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
