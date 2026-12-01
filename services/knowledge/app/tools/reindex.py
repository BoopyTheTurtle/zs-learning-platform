"""Chunk the published versions again, then index and embed them, in place (#221, #312, RAG-03,
DOC-10).

    python -m app.tools.reindex            # every published version
    python -m app.tools.reindex --dry-run  # count them and change nothing

Run it once after a change to the chunker (`app/ingestion/`) or to what the index reads
(`app/indexing.py`, `app/stemmer.py`), so documents already uploaded gain the change. A new
embedding model needs its own table first: `python -m app.tools.embeddings` builds it and
switches to it (#253). For each published version it reads the stored original from the blob store
and chunks it with the current chunker. The version keeps its id, status, classification, and
document, so a safety-critical mark (which sits on the document) and every citation of the
version stay as they are. The chunks keep the page numbers the stored rendering gives them. The
command stores the version's coverage (what was extracted and what is indexed), rebuilds the
index text and the keyword vectors, and replaces the embeddings.

When the new chunks equal the old ones, no chunk changes, and so no chunk id. When they differ,
the old chunks and their embeddings go and the new chunks take their place, in one transaction.
A version whose original cannot be read or chunked again (a missing blob, a rendering that
disagrees with the file) is reported and indexed as stored, as before #312. A version the
gateway cannot embed stays exactly as it was and is reported; the run goes on and exits 1. A
second run writes the same chunks and the same index again, so the command is safe to repeat.
Each version is embedded under its document's classification, and the gateway refuses what its
provider may not receive. No version changes status, and nothing is published, withdrawn, or
reclassified.

It connects as `knowledge_rw` (KNOWLEDGE_DATABASE_URL_RW) and calls the gateway as the service
does (KNOWLEDGE_GATEWAY_URL, JWT_SECRET). In the stack:

    docker compose exec knowledge uv run --no-dev python -m app.tools.reindex
"""

import argparse
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, Row

from app import indexing, repo
from app.config import Settings, get_settings
from app.db import get_rw_engine
from app.embedding_store import EmbeddingTableError
from app.gateway import Gateway, GatewayError, HttpGateway
from app.ingestion import render
from app.ingestion.blobstore import BlobError, BlobStore, build_blob_store
from app.ingestion.filetype import Format
from app.ingestion.pipeline import IngestConfig, IngestError, Rechunked, rechunk
from app.publication import embed_batches

EXIT_FAILED = 1


@dataclass
class Report:
    versions: int = 0  # versions indexed and embedded again (counted, in a dry run)
    chunks: int = 0
    rechunked: int = 0  # of those, versions whose chunks the new chunker changed
    unchunked: int = 0  # of those, versions whose original could not be chunked again
    skipped: int = 0  # no longer published when their turn came
    failed: int = 0  # the gateway could not embed them; unchanged


class Unchunkable(Exception):
    """The stored original cannot be chunked again."""


def stored_page_texts(
    version: Row, blobs: BlobStore, config: IngestConfig, original: bytes
) -> list[str] | None:
    """The text of each page of the version's stored rendering, or None when the version has no
    pages to place (it was uploaded without rendering) or is natively paged and rendering is off."""
    if version.page_count is None:
        return None
    if config.render is None:
        if version.format in (Format.PDF.value, Format.PPTX.value):
            return None  # the extractor numbered the units itself
        raise Unchunkable("the version has pages, and rendering is off")
    if version.format == Format.PDF.value:
        pdf = original
    else:
        try:
            pdf = blobs.get(render.pdf_key(version.blob_key))
        except BlobError as exc:
            raise Unchunkable("the stored rendering is missing") from exc
    with tempfile.TemporaryDirectory(prefix="rechunk-") as scratch:
        try:
            return render.rasterize(pdf, Path(scratch), config.render)
        except render.RenderError as exc:
            raise Unchunkable(exc.message) from exc


