"""Give each unit of a DOCX, TXT, or HTML document the page it lands on in the rendered PDF.

Those formats have no pages of their own: the page breaks exist only after LibreOffice lays the
document out. The extractor keeps the document's structure (headings, paragraphs); the rendered
PDF supplies the page of each unit. A unit's text is searched in the PDF's page text, moving
forward only, so the page numbers never decrease and a repeated phrase cannot pull a unit back.
A unit the search cannot place (a table cell, a text box the PDF orders differently) takes the
page of the unit before it.
"""

import unicodedata
from dataclasses import replace

from app.ingestion.extractors import Unit

KEY_CHARS = 40  # leading characters of a unit searched in the page text
LOOKAHEAD_PAGES = 3  # a match further ahead than this is more likely chance than layout


def _fold(text: str) -> str:
    """Letters and digits only, lower case, accents removed: the PDF and the extractor spell
    punctuation, spacing, and ligatures differently."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c.casefold() for c in decomposed if c.isalnum() and not unicodedata.combining(c))


def assign_pages(units: list[Unit], page_texts: dict[int, str]) -> list[Unit]:
    """`units` with `page` set. `page_texts` maps page number (from 1) to that page's text."""
    if not page_texts:
        return units
    numbers = sorted(page_texts)
    haystack = ""
    starts: list[tuple[int, int]] = []  # (offset of the page in `haystack`, page number)
    for number in numbers:
        starts.append((len(haystack), number))
        haystack += _fold(page_texts[number])

    def page_at(offset: int) -> int:
        page = numbers[0]
        for start, number in starts:
            if start > offset:
                break
            page = number
        return page

    def horizon(page: int) -> int:
        """The offset where the lookahead window after `page` ends."""
        later = [start for start, number in starts if number > page + LOOKAHEAD_PAGES]
        return later[0] if later else len(haystack)

    out: list[Unit] = []
    cursor = 0
    current = numbers[0]
    for unit in units:
        key = _fold(unit.text)[:KEY_CHARS]
        if key:
            found = haystack.find(key, cursor, horizon(current))
            if found >= 0:
                cursor = found
                current = page_at(found)
        out.append(replace(unit, page=current))
    return out
