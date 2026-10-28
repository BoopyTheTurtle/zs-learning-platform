"""The ingestion pipeline: bytes in, chunks out. It touches no database and no disk.

Stages, in order: size and type checks, malware scan, extraction, state-secret check, chunking.
The first failure stops the run with an `IngestError`; the caller stores nothing. The route
persists a successful run as a version in `in_review` (spec 5.1).
"""

import hashlib
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import PurePosixPath, PureWindowsPath

from app.config import Settings
from app.ingestion import classified
from app.ingestion.chunker import ChunkDraft, chunk
from app.ingestion.extractors import ExtractionError, ExtractLimits, Unit
from app.ingestion.filetype import EXTENSIONS, OFFICE_FORMATS, Format, detect_format
from app.ingestion.isolated import ExtractionTimeout, extract_isolated
from app.ingestion.officeguard import check_package
from app.ingestion.scanner import Scanner, ScannerUnavailable, ScanResult
from app.ingestion.text import detect_language
from app.ingestion.zipguard import ArchiveRejected, ZipBudget, check_archive

log = logging.getLogger("knowledge.ingestion")


@dataclass(frozen=True)
class IngestConfig:
    """Every limit the pipeline enforces. `from_settings` reads them from the environment."""

    max_bytes: int = 25 * 1024 * 1024
    # DOCX and PPTX carry embedded images, so they get a higher limit than PDF, TXT, and HTML.
    max_office_bytes: int = 100 * 1024 * 1024
    max_units: int = 50_000
    max_pdf_pages: int = 2000
    zip_budget: ZipBudget = ZipBudget()
    extract_timeout_s: float = 30.0  # zero extracts in-process (tests and debugging only)
    extract_memory_mb: int = 1024

    @classmethod
    def from_settings(cls, settings: Settings) -> "IngestConfig":
        return cls(
            max_bytes=settings.max_upload_bytes,
            max_office_bytes=settings.max_upload_bytes_office,
            max_units=settings.max_units,
            zip_budget=settings.zip_budget(),
            extract_timeout_s=settings.extract_timeout_s,
            extract_memory_mb=settings.extract_memory_mb,
        )

    @property
    def extract_limits(self) -> ExtractLimits:
        return ExtractLimits(self.max_units, self.max_pdf_pages, self.zip_budget)


DEFAULT_CONFIG = IngestConfig()


class IngestError(Exception):
    """A rejection with an HTTP status, a stable code, and a message for the uploader."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class Ingested:
    format: Format
    filename: str
    sha256: str
    size_bytes: int
    language: str
    page_count: int | None
    chunks: list[ChunkDraft]
    scan: ScanResult
    stage_times: dict[str, str] = field(default_factory=dict)  # lifecycle stage -> UTC time


_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def safe_filename(name: str) -> str:
    """The base name only, with no path or control character from the client, at most 200
    characters."""
    base = PurePosixPath(PureWindowsPath(_CONTROLS.sub("", name)).name).name.strip()
    return base[:200] or "upload"


def too_large(limit: int) -> IngestError:
    return IngestError(
        413, "file_too_large", f"The file is larger than the {limit // (1024 * 1024)} MB limit."
    )


def sanitize_units(units: list[Unit]) -> list[Unit]:
    """Hook for prompt-injection stripping (spec 5.3, ticket 09). It runs on extracted units
    before chunking, so chunks never hold the stripped text. Today it passes units through."""
    return units


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def ingest(
    data: bytes,
    filename: str,
    *,
    scanner: Scanner,
    config: IngestConfig = DEFAULT_CONFIG,
    language: str | None = None,
) -> Ingested:
    filename = safe_filename(filename)
    if not data:
        raise IngestError(422, "file_required", "The file is empty.")
    if len(data) > max(config.max_bytes, config.max_office_bytes):
        raise too_large(max(config.max_bytes, config.max_office_bytes))

    extension = PurePosixPath(filename).suffix.lower()
    claimed = EXTENSIONS.get(extension)
    detected = detect_format(data)
    if claimed is None or detected is None:
        raise IngestError(
            422, "unsupported_type", "Only PDF, DOCX, PPTX, TXT, and HTML files are accepted."
        )
    if claimed != detected:
        raise IngestError(
            422,
            "type_mismatch",
            f"The file name says {claimed.value.upper()}, "
            f"but the content is {detected.value.upper()}.",
        )

    limit = config.max_office_bytes if detected in OFFICE_FORMATS else config.max_bytes
    if len(data) > limit:
        raise too_large(limit)

    if detected in OFFICE_FORMATS:
        # Judge the container from its headers before anything inflates a member, the scanner
        # included.
        try:
            check_archive(data, config.zip_budget)
        except ArchiveRejected as exc:
            raise IngestError(422, "archive_rejected", str(exc)) from exc
    if detected == Format.PPTX:
        try:
            check_package(data, config.zip_budget)
        except ArchiveRejected as exc:
            raise IngestError(422, "active_content_rejected", str(exc)) from exc

    times = {"uploaded": _now()}
    try:
        scan = scanner.scan(data, filename)
    except ScannerUnavailable as exc:
        log.error("scanner unavailable: %s", exc)
        raise IngestError(
            503, "scanner_unavailable", "The malware scanner is unavailable. Try again later."
        ) from exc
    if not scan.clean:
        log.warning("upload rejected by scanner %s: %s", scan.scanner, scan.signature)
        raise IngestError(
            422,
            "malware_detected",
            f"The malware scanner flagged this file ({scan.signature}). It was not stored.",
        )
    times["scanned"] = _now()

    try:
        extracted = extract_isolated(
            detected,
            data,
            config.extract_limits,
            timeout_s=config.extract_timeout_s,
            memory_mb=config.extract_memory_mb,
        )
    except ExtractionTimeout as exc:
        raise IngestError(422, "extraction_timeout", str(exc)) from exc
    except ExtractionError as exc:
        raise IngestError(422, "extraction_failed", str(exc)) from exc
    if not extracted.has_text:
        raise IngestError(
            422,
            "no_text",
            "The file holds no extractable text. Scanned images need OCR, "
            "which is not available yet.",
        )
    times["extracted"] = _now()

    marking = classified.find_marking(extracted.lines())
    if marking:
        raise IngestError(
            422,
            "classified_material_rejected",
            "The document carries a state-secret marking. State secrets never enter the platform.",
        )

    chunks = chunk(sanitize_units(extracted.units))
    if not chunks:
        raise IngestError(422, "no_text", "The file holds headings but no body text.")
    times["in_review"] = _now()

    return Ingested(
        format=detected,
        filename=filename,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        language=language or detect_language(extracted.full_text()),
        page_count=extracted.page_count,
        chunks=chunks,
        scan=scan,
        stage_times=times,
    )
