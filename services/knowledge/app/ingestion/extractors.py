"""Text extraction per format behind an interface (DOC-01).

The contract: `Extractor.extract(data: bytes, limits: ExtractLimits) -> ExtractedDoc`. An
extractor takes the original bytes and returns an ordered list of `Unit`s. A unit is a heading or
a paragraph with its text, its page (or slide) number when the format has one, and its heading
path, the titles of the headings above it. Raise `ExtractionError` with a message fit for the
uploader when the file is damaged or breaks a limit. Extractors set `kind`, `level`, `page`, and
`text`; `ExtractedDoc` fills `heading_path`.

Every extractor also reports `raw_lines`: each line of text it can find, headers, footers,
footnotes, text boxes, and titles included, because the state-secret check (SEC-01) reads them.

The pipeline runs extractors in a child process under a wall-clock limit (`isolated.py`), so an
extractor may assume nothing about time, but it must still bound its own work: honour
`limits.max_units`, and read ZIP members only through `zipguard.BudgetedReader`.

The chunker reads units and never touches a format. To add a format or swap an engine, write a
class with the same `extract` method and register it in `EXTRACTORS` (and in `filetype.py` for
type detection); nothing else changes.
"""

import io
import re
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from typing import Literal, Protocol

from lxml import etree

from app.ingestion import text as T
from app.ingestion.filetype import Format, decode_text
from app.ingestion.zipguard import ArchiveRejected, BudgetedReader, ZipBudget


class ExtractionError(Exception):
    """The file is damaged, unreadable, or over a limit. The message is safe to show."""


@dataclass(frozen=True)
class ExtractLimits:
    max_units: int = 50_000  # headings and paragraphs per document
    max_pdf_pages: int = 2000
    zip_budget: ZipBudget = ZipBudget()


DEFAULT_LIMITS = ExtractLimits()


def _too_many(limits: ExtractLimits) -> ExtractionError:
    return ExtractionError(
        f"The document has more than {limits.max_units} paragraphs and headings."
    )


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
    def extract(self, data: bytes, limits: ExtractLimits) -> ExtractedDoc: ...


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
    def extract(self, data: bytes, limits: ExtractLimits = DEFAULT_LIMITS) -> ExtractedDoc:
        text = decode_text(data)
        if text is None:
            raise ExtractionError("The text file uses an encoding the service cannot read.")
        units = _units_from_paragraphs(T.paragraphs(text), None)
        if len(units) > limits.max_units:
            raise _too_many(limits)
        return ExtractedDoc(units, raw_lines=T.normalize(text).split("\n"))


class PdfExtractor:
    def extract(self, data: bytes, limits: ExtractLimits = DEFAULT_LIMITS) -> ExtractedDoc:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ExtractionError("The PDF is encrypted. Upload an unprotected copy.")
            pages = reader.pages
            if len(pages) > limits.max_pdf_pages:
                raise ExtractionError(f"The PDF has more than {limits.max_pdf_pages} pages.")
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


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
# Parts whose text counts for the state-secret check. The body is read separately.
_EXTRA_TEXT_PARTS = re.compile(r"^word/(header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")
_XML = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)


def _xml(raw: bytes):
    try:
        return etree.fromstring(raw, _XML)
    except etree.XMLSyntaxError as exc:
        raise ExtractionError("The DOCX file is damaged or cannot be read.") from exc


def _heading_levels(styles) -> dict[str, int]:
    """Style id to heading depth, built once from styles.xml. A style is a heading when its name
    is "Title" or "Heading N", or its paragraph properties carry an outline level; a style based
    on a heading inherits it."""
    own: dict[str, int | None] = {}
    parent: dict[str, str] = {}
    for style in styles.iter(_W + "style"):
        style_id = style.get(_W + "styleId")
        if not style_id:
            continue
        name_el = style.find(_W + "name")
        name = (name_el.get(_W + "val") if name_el is not None else "") or ""
        name = name.lower()
        level = None
        if name == "title":
            level = 1
        elif name.startswith("heading ") and name[8:].isdigit():
            level = max(1, int(name[8:]))
        else:
            outline = style.find(f"{_W}pPr/{_W}outlineLvl")
            level = _outline_level(outline)
        own[style_id] = level
        based = style.find(_W + "basedOn")
        if based is not None and based.get(_W + "val"):
            parent[style_id] = based.get(_W + "val")
    levels: dict[str, int] = {}
    for style_id in own:
        current, hops = style_id, 0
        while current is not None and hops < 8:
            if own.get(current):
                levels[style_id] = own[current]
                break
            current, hops = parent.get(current), hops + 1
    return levels


def _outline_level(outline) -> int | None:
    if outline is None:
        return None
    value = outline.get(_W + "val", "")
    return int(value) + 1 if value.isdigit() and int(value) < 9 else None


def _para_text(p, *, skip_boxes: bool = True) -> str:
    """The visible text of one paragraph. Text boxes and the duplicate fallback copy of a drawing
    are left out unless `skip_boxes` is false; text boxes come back as paragraphs of their own."""
    parts: list[str] = []
    skipping = 0
    for event, el in etree.iterwalk(p, events=("start", "end")):
        if skip_boxes and (el.tag == _W + "txbxContent" or el.tag == _MC_FALLBACK):
            skipping += 1 if event == "start" else -1
            continue
        if skipping or event == "end":
            continue
        if el.tag == _W + "t":
            parts.append(el.text or "")
        elif el.tag in (_W + "tab", _W + "br", _W + "cr"):
            parts.append(" ")
    return T.inline("".join(parts))