def rechunk_stored(version: Row, blobs: BlobStore, config: IngestConfig) -> Rechunked:
    """The version's original, chunked again with the current chunker."""
    try:
        original = blobs.get(version.blob_key)
    except BlobError as exc:
        raise Unchunkable("the original is missing from the blob store") from exc
    texts = stored_page_texts(version, blobs, config, original)
    try:
        return rechunk(Format(version.format), original, config=config, page_texts=texts)
    except IngestError as exc:
        raise Unchunkable(exc.message) from exc


def run(
    engine: Engine,
    gateway: Gateway,
    settings: Settings,
    *,
    dry_run: bool = False,
    say: Callable[[str], None] = lambda line: None,
    blobs: BlobStore | None = None,
) -> Report:
    report = Report()
    blobs = blobs or build_blob_store(settings)
    config = IngestConfig.from_settings(settings)
    with engine.connect() as conn:
        versions = repo.published_versions(conn)
    for version in versions:
        name = f"{version.document_id} v{version.version_number}"
        with engine.connect() as conn:
            old_shape = repo.chunk_shape(conn, version.id)
        try:
            new = rechunk_stored(version, blobs, config)
        except Unchunkable as exc:
            new = None
            report.unchunked += 1
            say(f"not chunked again {name}: {exc}; indexed as stored")
        replace = new is not None and repo.draft_shape(new.chunks) != old_shape
        if replace:
            rows = repo.chunk_rows(
                new.chunks,
                version_id=version.id,
                document_id=version.document_id,
                language=version.language,
                classification=version.classification,
                sha256=version.sha256,
            )
            entries = [
                indexing.entry(row["id"], version.title, row["heading_path"], row["text"])
                for row in rows
            ]
        else:
            rows = []
            with engine.connect() as conn:
                entries = repo.index_entries(conn, version.id, version.title)
        if dry_run:
            report.versions += 1
            report.chunks += len(entries)
            report.rechunked += int(replace)
            if replace:
                say(f"would chunk {name} again: {len(old_shape)} -> {len(entries)} chunks")
            else:
                say(f"would index {name}: {len(entries)} chunks")
            continue
        to_embed = [(item.chunk_id, item.index_text) for item in entries]
        # The model call happens before the transaction opens, so no row stays locked while it
        # runs.
        try:
            model, vectors = embed_batches(
                gateway,
                [item.index_text for item in entries],
                version.classification,
                settings.embed_batch_size,
                settings.embedding_dimensions,
            )
        except GatewayError as exc:
            report.failed += 1
            say(f"FAILED {name}: {exc}")
            continue
        try:
            with engine.begin() as conn:
                # A version withdrawn or superseded since the list was read has lost its chunks.
                if not repo.lock_published_version(conn, version.id):
                    report.skipped += 1
                    say(f"skipped {name}: no longer published")
                    continue
                if replace:
                    repo.replace_chunks(conn, version.id, rows, version.title)
                else:
                    repo.write_index(conn, entries)
                if new is not None:
                    repo.set_coverage(conn, version.id, new.coverage, len(entries))
                repo.replace_embeddings(conn, to_embed, vectors, model)
        except EmbeddingTableError as exc:
            # The gateway serves another model than the active table holds (#253).
            report.failed += 1
            say(f"FAILED {name}: {exc}")
            continue
        report.versions += 1
        report.chunks += len(entries)
        report.rechunked += int(replace)
        what = f"chunked again, {len(old_shape)} -> {len(entries)} chunks" if replace else "indexed"
        say(f"{what} {name}: {len(entries)} chunks, embedding model {model}")
    return report


def exit_code(report: Report) -> int:
    return EXIT_FAILED if report.failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.tools.reindex",
        description="Chunk the published versions again, then index and embed them, in place.",
    )
    parser.add_argument("--dry-run", action="store_true", help="count, change nothing")
    args = parser.parse_args(argv)
    settings = get_settings()
    report = run(get_rw_engine(), HttpGateway(settings), settings, dry_run=args.dry_run, say=print)
    verb = "would index" if args.dry_run else "indexed"
    print(
        f"{verb} {report.versions} versions ({report.chunks} chunks); "
        f"chunked again {report.rechunked}; not chunked again {report.unchunked}; "
        f"skipped {report.skipped}; failed {report.failed}"
    )
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
