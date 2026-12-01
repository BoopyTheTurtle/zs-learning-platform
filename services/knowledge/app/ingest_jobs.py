"""Background ingestion (#254, DOC-01, DOC-04, NFR-01).

An upload stores the original, adds the version in status `uploaded` with a row in
`version_ingestion`, and returns. A worker thread in this service claims the row and runs four
stages in order: `scan`, `extract`, `render`, `index` (chunking and embedding). Each stage keeps a
status and an error on the row. The version publishes in the transaction that finishes the last
stage (upload is still approval, ADR-0016); nothing is searchable or shown before.

A failed stage stops the job with its code and message. A retry resumes at that stage: the stages
already done stay done. What a later stage needs from an earlier one it reads again from the
stored original (the extraction runs again, which is deterministic) or from the stored rendering
(the text of each page). A withdrawn version stops the job at the next stage boundary.

The database is the queue: no other queue technology. A worker claims the oldest queued row with
`FOR UPDATE SKIP LOCKED`. A row that stays `running` past the lease lost its worker (a restart or
a crash); it returns to the queue, and after the attempt limit it fails with a retry offered, so a
job is never stuck.
"""

import copy
import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Connection, Engine, Row, func, select, text, update

from app import indexing, repo
from app.audit import AuditSink
from app.config import Settings
from app.embedding_store import EmbeddingTableError
from app.errors import error
from app.gateway import Gateway, GatewayError, GatewayPolicyError
from app.ingestion import render
from app.ingestion.blobstore import BlobError, BlobStore
from app.ingestion.filetype import Format
from app.ingestion.pipeline import (
    IngestConfig,
    IngestError,
    check_archives,
    chunk_pages,
    extract_checked,
    place_units,
    render_pages,
    scan_file,
)
from app.ingestion.scanner import Scanner
from app.ingestion.text import detect_language
from app.publication import audit_publication, embed_batches, supersede_current
from app.tables import documents, version_ingestion, versions

log = logging.getLogger("knowledge.ingest")

STAGES = ("scan", "extract", "render", "index")
IN_PROGRESS = ("uploaded", "scanned", "processed")  # statuses of a version that is not published
UNKNOWN_LANGUAGE = "und"  # until the extract stage detects it

# Failures a retry cannot cure: the uploader needs another file.
NOT_RETRYABLE = frozenset(
    {
        "malware_detected",
        "archive_rejected",
        "active_content_rejected",
        "invalid_content",
        "no_text",
        "unsupported_type",
        "type_mismatch",
        "classified_material_rejected",
        "render_page_mismatch",
    }
)
# Withdrawal and retry may touch a job in these states.
OPEN_STATES = ("queued", "running", "failed")

# An upload wakes the worker at once; without it the worker looks every `ingest_poll_s` seconds.
WAKE = threading.Event()


def kick(version_id: uuid.UUID) -> None:
    """Tell the worker there is work. The row in the database is the queue; this only saves the
    wait for the next look."""
    WAKE.set()


def get_kick() -> Callable[[uuid.UUID], None]:
    """The way a route wakes the worker; a test replaces it."""
    return kick


def _now() -> str:
    return datetime.now(UTC).isoformat()


def new_stages() -> list[dict]:
    return [
        {"stage": name, "status": "pending", "started_at": None, "finished_at": None, "error": None}
        for name in STAGES
    ]


class Stopped(Exception):
    """The version was withdrawn: the job stops and publishes nothing."""