class DocxExtractor:
    def extract(self, data: bytes, limits: ExtractLimits = DEFAULT_LIMITS) -> ExtractedDoc:
        try:
            with BudgetedReader(data, limits.zip_budget) as reader:
                members = {info.filename: info for info in reader.archive.infolist()}
                if "word/document.xml" not in members:
                    raise ExtractionError("The DOCX file has no document body.")
                body = _xml(reader.read(members["word/document.xml"]))
                styles = (
                    _xml(reader.read(members["word/styles.xml"]))
                    if "word/styles.xml" in members
                    else None
                )
                extra = [
                    _xml(reader.read(info))
                    for name, info in members.items()
                    if _EXTRA_TEXT_PARTS.match(name)
                ]
        except ArchiveRejected as exc:
            raise ExtractionError(f"The DOCX file cannot be read: {exc}") from exc
        levels = _heading_levels(styles) if styles is not None else {}

        units: list[Unit] = []

        def add(unit: Unit) -> None:
            units.append(unit)
            if len(units) > limits.max_units:
                raise _too_many(limits)

        def paragraph_units(p) -> None:
            text = _para_text(p)
            if text:
                level = _outline_level(p.find(f"{_W}pPr/{_W}outlineLvl"))
                if level is None:
                    style = p.find(f"{_W}pPr/{_W}pStyle")
                    level = levels.get(style.get(_W + "val", "")) if style is not None else None
                add(Unit("heading", text, level) if level else Unit("paragraph", text))
            for box in p.iter(_W + "txbxContent"):
                if _inside_fallback(box):
                    continue
                for inner in box.iter(_W + "p"):
                    inner_text = _para_text(inner)
                    if inner_text:
                        add(Unit("paragraph", inner_text))

        content = body.find(_W + "body")
        if content is None:
            raise ExtractionError("The DOCX file has no document body.")
        for element in content:
            if element.tag == _W + "p":
                paragraph_units(element)
            elif element.tag == _W + "tbl":
                for row in element.findall(_W + "tr"):
                    cells = [
                        " ".join(filter(None, (_para_text(p) for p in cell.iter(_W + "p"))))
                        for cell in row.findall(_W + "tc")
                    ]
                    line = " | ".join(dict.fromkeys(c for c in cells if c))  # merged cells repeat
                    if line:
                        add(Unit("paragraph", line))

        lines: list[str] = []
        for root in [body, *extra]:
            for p in root.iter(_W + "p"):
                text = _para_text(p, skip_boxes=False)
                if text:
                    lines.append(text)
        return ExtractedDoc(units, raw_lines=lines)


def _inside_fallback(el) -> bool:
    node = el.getparent()
    while node is not None:
        if node.tag == _MC_FALLBACK:
            return True
        node = node.getparent()
    return False


_SKIPPED = {"script", "style", "noscript", "template", "svg", "head"}
_BREAKING = {
    "p", "div", "li", "ul", "ol", "table", "tr", "section", "article", "blockquote", "pre",
    "br", "hr", "header", "footer", "main", "aside", "nav", "figure", "figcaption", "dl",
    "dt", "dd", "form", "fieldset", "body", "html",
}  # fmt: skip
_HEADINGS = {f"h{n}": n for n in range(1, 7)}


class _HtmlBlocks(HTMLParser):
    def __init__(self, limits: ExtractLimits) -> None:
        super().__init__(convert_charrefs=True)
        self.units: list[Unit] = []
        self.extra_lines: list[
            str
        ] = []  # title and comments: not content, but the SEC-01 check reads them
        self._limits = limits
        self._buffer: list[str] = []
        self._skip = 0
        self._heading: int | None = None
        self._in_title = False
        self._title: list[str] = []

    def _flush(self) -> None:
        text = T.inline("".join(self._buffer))
        self._buffer = []
        if text:
            if self._heading:
                self.units.append(Unit("heading", text, self._heading))
            else:
                self.units.append(Unit("paragraph", text))
            if len(self.units) > self._limits.max_units:
                raise _too_many(self._limits)

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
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
        if tag == "title" and self._in_title:
            self._in_title = False
            self.extra_lines.append(T.inline("".join(self._title)))
            self._title = []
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
        if self._in_title:
            self._title.append(data)
        if not self._skip:
            self._buffer.append(data)

    def handle_comment(self, data):
        self.extra_lines += [line for line in T.normalize(data).split("\n") if line]

    def close(self):
        super().close()
        self._flush()


class HtmlExtractor:
    def extract(self, data: bytes, limits: ExtractLimits = DEFAULT_LIMITS) -> ExtractedDoc:
        text = decode_text(data)
        if text is None:
            raise ExtractionError("The HTML file uses an encoding the service cannot read.")
        parser = _HtmlBlocks(limits)
        try:
            parser.feed(text)
            parser.close()
        except ExtractionError:
            raise
        except Exception as exc:  # the stdlib parser is lenient; this is a last resort
            raise ExtractionError("The HTML file cannot be read.") from exc
        lines = [line for unit in parser.units for line in unit.text.split("\n")]
        return ExtractedDoc(parser.units, raw_lines=parser.extra_lines + lines)


EXTRACTORS: dict[Format, Extractor] = {
    Format.PDF: PdfExtractor(),
    Format.DOCX: DocxExtractor(),
    Format.HTML: HtmlExtractor(),
    Format.TXT: TextExtractor(),
}
