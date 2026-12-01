"""Build the embedding table of the gateway's current model and switch search to it (#253,
RAG-07, principle 3).

    python -m app.tools.embeddings            # build, fill, and switch
    python -m app.tools.embeddings --dry-run  # name the model, count the chunks, change nothing

Swapping the embedding model takes three steps, and no code change:

1. Point the gateway at the new model and set KNOWLEDGE_EMBEDDING_DIMENSIONS to its vector size.
2. Restart the gateway and knowledge. The new model has no table yet: an upload answers 503
   `embedding_unavailable` until step 3 creates it, and search runs on keywords alone until
   step 3 switches to it.
3. Run this command.

The command asks the gateway for the model's name with a fixed probe text, classed `public`.
It refuses to go on when the vector size differs from KNOWLEDGE_EMBEDDING_DIMENSIONS. It
creates the model's table (`embeddings_<n>`, a `vector(<size>)` column with an HNSW index) or
reuses the one a stopped run left. It embeds every published chunk that table lacks, version by
version, each under its document's classification, so the gateway refuses what its provider
may not receive. When every published chunk has its vector, it points `active_embeddings` at
the new table and drops the old one, in one transaction.

A version the gateway cannot embed stays unembedded and is reported; the command then does not
switch and exits 1. A second run embeds only what is still missing, so the command is safe to
repeat. Run against the active model, it fills the gaps of the active table (a chunk the
migration `vector_index` left without a vector, for instance) and switches nothing. It changes
no chunk, status, or classification, and publishes nothing.

It connects as `knowledge_rw` (KNOWLEDGE_DATABASE_URL_RW) and calls the gateway as the service
does (KNOWLEDGE_GATEWAY_URL, JWT_SECRET). In the stack:

    docker compose exec knowledge uv run --no-dev python -m app.tools.embeddings
"""

import argparse
import sys
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, Engine, text

from app import embedding_store, repo
from app.config import Settings, get_settings
from app.db import get_rw_engine
from app.embedding_store import EmbeddingConfig
from app.gateway import Gateway, GatewayError, HttpGateway
from app.publication import EmbeddingSizeError, embed_batches

EXIT_FAILED = 1
PROBE = "embedding probe"  # names no document; classed public, so any provider may take it


@dataclass
class Report:
    model: str = ""
    dimensions: int = 0
    versions: int = 0  # versions with chunks embedded (counted, in a dry run)
    chunks: int = 0  # chunks embedded (counted, in a dry run)
    failed: int = 0  # versions the gateway could not embed; left without vectors
    switched: bool = False
    error: str = ""  # why the command stopped before embedding anything


def missing(conn: Connection, config: EmbeddingConfig | None, ids: list[uuid.UUID]) -> list:
    """The ids among `ids` with no vector in the configuration's table (all, with no table)."""
    if config is None or not ids:
        return list(ids)
    have = set(
        conn.execute(
            text(f"SELECT chunk_id FROM {config.table} WHERE chunk_id = ANY(:ids)"), {"ids": ids}
        ).scalars()
    )
    return [i for i in ids if i not in have]


def unembedded(conn: Connection, config: EmbeddingConfig) -> int:
    """Published chunks with no vector in the configuration's table."""
    return conn.execute(
        text(
            "SELECT count(*) FROM chunks c JOIN document_versions v ON v.id = c.version_id"
            f" WHERE v.status = 'published' AND NOT EXISTS"
            f" (SELECT 1 FROM {config.table} e WHERE e.chunk_id = c.id)"
        )
    ).scalar_one()