class StageFailed(Exception):
    def __init__(self, code: str, message: str, retryable: bool | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = code not in NOT_RETRYABLE if retryable is None else retryable


def _stage(stages: list[dict], name: str) -> dict:
    return next(item for item in stages if item["stage"] == name)


def _lock_job(conn: Connection, version_id: uuid.UUID) -> Row | None:
    return conn.execute(
        select(version_ingestion)
        .where(version_ingestion.c.version_id == version_id)
        .with_for_update()
    ).first()


# --- routes: retry and withdraw ---


def retry(conn: Connection, version_id: uuid.UUID) -> None:
    """Queue a failed job again; the failed stage runs next, the done stages stay done. The caller
    has checked who may ask."""
    job = _lock_job(conn, version_id)
    if job is None or job.state != "failed":
        raise error(409, "ingestion_not_failed", "The version's ingestion has not failed.")
    if not job.retryable:
        raise error(
            409,
            "ingestion_not_retryable",
            "A retry cannot cure this failure. Upload another file.",
        )
    stages = copy.deepcopy(job.stages)
    for item in stages:
        if item["status"] == "failed":
            item.update(status="pending", started_at=None, finished_at=None, error=None)
    conn.execute(
        update(version_ingestion)
        .where(version_ingestion.c.version_id == version_id)
        .values(
            state="queued",
            stages=stages,
            retryable=False,
            attempts=0,
            locked_at=None,
            updated_at=func.now(),
        )
    )


def stop(conn: Connection, version_id: uuid.UUID) -> bool:
    """Stop the job of a version that was withdrawn before it published. False when the version
    has no open job (a version stored before #254)."""
    job = _lock_job(conn, version_id)
    if job is None or job.state not in OPEN_STATES:
        return False
    conn.execute(
        update(version_ingestion)
        .where(version_ingestion.c.version_id == version_id)
        .values(state="stopped", retryable=False, locked_at=None, updated_at=func.now())
    )
    return True


# --- the queue ---


def requeue_stale(conn: Connection, settings: Settings) -> int:
    """Take back the jobs whose worker is gone. Returns how many came back or failed."""
    rows = conn.execute(
        select(version_ingestion)
        .where(
            version_ingestion.c.state == "running",
            version_ingestion.c.locked_at
            < func.now() - func.make_interval(0, 0, 0, 0, 0, 0, settings.ingest_lease_s),
        )
        .with_for_update(skip_locked=True)
    ).all()
    for job in rows:
        stages = copy.deepcopy(job.stages)
        open_stage = next((i for i in stages if i["status"] in ("running", "pending")), None)
        if job.attempts >= settings.ingest_max_attempts:
            if open_stage is not None:
                open_stage.update(
                    status="failed",
                    finished_at=_now(),
                    error={
                        "code": "worker_interrupted",
                        "message": "The service stopped while the stage ran. Try again.",
                    },
                )
            values = {"state": "failed", "retryable": True}
        else:
            for item in stages:
                if item["status"] == "running":
                    item.update(status="pending", started_at=None)
            values = {"state": "queued"}
        conn.execute(
            update(version_ingestion)
            .where(version_ingestion.c.version_id == job.version_id)
            .values(stages=stages, locked_at=None, updated_at=func.now(), **values)
        )
        log.warning("ingestion of version %s lost its worker: %s", job.version_id, values["state"])
    return len(rows)


def claim(engine: Engine, settings: Settings) -> uuid.UUID | None:
    """The oldest queued job, now running under this worker; None when nothing waits."""
    with engine.begin() as conn:
        requeue_stale(conn, settings)
        row = conn.execute(
            text(
                "UPDATE version_ingestion SET state = 'running', attempts = attempts + 1,"
                " locked_at = now(), updated_at = now()"
                " WHERE version_id = (SELECT version_id FROM version_ingestion"
                " WHERE state = 'queued' ORDER BY created_at, version_id"
                " FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING version_id"
            )
        ).first()
    return row.version_id if row else None


# --- the stages ---


@dataclass
class Run:
    """What one pass over a job holds in memory: the file and what the stages made of it."""

    version: Row
    data: bytes
    extracted: object = None
    units: list | None = None
    page_count: int | None = None
    page_texts: list[str] | None = None
    loaded: bool = False  # units are placed on pages


class Processor:
    def __init__(
        self,
        engine: Engine,
        scanner: Scanner,
        blobs: BlobStore,
        gateway: Gateway,
        sink: AuditSink,
        settings: Settings,
    ):
        self.engine = engine
        self.scanner = scanner
        self.blobs = blobs
        self.gateway = gateway
        self.sink = sink
        self.settings = settings
        self.config = IngestConfig.from_settings(settings)

    def drain(self) -> int:
        """Run every queued job now, in this thread (tests and one-off tools). Returns the
        number run."""
        count = 0
        while (version_id := claim(self.engine, self.settings)) is not None:
            self.run(version_id)
            count += 1
        return count

    def run(self, version_id: uuid.UUID) -> None:
        """Run a claimed job from its first stage that is not done. Never raises: a failure is
        recorded on the job."""
        try:
            self._run(version_id)
        except Stopped:
            log.info("ingestion of version %s stopped: withdrawn", version_id)
        except StageFailed as exc:  # raised outside a stage: the file could not be read
            self._fail(version_id, self._current_stage(version_id), exc)
        except Exception:
            log.exception("ingestion of version %s failed unexpectedly", version_id)
            self._fail(
                version_id,
                self._current_stage(version_id),
                StageFailed(
                    "internal_error", "The service failed while processing the file.", True
                ),
            )

    def _run(self, version_id: uuid.UUID) -> None:
        version = self._load(version_id)
        if version.status == "withdrawn":
            raise Stopped
        try:
            data = self.blobs.get(version.blob_key)
        except BlobError as exc:
            raise StageFailed(
                "storage_unavailable", "The file store is unavailable. Try again later.", True
            ) from exc
        run = Run(version=version, data=data)
        for name in STAGES:
            with self.engine.connect() as conn:
                job = _lock_job_read(conn, version_id)
            if job is None or job.state == "stopped":
                raise Stopped
            if _stage(job.stages, name)["status"] == "done":
                continue
            if self._load(version_id).status == "withdrawn":
                self._mark_stopped(version_id)
                raise Stopped
            self._mutate(
                version_id, lambda st, name=name: _begin(st, name), state="running", beat=True
            )
            try:
                getattr(self, f"_{name}")(run)
            except IngestError as exc:
                self._fail(version_id, name, StageFailed(exc.code, exc.message))
                return
            except BlobError:
                self._fail(
                    version_id,
                    name,
                    StageFailed(
                        "storage_unavailable", "The file store is unavailable. Try again later."
                    ),
                )
                return
            except StageFailed as exc:
                self._fail(version_id, name, exc)
                return
            if name != "index":  # the index stage finishes inside the publishing transaction
                self._mutate(version_id, lambda st, name=name: _finish(st, name))

    # --- storage of the job's state ---

    def _load(self, version_id: uuid.UUID) -> Row:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(versions, documents.c.title, documents.c.classification)
                .join(documents, documents.c.id == versions.c.document_id)
                .where(versions.c.id == version_id)
            ).first()
        if row is None:
            raise Stopped
        return row

    def _mutate(
        self,
        version_id: uuid.UUID,
        change: Callable[[list[dict]], None],
        *,
        state: str | None = None,
        beat: bool = False,
    ) -> None:
        """Change the job's stages under its row lock; Stopped when it was stopped meanwhile."""
        with self.engine.begin() as conn:
            job = _lock_job(conn, version_id)
            if job is None or job.state == "stopped":
                raise Stopped
            stages = copy.deepcopy(job.stages)
            change(stages)
            values: dict = {"stages": stages, "updated_at": func.now()}
            if state:
                values["state"] = state
            if beat:
                values["locked_at"] = func.now()
            conn.execute(
                update(version_ingestion)
                .where(version_ingestion.c.version_id == version_id)
                .values(**values)
            )

    def _fail(self, version_id: uuid.UUID, name: str | None, exc: StageFailed) -> None:
        def mark(stages: list[dict]) -> None:
            item = (
                _stage(stages, name)
                if name
                else next((i for i in stages if i["status"] != "done"), stages[-1])
            )
            item.update(
                status="failed",
                finished_at=_now(),
                error={"code": exc.code, "message": exc.message},
            )

        log.warning("ingestion of version %s failed: %s", version_id, exc.code)
        try:
            with self.engine.begin() as conn:
                job = _lock_job(conn, version_id)
                if job is None or job.state == "stopped":
                    return
                stages = copy.deepcopy(job.stages)
                mark(stages)
                conn.execute(
                    update(version_ingestion)
                    .where(version_ingestion.c.version_id == version_id)
                    .values(
                        state="failed",
                        stages=stages,
                        retryable=exc.retryable,
                        locked_at=None,
                        updated_at=func.now(),
                    )
                )
        except Exception:
            log.exception("could not record the failure of version %s", version_id)

    def _current_stage(self, version_id: uuid.UUID) -> str | None:
        with self.engine.connect() as conn:
            job = _lock_job_read(conn, version_id)
        if job is None:
            return None
        running = next((i for i in job.stages if i["status"] == "running"), None)
        return running["stage"] if running else None

    def _mark_stopped(self, version_id: uuid.UUID) -> None:
        with self.engine.begin() as conn:
            stop(conn, version_id)

    def _set_version(self, version_id: uuid.UUID, when: str | None = None, **columns) -> None:
        """Change the version's row and, with `when`, stamp that lifecycle moment."""
        with self.engine.begin() as conn:
            if when:
                times = conn.execute(
                    select(versions.c.stage_times)
                    .where(versions.c.id == version_id)
                    .with_for_update()
                ).scalar_one()
                columns["stage_times"] = {**times, when: _now()}
            repo.set_status(conn, version_id, columns.pop("status"), **columns)

    # --- one method per stage ---

    def _scan(self, run: Run) -> None:
        version = run.version
        fmt = Format(version.format)
        check_archives(fmt, run.data, self.config)
        try:
            scan = scan_file(run.data, version.filename, self.scanner)
        except IngestError as exc:
            if exc.code == "malware_detected":
                self._delete_original(version)  # the stored file goes at once
            raise
        self._set_version(version.id, "scanned", status="scanned", scanner=scan.scanner)

    def _extract(self, run: Run) -> None:
        version = run.version
        try:
            self._extracted(run)
        except IngestError as exc:
            if exc.code == "classified_material_rejected":
                self._delete_original(version)  # state secrets never stay on the platform
            raise
        if version.language == UNKNOWN_LANGUAGE:
            language = detect_language(run.extracted.full_text())
            with self.engine.begin() as conn:
                conn.execute(
                    update(versions).where(versions.c.id == version.id).values(language=language)
                )
                conn.execute(
                    update(documents)
                    .where(
                        documents.c.id == version.document_id,
                        documents.c.language == UNKNOWN_LANGUAGE,
                    )
                    .values(language=language)
                )
        self._set_version(version.id, "extracted", status="scanned")

    def _extracted(self, run: Run):
        """The extraction of the stored original, run once per pass; a stage that resumes after
        the extract stage runs it again."""
        if run.extracted is None:
            run.extracted = extract_checked(Format(run.version.format), run.data, self.config)
        return run.extracted

    def _render(self, run: Run) -> None:
        version = run.version
        fmt = Format(version.format)
        extracted = self._extracted(run)
        rendered, units, page_count = render_pages(fmt, run.data, extracted, self.config)
        if rendered is not None:
            try:
                render.save(self.blobs, version.blob_key, rendered)
                render.save_page_texts(self.blobs, version.blob_key, rendered.page_texts)
            finally:
                rendered.close()
            run.page_texts = rendered.page_texts
        run.units, run.page_count, run.loaded = units, page_count, True
        self._set_version(version.id, "rendered", status="processed", page_count=page_count)

    def _place(self, run: Run) -> None:
        """The units on their pages, for an index stage that resumes after the render stage."""
        if run.loaded:
            return
        extracted = self._extracted(run)
        if self.config.render is not None:
            run.page_texts = render.load_page_texts(self.blobs, run.version.blob_key)
        run.units, run.page_count = place_units(
            Format(run.version.format), extracted, run.page_texts
        )
        run.loaded = True

    def _index(self, run: Run) -> None:
        version = run.version
        self._place(run)
        chunks, coverage = chunk_pages(
            Format(version.format), run.units, run.page_count, run.page_texts
        )
        index_texts = [
            indexing.index_text(version.title, draft.heading_path, draft.text) for draft in chunks
        ]
        try:
            model, vectors = embed_batches(
                self.gateway,
                index_texts,
                version.classification,
                self.settings.embed_batch_size,
                self.settings.embedding_dimensions,
            )
        except GatewayPolicyError as exc:
            raise StageFailed(
                "embedding_policy_refused",
                "The model gateway may not receive a document with this classification.",
                True,
            ) from exc
        except GatewayError as exc:
            log.error("embedding failed: %s", exc)
            raise StageFailed(
                "embedding_unavailable",
                "The embedding model is unavailable. Try again later.",
                True,
            ) from exc
        try:
            superseded = self._publish(run, chunks, coverage, model, vectors)
        except EmbeddingTableError as exc:
            log.error("embedding refused: %s", exc)
            raise StageFailed(
                "embedding_unavailable",
                "The embedding model is unavailable. Try again later.",
                True,
            ) from exc
        if superseded is _OUTDATED:
            return
        if coverage.warnings:
            log.warning(
                "coverage warning for version %s: %s (extracted %d, indexed %d, empty pages %s)",
                version.id,
                ",".join(coverage.warnings),
                coverage.chars_extracted,
                coverage.chars_indexed,
                list(coverage.empty_pages),
            )
        audit_publication(
            self.sink,
            version.created_by,
            version_id=version.id,
            document_id=version.document_id,
            version_number=version.version_number,
            classification=version.classification,
            chunks=len(chunks),
            model=model,
            superseded=superseded,
        )

    def _publish(self, run: Run, chunks, coverage, model: str, vectors):
        """One transaction: the previous version superseded, this one published with its chunks
        and embeddings, the job done. Stopped when the version was withdrawn meanwhile."""
        version = run.version
        with self.engine.begin() as conn:
            status = conn.execute(
                select(versions.c.status).where(versions.c.id == version.id).with_for_update()
            ).scalar_one()
            job = _lock_job(conn, version.id)
            if status == "withdrawn" or job is None or job.state == "stopped":
                raise Stopped
            repo.lock_document(conn, version.document_id)
            current = repo.published_version_of(conn, version.document_id)
            times = conn.execute(
                select(versions.c.stage_times).where(versions.c.id == version.id)
            ).scalar_one()
            stages = copy.deepcopy(job.stages)
            _finish(stages, "index")
            superseded = None
            if current is not None and current.version_number > version.version_number:
                # A newer version published first: this one is already out of date.
                repo.set_status(
                    conn, version.id, "superseded", stage_times={**times, "indexed": _now()}
                )
                superseded = _OUTDATED
            else:
                superseded = supersede_current(conn, version.document_id)
                pairs = repo.insert_chunks(
                    conn,
                    version_id=version.id,
                    document_id=version.document_id,
                    language=_language_of(conn, version.id),
                    classification=version.classification,
                    sha256=version.sha256,
                    drafts=chunks,
                    title=version.title,
                )
                repo.store_embeddings(conn, pairs, vectors, model)
                repo.set_coverage(conn, version.id, coverage, len(chunks))
                repo.set_status(
                    conn,
                    version.id,
                    "published",
                    published_at=func.now(),
                    published_by=version.created_by,
                    stage_times={**times, "indexed": _now()},
                )
            conn.execute(
                update(version_ingestion)
                .where(version_ingestion.c.version_id == version.id)
                .values(
                    state="done",
                    stages=stages,
                    retryable=False,
                    locked_at=None,
                    updated_at=func.now(),
                )
            )
        return superseded

    def _delete_original(self, version: Row) -> None:
        try:
            self.blobs.delete(version.blob_key)
            render.discard(self.blobs, version.blob_key)
        except BlobError:
            log.error("could not remove the stored file of version %s", version.id)


