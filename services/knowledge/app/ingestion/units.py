"""A document's own numbered units (#268, DOC-03, DOC-10).

A regulation is built of pants (article), punkts (point), and apakšpunkts (sub-point), then
pārejas noteikumi (transitional provisions) and pielikums (annex). A standard is built of decimal
sections (`14.3`) and annexes (`Annex A`). This module recognises the start of such a unit in a
line of extracted text and prepares the extracted units for the chunker:

- A numbered heading whose sentence continues in the next paragraph was a point of text, not a
  heading. A PDF puts a point's first line on a line of its own, and the line looks like a
  heading. The two parts join again.
- A paragraph that holds several points, one per line, splits at each point.

No text is added, dropped, or reordered: the characters stay the same, which the coverage count
relies on.
"""

import re
from dataclasses import dataclass, replace

from app.ingestion.extractors import Unit

# Ranks order the units of one document: a lower rank holds the higher ranks that follow it.
RANK_TOP = 1  # pants, annex, transitional provisions
RANK_POINT = 2  # a punkts, "12."
RANK_SUB = 99  # an apakšpunkts, "1)": a soft boundary inside its point

MAX_LABEL = 100

_NUM = r"(\d+(?:\^\d+)?)"
_PANTS = re.compile(rf"^{_NUM}\s*\.\s*pants\b\.?\s*(.*)$", re.I | re.S)
_TRANSITIONAL = re.compile(r"^(pārejas noteikumi|noslēguma jautājumi)\b", re.I)
_ANNEX = re.compile(
    r"^(?:(?P<n>\d+)\s*\.\s*pielikums\b|(?:pielikums|annex|appendix)\s+(?:nr\.?\s*)?"
    r"(?P<id>[A-Z]|\d+)\b)",
    re.I,
)
_DECIMAL = re.compile(r"^(\d+(?:\.\d+){1,4})\.?\s+(\S.*)$", re.S)
_POINT = re.compile(rf"^{_NUM}\s*\.\s+(\S.*)$", re.S)
_SUB = re.compile(r"^(?:\d+|[a-zā-ž])\)\s+\S")
_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+){0,3}[.)]?\s+\S")


@dataclass(frozen=True)
class UnitStart:
    rank: int
    id: str  # one part of a unit id, stable across versions
    label: str  # what the heading path shows: number and title
    kind: str  # pants, transitional, annex, punkts, decimal, sub


def _label(text: str) -> str:
    line = " ".join(text.split("\n")[0].split())
    return line if len(line) <= MAX_LABEL else line[: MAX_LABEL - 1].rstrip() + "…"


def unit_start(text: str, *, points: bool = True) -> UnitStart | None:
    """The unit that `text` opens, or None. `points` is false for a document where a numbered
    line is a list item rather than a point of a regulation."""
    first = text.lstrip()
    if (m := _PANTS.match(first)) is not None:
        return UnitStart(RANK_TOP, f"pants-{m.group(1)}", _label(first), "pants")
    if (m := _TRANSITIONAL.match(first)) is not None:
        return UnitStart(RANK_TOP, "transitional", _label(first), "transitional")
    if len(first.split("\n")[0]) <= MAX_LABEL and (m := _ANNEX.match(first)) is not None:
        ident = (m.group("n") or m.group("id")).upper()
        return UnitStart(RANK_TOP, f"annex-{ident}", _label(first), "annex")
    if (m := _DECIMAL.match(first)) is not None:
        number = m.group(1)
        return UnitStart(RANK_POINT + number.count("."), number, _label(first), "decimal")
    if points and (m := _POINT.match(first)) is not None:
        number = m.group(1)
        return UnitStart(RANK_POINT, number, f"{number}. punkts", "punkts")
    if points and _SUB.match(first):
        return UnitStart(RANK_SUB, "", "", "sub")
    return None


def heading_id(title: str) -> str:
    """The id part of a heading: its number when it has one, else its title as a slug."""
    start = unit_start(title, points=False)
    if start is not None and start.kind != "sub":
        return start.id
    number = re.match(r"^(\d+(?:\.\d+){0,3})[.)]?\s", title)
    if number:
        return number.group(1)
    slug = re.sub(r"[\W_]+", "-", title.lower()).strip("-")
    return slug[:40] or "section"


def _rejoin_split_points(units: list[Unit]) -> list[Unit]:
    """A numbered heading followed by a paragraph that starts in lower case is the first line of
    a point, cut off from its sentence. Join them into one paragraph."""
    out: list[Unit] = []
    for unit in units:
        if (
            out
            and unit.kind == "paragraph"
            and unit.text[:1].islower()
            and out[-1].kind == "heading"
            and _NUMBERED_HEADING.match(out[-1].text)
        ):
            head = out.pop()
            out.append(Unit("paragraph", f"{head.text} {unit.text}", page=head.page))
            continue
        out.append(unit)
    return out


def _split_points(units: list[Unit], points: bool) -> list[Unit]:
    """Cut a paragraph that holds several units, one per line, at each unit start."""
    out: list[Unit] = []
    for unit in units:
        if unit.kind != "paragraph" or "\n" not in unit.text:
            out.append(unit)
            continue
        parts: list[str] = []
        for line in unit.text.split("\n"):
            starts = unit_start(line, points=points) is not None
            if starts or not parts:
                parts.append(line)
            else:
                parts[-1] += "\n" + line
        out += [replace(unit, text=part) for part in parts]
    return out


def points_mode(units: list[Unit]) -> bool:
    """Whether a numbered line is a point of a regulation (a unit) and not a list item. Pants in
    the document say yes. Otherwise three numbered items of 100 characters or more say yes: a
    list of short steps stays one chunk."""
    long_items = 0
    for unit in units:
        if unit.kind != "paragraph":
            continue
        for line in unit.text.split("\n"):
            start = unit_start(line)
            if start is None:
                continue
            if start.kind == "pants":
                return True
            if start.kind == "punkts" and len(line) >= 100:
                long_items += 1
    return long_items >= 3


def prepare(units: list[Unit]) -> tuple[list[Unit], bool]:
    """The units ready for the chunker, and whether points open units."""
    joined = _rejoin_split_points(units)
    mode = points_mode(joined)
    return _split_points(joined, mode), mode
