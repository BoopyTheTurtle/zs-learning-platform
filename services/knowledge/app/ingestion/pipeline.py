"""The ingestion pipeline: bytes in, chunks out. It touches no database and no disk.

Stages, in order: size and type checks, archive guards, malware scan, extraction, state-secret
check, render (PDF and page images), page assignment, chunking. The converter runs only after the
scan, so it never sees an unscanned file. The first failure stops the run with an `IngestError`;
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
from app.ingestion.chunker import ChunkDraft, chunk_units, non_space
from app.ingestion.extractors import ExtractionError, ExtractLimits, Unit
from app.ingestion.filetype import EXTENSIONS, OFFICE_FORMATS, Format, detect_format
from app.ingestion.isolated import ExtractionTimeout, extract_isolated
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


# A shortfall of more than this share of the extracted characters raises the warning.
SHORTFALL_LIMIT = 0.01


@dataclass(frozen=True)
class Coverage:
    """What went in and what the index holds (DOC-10): the uploader sees the numbers, and a
    shortfall or a page without text raises a warning. Characters are those other than
    whitespace, so joining and splitting lines does not count as a loss."""

    pages: int | None
    sections: int
    chars_extracted: int
    chars_indexed: int
    empty_pages: tuple[int, ...] = ()

    @property
    def shortfall(self) -> int:
        return max(0, self.chars_extracted - self.chars_indexed)

    @property
    def warnings(self) -> list[str]:
        out = []
        if self.shortfall > SHORTFALL_LIMIT * max(1, self.chars_extracted):
            out.append("shortfall")
        if self.empty_pages:
            out.append("empty_pages")
        return out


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
    coverage: Coverage | None = None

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
    rendered_pages: int,
    page_texts: list[str],
) -> tuple[list[Unit], int]:
    """The units with the rendered PDF's page numbers, and the page count.

    PDF and PPTX numbered their units already (a PPTX unit's page is its slide). The rendered
    pages must match that count, or a citation would show the wrong page. DOCX, TXT, and HTML
    have no pages of their own, so the rendered PDF's text says where each unit lands."""
    if fmt in (Format.PDF, Format.PPTX):
        if native_pages != rendered_pages:
            what = "slides" if fmt == Format.PPTX else "pages"
            raise RenderError(
                "render_page_mismatch",
                f"The file has {native_pages} {what}, but {rendered_pages} were drawn. "
                "Upload it as a PDF.",
            )
        return units, rendered_pages
    return assign_pages(units, dict(enumerate(page_texts, start=1))), rendered_pages


def _empty_pages(
    fmt: Format, units: list[Unit], page_count: int | None, page_texts: list[str] | None
) -> tuple[int, ...]:
    """The pages with no text. The drawn PDF knows each page's text; without it only a PDF or
    a PPTX numbers its units, and a page none of them sits on is empty."""
    if page_texts is not None:
        return tuple(n for n, text in enumerate(page_texts, start=1) if not text.strip())
    if fmt in (Format.PDF, Format.PPTX) and page_count:
        used = {unit.page for unit in units if unit.text.strip()}
        return tuple(n for n in range(1, page_count + 1) if n not in used)
    return ()


def _chunk_with_coverage(
    fmt: Format, units: list[Unit], page_count: int | None, page_texts: list[str] | None
) -> tuple[list[ChunkDraft], Coverage]:
    """Chunk the units and count what went in and what the index holds."""
    units = sanitize_units(units)
    chunked = chunk_units(units)
    coverage = Coverage(
        pages=page_count,
        sections=chunked.units,
        chars_extracted=sum(non_space(unit.text) for unit in units),
        chars_indexed=sum(c.core_chars for c in chunked.chunks) + chunked.heading_chars,
        empty_pages=_empty_pages(fmt, units, page_count, page_texts),
    )
    return chunked.chunks, coverage


@dataclass(frozen=True)
class Rechunked:
    chunks: list[ChunkDraft]
    coverage: Coverage


def rechunk(
    fmt: Format,
    data: bytes,
    *,
    config: IngestConfig = DEFAULT_CONFIG,
    page_texts: list[str] | None = None,
) -> Rechunked:
    """Chunk a stored, already scanned original again with the current chunker (#312).

    The scan, the archive guards, and the state-secret check ran when the file was uploaded;
    the extractor still runs in its isolated child. `page_texts` is the text of each page of the
    stored PDF, in order; with it the units get the rendered pages as they did at upload."""
    try:
        extracted = extract_isolated(
            fmt,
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
        raise IngestError(422, "no_text", "The file holds no extractable text.")
    units, page_count = extracted.units, extracted.page_count
    if page_texts is not None:
        try:
            units, page_count = _place_on_pages(fmt, units, page_count, len(page_texts), page_texts)
        except RenderError as exc:
            raise IngestError(exc.status, exc.code, exc.message) from exc
    chunks, coverage = _chunk_with_coverage(fmt, units, page_count, page_texts)
    if not chunks:
        raise IngestError(422, "no_text", "The file holds headings but no body text.")
    return Rechunked(chunks, coverage)


def check_upload(data: bytes, filename: str, config: IngestConfig) -> tuple[str, Format]:
    """The cheap checks that need no scan: a file that is not empty, within the size limits, of a
    supported type whose name and content agree. Returns the safe file name and the format."""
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
    return filename, detected


def check_archives(fmt: Format, data: bytes, config: IngestConfig) -> None:
    """Judge an Office container from its headers before anything inflates a member, the scanner
    included."""
    if fmt in OFFICE_FORMATS:
        try:
            check_archive(data, config.zip_budget)
        except ArchiveRejected as exc:
            raise IngestError(422, "archive_rejected", str(exc)) from exc
    if fmt == Format.PPTX:
        try:
            check_package(data, config.zip_budget)
        except ArchiveRejected as exc:
            raise IngestError(422, "active_content_rejected", str(exc)) from exc


def scan_file(data: bytes, filename: str, scanner: Scanner) -> ScanResult:
    """The malware scan. A flagged file or an unavailable scanner raises."""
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
    return scan


def extract_checked(fmt: Format, data: bytes, config: IngestConfig):
    """Extract the text in the isolated child; refuse a file with no text or a state-secret
    marking."""
    try:
        extracted = extract_isolated(
            fmt,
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
    marking = classified.find_marking(extracted.lines())
    if marking:
        raise IngestError(
            422,
            "classified_material_rejected",
            "The document carries a state-secret marking. State secrets never enter the platform.",
        )
    return extracted


def render_pages(
    fmt: Format, data: bytes, extracted, config: IngestConfig
) -> tuple[Rendered | None, list[Unit], int | None]:
    """Draw the PDF and page images and give the units their pages. Without a render
    configuration it draws nothing and the units keep the extractor's pages. The caller closes
    the returned `Rendered`."""
    units, page_count = extracted.units, extracted.page_count
    if config.render is None:
        return None, units, page_count
    rendered = None
    try:
        rendered = render(fmt, data, config.render)
        units, page_count = _place_on_pages(
            fmt, units, extracted.page_count, rendered.page_count, rendered.page_texts
        )
    except RenderError as exc:
        if rendered is not None:
            rendered.close()
        raise IngestError(exc.status, exc.code, exc.message) from exc
    except BaseException:
        if rendered is not None:
            rendered.close()
        raise
    return rendered, units, page_count


def place_units(
    fmt: Format, extracted, page_texts: list[str] | None
) -> tuple[list[Unit], int | None]:
    """The units with the pages of a rendering drawn earlier (`page_texts`, in page order), for a
    stage that resumes after the render stage. Without page texts the units keep the extractor's
    pages."""
    if page_texts is None:
        return extracted.units, extracted.page_count
    try:
        return _place_on_pages(
            fmt, extracted.units, extracted.page_count, len(page_texts), page_texts
        )
    except RenderError as exc:
        raise IngestError(exc.status, exc.code, exc.message) from exc


def chunk_pages(
    fmt: Format, units: list[Unit], page_count: int | None, page_texts: list[str] | None
) -> tuple[list[ChunkDraft], Coverage]:
    """Chunk the placed units; a file with headings and no body text is refused."""
    chunks, coverage = _chunk_with_coverage(fmt, units, page_count, page_texts)
    if not chunks:
        raise IngestError(422, "no_text", "The file holds headings but no body text.")
    return chunks, coverage


def ingest(
    data: bytes,
    filename: str,
    *,
    scanner: Scanner,
    config: IngestConfig = DEFAULT_CONFIG,
    language: str | None = None,
) -> Ingested:
    """Every stage in one call, as before background ingestion (#254): the service runs the
    stages one by one (`app/ingest_jobs.py`); this call serves the tests of the pipeline."""
    filename, detected = check_upload(data, filename, config)
    check_archives(detected, data, config)

    times = {"uploaded": _now()}
    scan = scan_file(data, filename, scanner)
    times["scanned"] = _now()

    extracted = extract_checked(detected, data, config)
    times["extracted"] = _now()

    rendered, units, page_count = render_pages(detected, data, extracted, config)
    if rendered is not None:
        times["rendered"] = _now()

    try:
        chunks, coverage = chunk_pages(
            detected, units, page_count, rendered.page_texts if rendered is not None else None
        )
    except BaseException:
        if rendered is not None:
            rendered.close()
        raise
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
        coverage=coverage,
    )