_OUTDATED = object()


def _language_of(conn: Connection, version_id: uuid.UUID) -> str:
    return conn.execute(select(versions.c.language).where(versions.c.id == version_id)).scalar_one()


def _lock_job_read(conn: Connection, version_id: uuid.UUID) -> Row | None:
    return conn.execute(
        select(version_ingestion).where(version_ingestion.c.version_id == version_id)
    ).first()


def _begin(stages: list[dict], name: str) -> None:
    _stage(stages, name).update(status="running", started_at=_now(), finished_at=None, error=None)


def _finish(stages: list[dict], name: str) -> None:
    _stage(stages, name).update(status="done", finished_at=_now(), error=None)


# --- the worker ---


class Worker(threading.Thread):
    """Claims queued jobs one at a time and runs them. It looks again after `ingest_poll_s`
    seconds, or when an upload wakes it."""

    def __init__(self, processor: Processor):
        super().__init__(name="ingestion-worker", daemon=True)
        self.processor = processor
        self._stopping = threading.Event()

    def run(self) -> None:
        settings = self.processor.settings
        while not self._stopping.is_set():
            WAKE.clear()
            try:
                version_id = claim(self.processor.engine, settings)
            except Exception:
                log.exception("the ingestion worker could not look for work")
                version_id = None
            if version_id is None:
                WAKE.wait(settings.ingest_poll_s)
                continue
            self.processor.run(version_id)

    def stop(self) -> None:
        self._stopping.set()
        WAKE.set()
