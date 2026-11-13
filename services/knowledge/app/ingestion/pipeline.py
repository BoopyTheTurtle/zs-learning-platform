"""The ingestion pipeline: bytes in, chunks out. It touches no database and no disk.

Stages, in order: size and type checks, archive guards, malware scan, extraction, OCR (only for
a PDF whose own text is missing or damaged), state-secret check, render (PDF and page images),
page assignment, chunking. The converter and the OCR engine run only after the scan, so they
never see an unscanned file. The first failure stops the run with an `IngestError`;
the caller stores nothing. The route persists a successful run as a version in `in_review`
(spec 5.1). A run that rendered pages holds a temporary directory of images: the caller stores
them with `render.save` and calls `Ingested.close()`.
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
from app.ingestion.extractors import ExtractedDoc, ExtractionError, ExtractLimits, Unit
from app.ingestion.filetype import EXTENSIONS, OFFICE_FORMATS, Format, detect_format
from app.ingestion.isolated import ExtractionTimeout, extract_isolated
from app.ingestion.ocr import OcrConfig, OcrEngine, OcrError, needs_ocr, read_document
from app.ingestion.officeguard import check_package
from app.ingestion.paging import assign_pages
from app.ingestion.render import RenderConfig, Rendered, RenderError, render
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
    # None skips the render stage (tests that need no pages); `from_settings` sets it unless
    # KNOWLEDGE_RENDER_ENABLED is false.
    render: RenderConfig | None = None
    ocr: OcrConfig = OcrConfig()  # applies only when `ingest` is given an engine

    @classmethod
    def from_settings(cls, settings: Settings) -> "IngestConfig":
        return cls(
            max_bytes=settings.max_upload_bytes,
            max_office_bytes=settings.max_upload_bytes_office,
            max_units=settings.max_units,
            zip_budget=settings.zip_budget(),
            extract_timeout_s=settings.extract_timeout_s,
            extract_memory_mb=settings.extract_memory_mb,
            render=RenderConfig.from_settings(settings) if settings.render_enabled else None,
            ocr=OcrConfig.from_settings(settings),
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
    rendered: Rendered | None = None  # the PDF and page images; None when rendering is off
    text_source: str = "file"  # `ocr` when an engine read the page images (DOC-03)
    ocr_engine: str | None = None  # the engine's name; None for `file`

    def close(self) -> None:
        """Drop the temporary page images. Safe to call twice."""
        if self.rendered is not None:
            self.rendered.close()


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


def _place_on_pages(
    fmt: Format,
    units: list[Unit],
    native_pages: int | None,
    rendered: Rendered,
) -> tuple[list[Unit], int]:
    """The units with the rendered PDF's page numbers, and the page count.

    PDF and PPTX numbered their units already (a PPTX unit's page is its slide). The rendered
    pages must match that count, or a citation would show the wrong page. DOCX, TXT, and HTML
    have no pages of their own, so the rendered PDF's text says where each unit lands."""
    if fmt in (Format.PDF, Format.PPTX):
        if native_pages != rendered.page_count:
            what = "slides" if fmt == Format.PPTX else "pages"
            raise RenderError(
                "render_page_mismatch",
                f"The file has {native_pages} {what}, but {rendered.page_count} were drawn. "
                "Upload it as a PDF.",
            )
        return units, rendered.page_count
    texts = dict(enumerate(rendered.page_texts, start=1))
    return assign_pages(units, texts), rendered.page_count


def _read_by_ocr(
    data: bytes, extracted: ExtractedDoc, engine: OcrEngine, config: IngestConfig
) -> ExtractedDoc:
    """The text an OCR engine reads from the pages of a PDF whose own text is unusable. A PDF
    the engine reads nothing from keeps what text it had."""
    try:
        read = read_document(
            data, extracted.page_count or 0, engine, config.ocr, config.render or RenderConfig()
        )
    except (OcrError, RenderError) as exc:
        raise IngestError(exc.status, exc.code, exc.message) from exc
    if len(read.units) > config.max_units:
        raise IngestError(
            422,
            "extraction_failed",
            f"The document has more than {config.max_units} paragraphs and headings.",
        )
    return read if read.has_text else extracted


def ingest(
    data: bytes,
    filename: str,
    *,
    scanner: Scanner,
    config: IngestConfig = DEFAULT_CONFIG,
    language: str | None = None,
    ocr_engine: OcrEngine | None = None,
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
    # The state-secret check reads the file's own text and what OCR read: either may hold the
    # marking the other missed (SEC-01).
    lines = extracted.lines()
    read_by: str | None = None
    if detected == Format.PDF and ocr_engine is not None and needs_ocr(extracted, config.ocr):
        read = _read_by_ocr(data, extracted, ocr_engine, config)
        if read is not extracted:
            lines = lines + read.lines()
            extracted, read_by = read, ocr_engine.name
    if not extracted.has_text:
        if detected != Format.PDF:
            hint = "OCR reads scanned pages from PDF files only."
        elif ocr_engine is None:
            hint = "Scanned pages need OCR, which is switched off."
        else:
            hint = "OCR read none from its pages either."
        raise IngestError(422, "no_text", f"The file holds no extractable text. {hint}")
    times["extracted"] = _now()

    marking = classified.find_marking(lines)
    if marking:
        raise IngestError(
            422,
            "classified_material_rejected",
            "The document carries a state-secret marking. State secrets never enter the platform.",
        )

    rendered = None
    units = extracted.units
    page_count = extracted.page_count
    if config.render is not None:
        try:
            rendered = render(detected, data, config.render)
            units, page_count = _place_on_pages(detected, units, extracted.page_count, rendered)
        except RenderError as exc:
            if rendered is not None:
                rendered.close()
            raise IngestError(exc.status, exc.code, exc.message) from exc
        except BaseException:
            if rendered is not None:
                rendered.close()
            raise
        times["rendered"] = _now()

    chunks = chunk(sanitize_units(units))
    if not chunks:
        if rendered is not None:
            rendered.close()
        raise IngestError(422, "no_text", "The file holds headings but no body text.")
    times["in_review"] = _now()

    return Ingested(
        format=detected,
        filename=filename,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        language=language or detect_language(extracted.full_text()),
        page_count=page_count,
        chunks=chunks,
        scan=scan,
        stage_times=times,
        rendered=rendered,
        text_source="ocr" if read_by else "file",
        ocr_engine=read_by,
    )