def run(
    engine: Engine,
    gateway: Gateway,
    settings: Settings,
    *,
    dry_run: bool = False,
    say: Callable[[str], None] = lambda line: None,
) -> Report:
    report = Report()
    try:
        probe = embed_batches(gateway, [PROBE], "public", 1, settings.embedding_dimensions)
    except EmbeddingSizeError as exc:
        report.error = str(exc)
        return report
    except GatewayError as exc:
        report.error = f"the gateway cannot embed: {exc}"
        return report
    report.model, report.dimensions = probe[0], settings.embedding_dimensions

    if dry_run:
        with engine.connect() as conn:
            config = embedding_store.find_config(conn, report.model, report.dimensions)
            if config is not None and config.status == "retired":
                config = None  # its table is gone; a run builds it again
            for version in repo.published_versions(conn):
                entries = repo.index_entries(conn, version.id, version.title)
                todo = missing(conn, config, [item.chunk_id for item in entries])
                report.versions += int(bool(todo))
                report.chunks += len(todo)
        say(f"would embed {report.chunks} chunks of {report.versions} versions")
        return report

    with engine.begin() as conn:
        config = embedding_store.building_config(conn, report.model, report.dimensions)
    say(f"table {config.table} ({config.status}) for {config.model_id!r}, {config.dimensions} dims")

    with engine.connect() as conn:
        versions = repo.published_versions(conn)
    for version in versions:
        name = f"{version.document_id} v{version.version_number}"
        with engine.connect() as conn:
            entries = repo.index_entries(conn, version.id, version.title)
            todo = set(missing(conn, config, [item.chunk_id for item in entries]))
        entries = [item for item in entries if item.chunk_id in todo]
        if not entries:
            continue
        # The model call happens before the transaction opens, so no row stays locked meanwhile.
        try:
            model, vectors = embed_batches(
                gateway,
                [item.index_text for item in entries],
                version.classification,
                settings.embed_batch_size,
                settings.embedding_dimensions,
            )
            if model != config.model_id:
                raise GatewayError(f"the gateway switched to {model!r} during the run")
        except GatewayError as exc:
            report.failed += 1
            say(f"FAILED {name}: {exc}")
            continue
        with engine.begin() as conn:
            if not repo.lock_published_version(conn, version.id):
                say(f"skipped {name}: no longer published")
                continue
            # A chunk replaced since it was read (by reindex) has gone; its vector with it.
            alive = set(
                conn.execute(
                    text("SELECT id FROM chunks WHERE id = ANY(:ids)"),
                    {"ids": [item.chunk_id for item in entries]},
                ).scalars()
            )
            pairs = [
                (e.chunk_id, v)
                for e, v in zip(entries, vectors, strict=True)
                if e.chunk_id in alive
            ]
            embedding_store.store(conn, [cid for cid, _ in pairs], [v for _, v in pairs], model)
        report.versions += 1
        report.chunks += len(pairs)
        say(f"embedded {name}: {len(pairs)} chunks")

    if report.failed:
        say(f"not switched: {report.failed} versions failed")
        return report
    with engine.begin() as conn:
        gaps = unembedded(conn, config)
        if gaps:
            say(f"not switched: {gaps} published chunks still lack a vector; run again")
            report.failed += 1
            return report
        previous = embedding_store.switch_to(conn, config)
    if config.status != "active":
        report.switched = True
        retired = (
            f"; retired {previous.model_id!r} and dropped {previous.table}" if previous else ""
        )
        say(f"switched search to {config.table}{retired}")
    return report


def exit_code(report: Report) -> int:
    return EXIT_FAILED if report.failed or report.error else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.tools.embeddings",
        description="Build the embedding table of the gateway's model and switch search to it.",
    )
    parser.add_argument("--dry-run", action="store_true", help="count, change nothing")
    args = parser.parse_args(argv)
    settings = get_settings()
    report = run(get_rw_engine(), HttpGateway(settings), settings, dry_run=args.dry_run, say=print)
    if report.error:
        print(f"stopped: {report.error}")
    else:
        verb = "would embed" if args.dry_run else "embedded"
        print(
            f"model {report.model!r} ({report.dimensions} dimensions): {verb} {report.chunks}"
            f" chunks of {report.versions} versions; failed {report.failed};"
            f" switched {'yes' if report.switched else 'no'}"
        )
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
