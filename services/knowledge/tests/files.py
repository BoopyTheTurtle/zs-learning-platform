"""Synthetic test files, built in code. No real document is used or stored (ADR-0008).

The text is invented Latvian and English with diacritics. The EICAR string is assembled at run
time so no file in the repository holds it whole.
"""

import io

import docx

from app.ingestion.scanner import EICAR

EICAR_TEXT = EICAR.decode("ascii")

LV_TITLE = "Pirmās palīdzības pamati"
LV_HEADING_1 = "Asiņošanas apturēšana"
LV_HEADING_2 = "Žņaugs"
LV_PARAGRAPHS = [
    "Stipru asiņošanu aptur ar tiešu spiedienu uz brūci un spiedošo pārsēju. "
    "Kājas vai rokas brūcei, kas neapstājas, uzliek žņaugu.",
    "Apmācības piemērs ir izdomāts. Šī rindkopa ir paredzēta tikai pārbaudei, un tajā "
    "ir latviešu burti: ā, č, ē, ģ, ī, ķ, ļ, ņ, š, ū, ž.",
]
LV_PARAGRAPH_3 = "Žņaugu uzliek virs brūces un pievelk, līdz asiņošana apstājas."


def lv_document() -> list[tuple[str, str]]:
    """(kind, text) pairs: a small outline in Latvian."""
    return [
        ("h1", LV_TITLE),
        ("p", LV_PARAGRAPHS[0]),
        ("h2", LV_HEADING_1),
        ("p", LV_PARAGRAPHS[1]),
        ("h3", LV_HEADING_2),
        ("p", LV_PARAGRAPH_3),
    ]


def make_txt(items: list[tuple[str, str]] | None = None, encoding: str = "utf-8") -> bytes:
    """Headings as numbered or capitalised lines, paragraphs separated by blank lines."""
    out = []
    for kind, text in items or lv_document():
        out.append(text.upper() if kind == "h1" else f"1.{kind[1]} {text}" if kind != "p" else text)
    return "\n\n".join(out).encode(encoding)


def make_html(items: list[tuple[str, str]] | None = None, charset: str = "utf-8") -> bytes:
    body = []
    for kind, text in items or lv_document():
        tag = "p" if kind == "p" else kind
        body.append(f"<{tag}>{text}</{tag}>")
    page = (
        f'<!DOCTYPE html><html lang="lv"><head><meta charset="{charset}">'
        "<title>Izdomāts dokuments</title><style>p {color: red}</style>"
        "<script>var hidden = 'neredzams skripts';</script></head><body>"
        + "".join(body)
        + "</body></html>"
    )
    return page.encode(charset)


def make_docx(items: list[tuple[str, str]] | None = None, table: list[list[str]] | None = None):
    document = docx.Document()
    for kind, text in items or lv_document():
        if kind == "p":
            document.add_paragraph(text)
        else:
            document.add_heading(text, level=int(kind[1]))
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, cell in enumerate(row):
                grid.cell(r, c).text = cell
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_pdf(pages: list[list[str]]) -> bytes:
    """A minimal PDF whose text extracts with its diacritics. Each page is a list of lines; an
    empty string leaves a blank line. The font has no glyph data (a viewer would show boxes); a
    ToUnicode map gives extractors the text, which is all the tests need."""
    chars = sorted({c for page in pages for line in page for c in line})
    code = {c: i + 1 for i, c in enumerate(chars)}
    bfchar = "\n".join(f"<{code[c]:02X}> <{ord(c):04X}>" for c in chars)
    cmap = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
        "1 begincodespacerange <00> <FF> endcodespacerange\n"
        f"{len(chars)} beginbfchar\n{bfchar}\nendbfchar\n"
        "endcmap CMapName currentdict /CMap defineresource pop end end"
    ).encode("ascii")

    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    def stream(data: bytes) -> bytes:
        return b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"

    catalog = add(b"")  # 1, filled below
    pages_obj = add(b"")  # 2
    widths = " ".join("600" for _ in chars)
    tounicode = len(objects) + 2  # the stream added after the font
    font = add(
        f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FirstChar 1 /LastChar {len(chars)} "
        f"/Widths [{widths}] /ToUnicode {tounicode} 0 R >>".encode("ascii")
    )
    assert font == 3
    assert add(stream(cmap)) == tounicode

    page_ids = []
    for page in pages:
        ops = [b"BT /F1 12 Tf 72 720 Td 16 TL"]
        for line in page:
            hexed = "".join(f"{code[c]:02X}" for c in line)
            ops.append(f"<{hexed}> Tj T*".encode("ascii") if line else b"T*")
        ops.append(b"ET")
        content = add(stream(b"\n".join(ops)))
        page_ids.append(
            add(
                f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {content} 0 R >>".encode()
            )
        )
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode()
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objects[pages_obj - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        catalog,
        xref,
    )
    return bytes(out)
