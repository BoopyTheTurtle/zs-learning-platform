"""Text extraction per format behind an interface (DOC-01).

The contract: `Extractor.extract(data: bytes) -> ExtractedDoc`. An extractor takes the original
bytes and returns an ordered list of `Unit`s. A unit is a heading or a paragraph with its text, its
page (or slide) number when the format has one, and its heading path, the titles of the headings
above it. Raise `ExtractionError` with a message fit for the uploader when the file is damaged.
Extractors set `kind`, `level`, `page`, and `text`; `ExtractedDoc` fills `heading_path`.

The chunker reads units and never touches a format. To add a format or swap an engine, write a
class with the same `extract` method and register it in `EXTRACTORS` (and in `filetype.py` for
type detection); nothing else changes.
"""

import io
import zipfile
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from typing import Literal, Protocol

from app.ingestion import text as T
from app.ingestion.filetype import Format, decode_text

MAX_PDF_PAGES = 2000
MAX_UNPACKED_BYTES = 200 * 1024 * 1024  # guards against zip bombs in DOCX


class ExtractionError(Exception):
    """The file is damaged or unreadable. The message is safe to show to the uploader."""


@dataclass(frozen=True)
class Unit:
    kind: Literal["heading", "paragraph"]
    text: str
    level: int = 0  # heading depth, 1 is the top
    page: int | None = None  # page or slide number, from 1; None when the format has none
    heading_path: tuple[str, ...] = ()  # for a heading: the path including itself


@dataclass
class ExtractedDoc:
    units: list[Unit] = field(default_factory=list)
    page_count: int | None = None
    # The source's own lines, before paragraphs are joined. Set where joining would hide a
    # banner line (PDF, TXT); other formats fall back to the units.
    raw_lines: list[str] | None = None

    def __post_init__(self) -> None:
        path: list[tuple[int, str]] = []
        resolved = []
        for unit in self.units:
            if unit.kind == "heading":
                while path and path[-1][0] >= unit.level:
                    path.pop()
                path.append((unit.level, unit.text))
            resolved.append(replace(unit, heading_path=tuple(title for _, title in path)))
        self.units = resolved

    @property
    def has_text(self) -> bool:
        return any(unit.text for unit in self.units)

    def full_text(self) -> str:
        return "\n\n".join(unit.text for unit in self.units)

    def lines(self) -> list[str]:
        if self.raw_lines is not None:
            return self.raw_lines
        return [line for unit in self.units for line in unit.text.split("\n")]


class Extractor(Protocol):
    def extract(self, data: bytes) -> ExtractedDoc: ...


def _units_from_paragraphs(paragraphs: list[str], page: int | None) -> list[Unit]:
    units = []
    for paragraph in paragraphs:
        level = T.heading_level(paragraph) if "\n" not in paragraph else None
        if level:
            units.append(Unit("heading", paragraph, level, page))
        else:
            units.append(Unit("paragraph", paragraph, page=page))
    return units


def _isolate_headings(text: str) -> str:
    """PDF text arrives line by line with few blank lines. Put a blank line around each line
    that looks like a heading and follows a sentence end, so it becomes its own paragraph."""
    lines = T.normalize(text).split("\n")
    out: list[str] = []
    for line in lines:
        after_sentence = not out or not out[-1] or out[-1][-1] in ".!?:"
        if line and T.heading_level(line) and after_sentence:
            out += ["", line, ""]
        else:
            out.append(line)
    return "\n".join(out)


class TextExtractor:
    def extract(self, data: bytes) -> ExtractedDoc:
        text = decode_text(data)
        if text is None:
            raise ExtractionError("The text file uses an encoding the service cannot read.")
        return ExtractedDoc(
            _units_from_paragraphs(T.paragraphs(text), None),
            raw_lines=T.normalize(text).split("\n"),
        )


class PdfExtractor:
    def extract(self, data: bytes) -> ExtractedDoc:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ExtractionError("The PDF is encrypted. Upload an unprotected copy.")
            pages = reader.pages
            if len(pages) > MAX_PDF_PAGES:
                raise ExtractionError(f"The PDF has more than {MAX_PDF_PAGES} pages.")
            units: list[Unit] = []
            raw_lines: list[str] = []
            for number, page in enumerate(pages, start=1):
                text = page.extract_text() or ""
                units += _units_from_paragraphs(T.paragraphs(_isolate_headings(text)), number)
                raw_lines += T.normalize(text).split("\n")
            return ExtractedDoc(units, page_count=len(pages), raw_lines=raw_lines)
        except ExtractionError:
            raise
        except (PyPdfError, ValueError, KeyError, TypeError, RecursionError, OSError) as exc:
            raise ExtractionError("The PDF is damaged or cannot be read.") from exc


