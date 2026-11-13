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
import math
import posixpath
import re
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from typing import Literal, Protocol

from lxml import etree

from app.ingestion import text as T
from app.ingestion.filetype import Format, decode_text
from app.ingestion.htmlvisible import split_hidden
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
    # Control codes the source's text held before `normalize` dropped them (PDF only). Many of
    # them mean the text layer is damaged; `ocr.needs_ocr` reads the count.
    control_chars: int = 0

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


def page_units(text: str, page: int) -> list[Unit]:
    """The units of one PDF page's text. The OCR path builds its units here too, so a scanned
    page chunks like a typed one."""
    return _units_from_paragraphs(T.paragraphs(_isolate_headings(text)), page)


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
            controls = 0
            for number, page in enumerate(pages, start=1):
                text = page.extract_text() or ""
                units += page_units(text, number)
                raw_lines += T.normalize(text).split("\n")
                controls += T.count_controls(text)
            return ExtractedDoc(
                units, page_count=len(pages), raw_lines=raw_lines, control_chars=controls
            )
        except ExtractionError:
            raise
        except (PyPdfError, ValueError, KeyError, TypeError, RecursionError, OSError) as exc:
            raise ExtractionError("The PDF is damaged or cannot be read.") from exc


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
# Parts whose text counts for the state-secret check. The body is read separately.
_EXTRA_TEXT_PARTS = re.compile(r"^word/(header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")
_XML = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)


def _xml(raw: bytes, kind: str = "DOCX"):
    try:
        return etree.fromstring(raw, _XML)
    except etree.XMLSyntaxError as exc:
        raise ExtractionError(f"The {kind} file is damaged or cannot be read.") from exc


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


_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
# Placeholders that repeat on every slide by design: footer, slide number, date, header.
_CHROME = frozenset({"ftr", "sldNum", "dt", "hdr"})
_TITLES = frozenset({"title", "ctrTitle"})
# A line counts as deck boilerplate when it sits in a shape in the footer band at the bottom of
# the slide, on at least this many slides and on at least this share of them. Shorter decks have
# no boilerplate by this rule, because a line that repeats on three of four slides may be content.
# A running header at the top is kept: it names the topic, which a short chunk would lack.
_FOOTER_BAND = 0.88  # a shape starting below this share of the slide height is in the band
_BOILERPLATE_MIN_SLIDES = 3
_BOILERPLATE_MIN_SHARE = 0.5
_BOILERPLATE_MAX_CHARS = 120
_TITLE_MAX_CHARS = 120
# A slide without a title placeholder takes as its title the one-line shape with the largest type,
# the topmost on a tie, if that type is at least this big (hundredths of a point) or the shape
# starts in the top share of the slide.
_TITLE_MIN_SIZE = 2400
_TITLE_ZONE = 0.2
_THIN_CHARS = 60
_LAYOUT_PARTS = re.compile(
    r"^ppt/(slideLayouts|slideMasters|notesMasters|handoutMasters)/[^/]+\.xml$|"
    r"^ppt/comments/[^/]+\.xml$"
)


@dataclass
class PptxReport:
    """What the extractor saw in one deck, for the person who reviews it."""

    slides: int = 0
    text_slides: int = 0
    image_only: list[int] = field(default_factory=list)  # pictures or media, no text
    thin: list[int] = field(default_factory=list)  # pictures and under 60 characters of body text
    empty: list[int] = field(default_factory=list)  # nothing the extractor can read
    hidden: list[int] = field(default_factory=list)
    notes: list[int] = field(default_factory=list)  # slides that carry speaker notes
    tables: int = 0
    smartart: int = 0
    stripped: dict[str, int] = field(default_factory=dict)  # boilerplate line -> slides


def _target(base: str, target: str) -> str:
    """The part a relationship points at, as a package path, from the part that holds it."""
    if target.startswith("/"):
        return posixpath.normpath(target[1:])
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), target))


def _relationships(reader: BudgetedReader, members: dict, part: str) -> dict[str, tuple[str, str]]:
    """Relationship id to (type, package path) for `part`. A part without relationships has none."""
    folder, name = posixpath.split(part)
    info = members.get(posixpath.join(folder, "_rels", name + ".rels"))
    if info is None:
        return {}
    out = {}
    for rel in _xml(reader.read(info), "PPTX").iter(_PKG_REL + "Relationship"):
        if rel.get("TargetMode") != "External" and rel.get("Id") and rel.get("Target"):
            out[rel.get("Id")] = (rel.get("Type") or "", _target(part, rel.get("Target")))
    return out


