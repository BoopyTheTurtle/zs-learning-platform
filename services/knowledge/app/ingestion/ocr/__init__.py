"""Optical character recognition behind an interface (DOC-01, DOC-03).

A scanned PDF holds pictures of pages. Its text layer is empty, or a scanner wrote one that lost
the Latvian letters. The pipeline then draws the pages and hands each image to an `OcrEngine`;
the text that comes back is chunked like any PDF page, with the page number it came from. The
version is marked `ocr`, so a person checks it against the page images.

The port: `OcrEngine.read_page(image, timeout_s=...) -> str`, one page image in, its text out.
An adapter in `engines/` implements it and registers under a name; `KNOWLEDGE_OCR_ENGINE`
selects it, and `off` selects none. The engine's name, command line, and quirks stay inside
its adapter (principle 1).

Contract every adapter must meet (the tests in `tests/test_ocr.py` name the cases):
- Local. No network call: closed mode gives the service no route out (principle 5). A hosted
  engine would be a separate adapter behind its own gate, for public content only (ADR-0014).
- Faithful. Return the text as the engine read it, and an empty string for a blank page.
  Never correct, complete, or translate it.
- Bounded. Stop within `timeout_s` and raise `OcrError("ocr_timeout", ...)`.
- Honest about failure. Raise `OcrError("ocr_unavailable", ..., status=503)` when the engine
  or its language data is missing, and `OcrError("ocr_failed", ...)` when a page cannot be
  read. Never return text after an error, and never fall back to another language silently.
- Registered. The engine and its weights have a row in `docs/models/register.md` (ADR-0013).

This module sits behind the malware scan in `pipeline.py`: the engine never sees an unscanned
file. It reads images the rasterizer drew, never the upload itself.
"""

import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from app.ingestion import text as T
from app.ingestion.extractors import ExtractedDoc, Unit, page_units
from app.ingestion.render import RenderConfig, rasterize


class OcrError(Exception):
    """OCR could not read the file. `code` is stable, `message` is safe to show."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class OcrEngine(Protocol):
    name: str  # stored with every version the engine read

    def read_page(self, image: Path, *, timeout_s: float) -> str: ...


@dataclass(frozen=True)
class OcrConfig:
    """When the pipeline turns to OCR, and every limit it enforces there."""

    # A PDF whose text averages fewer characters per page than this is a scan: page numbers
    # or a scanner's stamp, no body text.
    min_chars_per_page: int = 50
    # A text layer in which more than this share of the characters are control codes is
    # damaged. The typed PDFs measured so far hold none; a phone scan held 3%.
    max_control_share: float = 0.01
    max_pages: int = 150
    page_timeout_s: float = 60.0
    timeout_s: float = 480.0  # the whole document; an upload is one request
    # Pixels across. An A4 page comes out near 290 dots per inch, the resolution OCR engines
    # are built for; the 1600 pixels of the page images shown to readers lose small print.
    image_width: int = 2400

    @classmethod
    def from_settings(cls, settings) -> "OcrConfig":
        return cls(
            min_chars_per_page=settings.ocr_min_chars_per_page,
            max_control_share=settings.ocr_max_control_share,
            max_pages=settings.ocr_max_pages,
            page_timeout_s=settings.ocr_page_timeout_s,
            timeout_s=settings.ocr_timeout_s,
            image_width=settings.ocr_image_width,
        )


def needs_ocr(doc: ExtractedDoc, config: OcrConfig) -> bool:
    """Whether a PDF's own text is too thin or too damaged to use. Judged for the document as
    a whole: a typed PDF with a few picture pages keeps its text layer, as it always did."""
    chars = sum(len(unit.text) for unit in doc.units)
    if chars < config.min_chars_per_page * (doc.page_count or 1):
        return True
    return doc.control_chars > config.max_control_share * chars


def read_document(
    pdf: bytes, pages: int, engine: OcrEngine, config: OcrConfig, raster: RenderConfig
) -> ExtractedDoc:
    """Draw every page of a scanned, guarded PDF and read it with the engine. The result has
    the shape an extractor returns: units with their page numbers, and the raw lines the
    state-secret check reads (SEC-01)."""
    if pages > config.max_pages:
        raise OcrError(
            "ocr_page_limit",
            f"The scan has {pages} pages, and OCR reads at most {config.max_pages}. "
            "Split the file and upload the parts.",
        )
    units: list[Unit] = []
    raw_lines: list[str] = []
    with tempfile.TemporaryDirectory(prefix="ocr-") as work:
        limits = replace(raster, image_width=config.image_width, max_pages=config.max_pages)
        count = len(rasterize(pdf, Path(work), limits, grayscale=True))
        deadline = time.monotonic() + config.timeout_s  # drawing has its own limit
        for page in range(1, count + 1):
            left = deadline - time.monotonic()
            if left <= 0:
                raise OcrError(
                    "ocr_timeout",
                    f"Reading the scan took longer than {config.timeout_s:g} seconds, so it "
                    f"was stopped at page {page} of {count}. Split the file and upload the parts.",
                )
            try:
                text = engine.read_page(
                    Path(work) / f"{page}.png", timeout_s=min(config.page_timeout_s, left)
                )
            except OcrError as exc:
                if exc.status >= 500:
                    raise  # the engine is missing: no page would fare better
                raise OcrError(exc.code, f"Page {page}: {exc.message}", exc.status) from exc
            units += page_units(text, page)
            raw_lines += T.normalize(text).split("\n")
    return ExtractedDoc(units, page_count=count, raw_lines=raw_lines)