class DocxExtractor:
    def extract(self, data: bytes) -> ExtractedDoc:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED_BYTES:
                    raise ExtractionError("The DOCX file is too large once unpacked.")
            document = docx.Document(io.BytesIO(data))
            units: list[Unit] = []
            for element in document.element.body.iterchildren():
                tag = element.tag.rsplit("}", 1)[-1]
                if tag == "p":
                    paragraph = Paragraph(element, document)
                    text = T.inline(paragraph.text)
                    if text:
                        units.append(
                            _docx_unit(paragraph.style.name if paragraph.style else "", text)
                        )
                elif tag == "tbl":
                    for row in Table(element, document).rows:
                        cells = [T.inline(cell.text) for cell in row.cells]
                        line = " | ".join(
                            dict.fromkeys(c for c in cells if c)
                        )  # merged cells repeat
                        if line:
                            units.append(Unit("paragraph", line))
            return ExtractedDoc(units)
        except ExtractionError:
            raise
        except Exception as exc:  # python-docx and lxml raise many types for damaged files
            raise ExtractionError("The DOCX file is damaged or cannot be read.") from exc


def _docx_unit(style: str, text: str) -> Unit:
    name = style.lower()
    if name == "title":
        return Unit("heading", text, 1)
    if name.startswith("heading ") and name[8:].isdigit():
        return Unit("heading", text, max(1, int(name[8:])))
    return Unit("paragraph", text)


_SKIPPED = {"script", "style", "noscript", "template", "svg", "head"}
_BREAKING = {
    "p", "div", "li", "ul", "ol", "table", "tr", "section", "article", "blockquote", "pre",
    "br", "hr", "header", "footer", "main", "aside", "nav", "figure", "figcaption", "dl",
    "dt", "dd", "form", "fieldset", "body", "html",
}  # fmt: skip
_HEADINGS = {f"h{n}": n for n in range(1, 7)}


class _HtmlBlocks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.units: list[Unit] = []
        self._buffer: list[str] = []
        self._skip = 0
        self._heading: int | None = None

    def _flush(self) -> None:
        text = T.inline("".join(self._buffer))
        self._buffer = []
        if text:
            if self._heading:
                self.units.append(Unit("heading", text, self._heading))
            else:
                self.units.append(Unit("paragraph", text))

    def handle_starttag(self, tag, attrs):
        if tag in _SKIPPED:
            self._skip += 1
        elif self._skip:
            return
        elif tag in _HEADINGS:
            self._flush()
            self._heading = _HEADINGS[tag]
        elif tag in _BREAKING:
            self._flush()
        elif tag in ("td", "th") and self._buffer:
            self._buffer.append(" | ")

    def handle_startendtag(self, tag, attrs):
        if tag == "br" and not self._skip:
            self._flush()

    def handle_endtag(self, tag):
        if tag in _SKIPPED:
            self._skip = max(0, self._skip - 1)
        elif self._skip:
            return
        elif tag in _HEADINGS:
            self._flush()
            self._heading = None
        elif tag in _BREAKING:
            self._flush()

    def handle_data(self, data):
        if not self._skip:
            self._buffer.append(data)

    def close(self):
        super().close()
        self._flush()


class HtmlExtractor:
    def extract(self, data: bytes) -> ExtractedDoc:
        text = decode_text(data)
        if text is None:
            raise ExtractionError("The HTML file uses an encoding the service cannot read.")
        parser = _HtmlBlocks()
        try:
            parser.feed(text)
            parser.close()
        except Exception as exc:  # the stdlib parser is lenient; this is a last resort
            raise ExtractionError("The HTML file cannot be read.") from exc
        return ExtractedDoc(parser.units)


EXTRACTORS: dict[Format, Extractor] = {
    Format.PDF: PdfExtractor(),
    Format.DOCX: DocxExtractor(),
    Format.HTML: HtmlExtractor(),
    Format.TXT: TextExtractor(),
}