def _paragraph_text(p) -> str:
    """One DrawingML paragraph as a line. Slide-number and date fields are left out; a line break
    inside a paragraph becomes a space."""
    parts: list[str] = []
    for el in p:
        if el.tag == _A + "r":
            parts.append("".join(t.text or "" for t in el.findall(_A + "t")))
        elif el.tag == _A + "br":
            parts.append(" ")
        elif el.tag == _A + "fld":
            kind = (el.get("type") or "").lower()
            if not kind.startswith(("slidenum", "datetime")):
                parts.append("".join(t.text or "" for t in el.findall(_A + "t")))
    return T.inline("".join(parts))


def _bulleted(p) -> bool:
    props = p.find(_A + "pPr")
    if props is None:
        return False
    if props.find(_A + "buNone") is not None:
        return False
    if props.find(_A + "buChar") is not None or props.find(_A + "buAutoNum") is not None:
        return True
    level = props.get("lvl", "")
    return level.isdigit() and int(level) >= 1


def _lines(body) -> list[str]:
    """The lines of a text body, list items marked with a dash."""
    lines = []
    for p in body.findall(_A + "p"):
        text = _paragraph_text(p)
        if text:
            lines.append(f"- {text}" if _bulleted(p) else text)
    return lines


def _all_lines(root) -> list[str]:
    """Every paragraph's text in a part, nothing left out (the state-secret check reads these)."""
    out = []
    for p in root.iter(_A + "p"):
        text = T.inline("".join(t.text or "" for t in p.iter(_A + "t")))
        if text:
            out.append(text)
    return out


def _placeholder(shape) -> str | None:
    el = shape.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
    return None if el is None else (el.get("type") or "body")


class _Slide:
    """What one slide yields: its title, its text blocks in reading order, and the counts the
    report needs."""

    def __init__(self) -> None:
        self.title = ""
        self.blocks: list[str] = []  # one per shape, table, or SmartArt, lines joined by "\n"
        self.tops: list[int | None] = []  # each block's top edge; None for a group member or frame
        self.raw: list[str] = []
        self.pictures = 0
        self.tables = 0
        self.smartart = 0
        # (-type size, y, x, block index) of the one-line shapes
        self.candidates: list[tuple[int, int, int, int]] = []


def _walk(shapes, slide: _Slide, diagrams: dict[str, list[str]], top: bool = True) -> None:
    for el in shapes:
        tag = el.tag
        if tag == _MC + "AlternateContent":
            choice = el.find(_MC + "Choice")
            _walk(
                choice if choice is not None else el.findall(_MC + "Fallback"), slide, diagrams, top
            )
        elif tag == _P + "grpSp":
            _walk(el, slide, diagrams, top=False)
        elif tag == _P + "sp":
            _shape(el, slide, top)
        elif tag == _P + "graphicFrame":
            _frame(el, slide, diagrams)
        elif tag == _P + "pic":
            slide.pictures += 1


def _shape(sp, slide: _Slide, top: bool) -> None:
    body = sp.find(_P + "txBody")
    if body is None:
        return
    slide.raw += _all_lines(body)
    kind = _placeholder(sp)
    if kind in _CHROME:
        return
    lines = _lines(body)
    if not lines:
        return
    if kind in _TITLES and not slide.title:
        slide.title = " ".join(line.removeprefix("- ") for line in lines)
        return
    off = sp.find(f"{_P}spPr/{_A}xfrm/{_A}off") if top else None
    placed = off is not None and (off.get("y") or "").lstrip("-").isdigit()
    slide.blocks.append("\n".join(lines))
    slide.tops.append(int(off.get("y")) if placed else None)
    if top and kind is None and len(lines) == 1 and len(lines[0]) <= _TITLE_MAX_CHARS:
        if placed:
            x = off.get("x") or "0"
            size = max(
                (int(r.get("sz")) for r in body.iter(_A + "rPr") if (r.get("sz") or "").isdigit()),
                default=0,
            )
            slide.candidates.append(
                (
                    -size,
                    int(off.get("y")),
                    int(x) if x.lstrip("-").isdigit() else 0,
                    len(slide.blocks) - 1,
                )
            )


def _frame(frame, slide: _Slide, diagrams: dict[str, list[str]]) -> None:
    table = frame.find(f".//{_A}tbl")
    if table is not None:
        rows = []
        for tr in table.findall(_A + "tr"):
            cells = []
            for tc in tr.findall(_A + "tc"):
                if tc.get("hMerge") or tc.get("vMerge"):
                    continue
                body = tc.find(_A + "txBody")
                text = " ".join(_lines(body)) if body is not None else ""
                if text:
                    cells.append(text)
            if cells:
                rows.append(" | ".join(cells))
        slide.raw += _all_lines(table)
        if rows:
            slide.tables += 1
            slide.blocks.append("\n".join(rows))
            slide.tops.append(None)
        return
    ids = frame.find(f".//{_DGM}relIds")
    if ids is not None:
        lines = diagrams.get(ids.get(_R + "dm", ""), [])
        slide.raw += lines
        if lines:
            slide.smartart += 1
            slide.blocks.append("\n".join(lines))
            slide.tops.append(None)


def _diagram_lines(root) -> list[str]:
    """The text of a SmartArt data part: its node points, in document order. Presentation and
    transition points carry no text of their own."""
    out = []
    for pt in root.iter(_DGM + "pt"):
        if pt.get("type") not in (None, "node"):
            continue
        for body in pt.iterfind(_DGM + "t"):
            out += _lines(body)
    return out


def _notes_lines(root) -> tuple[list[str], list[str]]:
    """(notes text, every line) of a notes slide. The slide image and the page number carry none."""
    notes = []
    raw = []
    for sp in root.iter(_P + "sp"):
        body = sp.find(_P + "txBody")
        if body is None:
            continue
        raw += _all_lines(body)
        if _placeholder(sp) in _CHROME | {"sldImg"}:
            continue
        notes += _lines(body)
    return notes, raw


class PptxExtractor:
    """One page per slide, so a citation reads "slide 7". Each slide becomes a level-1 heading
    (its title, or "Slide N" when it has none) followed by its text: the title again as the first
    line, so the chunk text carries it; body shapes in the file's order; tables as rows of cells
    joined by " | "; SmartArt text; speaker notes under a "Notes:" label. Grouped shapes are read
    through. Footers, slide numbers, dates, and lines that repeat across most slides are dropped.
    Pictures are not read (no OCR); a slide with only pictures yields no text and is reported.

    Memory stays bounded by reading only XML parts, one at a time: the media that make a deck
    large are never inflated here."""

    def extract(self, data: bytes, limits: ExtractLimits = DEFAULT_LIMITS) -> ExtractedDoc:
        return self.extract_with_report(data, limits)[0]

    def extract_with_report(
        self, data: bytes, limits: ExtractLimits = DEFAULT_LIMITS
    ) -> tuple[ExtractedDoc, PptxReport]:
        try:
            with BudgetedReader(data, limits.zip_budget) as reader:
                return self._read(reader, limits)
        except ArchiveRejected as exc:
            raise ExtractionError(f"The PPTX file cannot be read: {exc}") from exc

    def _read(
        self, reader: BudgetedReader, limits: ExtractLimits
    ) -> tuple[ExtractedDoc, PptxReport]:
        members = {info.filename: info for info in reader.archive.infolist()}
        if "ppt/presentation.xml" not in members:
            raise ExtractionError("The PPTX file has no presentation.")
        presentation = _xml(reader.read(members["ppt/presentation.xml"]), "PPTX")
        rels = _relationships(reader, members, "ppt/presentation.xml")
        order = [
            rels[ref][1]
            for s in presentation.iter(_P + "sldId")
            if (ref := s.get(_R + "id")) in rels and rels[ref][1] in members
        ]
        size = presentation.find(_P + "sldSz")
        height = int(size.get("cy")) if size is not None and (size.get("cy") or "").isdigit() else 0

        report = PptxReport(slides=len(order))
        slides: list[_Slide] = []
        notes: dict[int, list[str]] = {}
        raw_lines: list[str] = []
        for number, part in enumerate(order, start=1):
            root = _xml(reader.read(members[part]), "PPTX")
            if root.get("show") == "0":
                report.hidden.append(number)
            slide_rels = _relationships(reader, members, part)
            diagrams = {
                rid: _diagram_lines(_xml(reader.read(members[path]), "PPTX"))
                for rid, (kind, path) in slide_rels.items()
                if kind.endswith("/diagramData") and path in members
            }
            tree = root.find(f"{_P}cSld/{_P}spTree")
            slide = _Slide()
            if tree is not None:
                _walk(tree, slide, diagrams)
            for kind, path in slide_rels.values():
                if kind.endswith("/notesSlide") and path in members:
                    text, raw = _notes_lines(_xml(reader.read(members[path]), "PPTX"))
                    raw_lines += raw
                    if text:
                        notes[number] = text
                        report.notes.append(number)
            if not slide.title and slide.candidates and height:
                size, y, _, index = min(slide.candidates)
                if -size >= _TITLE_MIN_SIZE or y <= height * _TITLE_ZONE:
                    slide.title = slide.blocks[index]
                    slide.blocks[index] = ""
            raw_lines += slide.raw
            report.tables += slide.tables
            report.smartart += slide.smartart
            slides.append(slide)

        for name, info in members.items():
            if _LAYOUT_PARTS.match(name):
                raw_lines += _all_lines(_xml(reader.read(info), "PPTX"))

        report.stripped = _strip_boilerplate(slides, height)
        units: list[Unit] = []

        def add(unit: Unit) -> None:
            units.append(unit)
            if len(units) > limits.max_units:
                raise _too_many(limits)

        for number, slide in enumerate(slides, start=1):
            blocks = [block for block in slide.blocks if block]
            slide_notes = notes.get(number)
            if not (slide.title or blocks or slide_notes):
                (report.image_only if slide.pictures else report.empty).append(number)
                continue
            report.text_slides += 1
            body = sum(len(block) for block in blocks) + sum(len(n) for n in slide_notes or [])
            if slide.pictures and body < _THIN_CHARS:
                report.thin.append(number)
            add(Unit("heading", slide.title or f"Slide {number}", 1, number))
            if slide.title:
                add(Unit("paragraph", slide.title, page=number))
            for block in blocks:
                add(Unit("paragraph", block, page=number))
            if slide_notes:
                add(Unit("paragraph", "Notes: " + "\n".join(slide_notes), page=number))
        return ExtractedDoc(units, page_count=report.slides, raw_lines=raw_lines), report


def _in_footer_band(slide: _Slide, index: int, height: int) -> bool:
    top = slide.tops[index]
    return top is not None and height > 0 and top >= height * _FOOTER_BAND


def _strip_boilerplate(slides: list[_Slide], height: int) -> dict[str, int]:
    """Remove from every slide the short lines that sit in shapes in the footer band on most
    slides: a footer or reference code typed into a text box. Returns each stripped line with
    the number of slides it appeared on. Titles, running headers, and body text are kept, and
    so are decks too short to judge."""
    count = len(slides)
    if count <= _BOILERPLATE_MIN_SLIDES:
        return {}
    seen: dict[str, set[int]] = {}
    for number, slide in enumerate(slides):
        for index, block in enumerate(slide.blocks):
            if not _in_footer_band(slide, index, height):
                continue
            for line in block.split("\n"):
                key = line.removeprefix("- ").casefold()
                if key and len(key) <= _BOILERPLATE_MAX_CHARS:
                    seen.setdefault(key, set()).add(number)
    threshold = max(_BOILERPLATE_MIN_SLIDES, math.ceil(count * _BOILERPLATE_MIN_SHARE))
    repeated = {key: len(where) for key, where in seen.items() if len(where) >= threshold}
    if not repeated:
        return {}
    shown: dict[str, str] = {}
    for slide in slides:
        kept = []
        for index, block in enumerate(slide.blocks):
            lines = []
            for line in block.split("\n"):
                key = line.removeprefix("- ").casefold()
                if key in repeated and _in_footer_band(slide, index, height):
                    shown.setdefault(key, line)
                else:
                    lines.append(line)
            kept.append("\n".join(lines))
        slide.blocks = kept
    return {shown[key]: repeated[key] for key in shown}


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
        text, hidden = split_hidden(text)
        parser = _HtmlBlocks(limits)
        # Hidden text is not content, but the SEC-01 check reads it, as it reads comments.
        for part in hidden:
            parser.extra_lines += [line for line in T.normalize(part).splitlines() if line]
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
    Format.PPTX: PptxExtractor(),
    Format.HTML: HtmlExtractor(),
    Format.TXT: TextExtractor(),
}
