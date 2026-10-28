"""Synthetic PPTX files, built from raw XML. No real deck is used or stored (ADR-0008).

A deck here is a list of slides; a slide is a list of shape XML strings built with the helpers
below. `make_pptx` writes the package parts the extractor reads: the presentation, its slides in
the order the presentation names them, notes, SmartArt data, and one slide layout.
"""

from tests.files import zip_bytes

A_URI = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_URI = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_URI = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DGM_URI = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
REL_BASE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
P_NS = (
    f'xmlns:a="{A_URI}" xmlns:p="{P_URI}" xmlns:r="{R_URI}" xmlns:dgm="{DGM_URI}" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
)
SLIDE_HEIGHT = 6858000
EMPTY_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'
)


def a_para(text: str, *, bullet: bool = False, level: int = 0, size: int | None = None) -> str:
    props = f' lvl="{level}"' if level else ""
    mark = '<a:buChar char="•"/>' if bullet else ""
    run = f' sz="{size}"' if size else ""
    return (
        f'<a:p><a:pPr{props}>{mark}</a:pPr><a:r><a:rPr lang="lv-LV"{run}/>'
        f"<a:t>{text}</a:t></a:r></a:p>"
    )


def shape(*paragraphs: str, ph: str | None = None, y: int = 1000000, name: str = "S") -> str:
    """A text shape at height `y`. Each paragraph is `a_para(...)` XML or plain text."""
    marker = f'<p:ph type="{ph}"/>' if ph else ""
    body = "".join(p if p.startswith("<a:p>") else a_para(p) for p in paragraphs)
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="{name}"/><p:cNvSpPr/>'
        f"<p:nvPr>{marker}</p:nvPr></p:nvSpPr>"
        f'<p:spPr><a:xfrm><a:off x="0" y="{y}"/><a:ext cx="100" cy="100"/></a:xfrm></p:spPr>'
        f"<p:txBody><a:bodyPr/><a:lstStyle/>{body}</p:txBody></p:sp>"
    )


def title(text: str) -> str:
    return shape(text, ph="title", y=100000)


def picture() -> str:
    return (
        '<p:pic><p:nvPicPr><p:cNvPr id="9" name="Pic"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rIdImg"/></p:blipFill><p:spPr/></p:pic>'
    )


def group(*shapes: str) -> str:
    return (
        '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="20" name="G"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        f"<p:grpSpPr/>{''.join(shapes)}</p:grpSp>"
    )


def table(rows: list[list[str]]) -> str:
    trs = "".join(
        "<a:tr>"
        + "".join(
            f"<a:tc><a:txBody><a:bodyPr/><a:p><a:r><a:t>{cell}</a:t></a:r></a:p></a:txBody></a:tc>"
            for cell in row
        )
        + "</a:tr>"
        for row in rows
    )
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="30" name="T"/><p:cNvGraphicFramePr/>'
        "<p:nvPr/></p:nvGraphicFramePr><p:xfrm/><a:graphic>"
        f'<a:graphicData uri="{A_URI}/table"><a:tbl><a:tblGrid/>{trs}</a:tbl></a:graphicData>'
        "</a:graphic></p:graphicFrame>"
    )


def smartart(rid: str = "rIdDm") -> str:
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="31" name="D"/><p:cNvGraphicFramePr/>'
        "<p:nvPr/></p:nvGraphicFramePr><p:xfrm/><a:graphic>"
        f'<a:graphicData uri="{DGM_URI}"><dgm:relIds r:dm="{rid}" r:lo="x" r:qs="x" r:cs="x"/>'
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )


def diagram_data(*texts: str) -> bytes:
    points = "".join(
        f'<dgm:pt modelId="{i}"><dgm:t><a:bodyPr/><a:p><a:r><a:t>{t}</a:t></a:r></a:p></dgm:t>'
        "</dgm:pt>"
        for i, t in enumerate(texts)
    )
    points += (
        '<dgm:pt modelId="99" type="pres"><dgm:t><a:p><a:r><a:t>layout</a:t></a:r></a:p></dgm:t>'
        "</dgm:pt>"
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><dgm:dataModel {P_NS}>'
        f"<dgm:ptLst>{points}</dgm:ptLst></dgm:dataModel>"
    ).encode()


def alternate(choice: str, fallback: str) -> str:
    """The same content twice, the way PowerPoint writes a feature older readers lack."""
    return (
        f'<mc:AlternateContent><mc:Choice Requires="x">{choice}</mc:Choice>'
        f"<mc:Fallback>{fallback}</mc:Fallback></mc:AlternateContent>"
    )


def relationships(inner: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{inner}</Relationships>"
    ).encode()


def make_pptx(
    slides: list[list[str]],
    *,
    notes: dict[int, list[str]] | None = None,
    hidden: tuple[int, ...] = (),
    order: list[int] | None = None,
    diagrams: dict[int, bytes] | None = None,
    extra: list[tuple[str, bytes]] | None = None,
    layout_text: str = "Click to edit Master title style",
    content_types: str = EMPTY_TYPES,
    slide_rels: dict[int, str] | None = None,
) -> bytes:
    """A small hand-built PPTX. Slides are numbered from 1 by file name; `order` lists the file
    numbers in presentation order (default: file order). `notes` and `diagrams` are keyed by file
    number, `slide_rels` adds raw relationship XML to a slide, `extra` adds package members."""
    notes = notes or {}
    diagrams = diagrams or {}
    slide_rels = slide_rels or {}
    order = order or list(range(1, len(slides) + 1))
    members: list[tuple[str, bytes]] = [("[Content_Types].xml", content_types.encode())]
    ids = "".join(f'<p:sldId id="{255 + n}" r:id="rId{n}"/>' for n in order)
    members.append(
        (
            "ppt/presentation.xml",
            (
                f'<?xml version="1.0" encoding="UTF-8"?><p:presentation {P_NS}>'
                f'<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="12192000" cy="{SLIDE_HEIGHT}"/>'
                "</p:presentation>"
            ).encode(),
        )
    )
    deck_rels = "".join(
        f'<Relationship Id="rId{n}" Type="{REL_BASE}slide" Target="slides/slide{n}.xml"/>'
        for n in range(1, len(slides) + 1)
    )
    members.append(("ppt/_rels/presentation.xml.rels", relationships(deck_rels)))
    for n, shapes in enumerate(slides, start=1):
        show = ' show="0"' if n in hidden else ""
        members.append(
            (
                f"ppt/slides/slide{n}.xml",
                (
                    f'<?xml version="1.0" encoding="UTF-8"?><p:sld {P_NS}{show}><p:cSld><p:spTree>'
                    f"<p:nvGrpSpPr/><p:grpSpPr/>{''.join(shapes)}</p:spTree></p:cSld></p:sld>"
                ).encode(),
            )
        )
        rels = slide_rels.get(n, "")
        if n in notes:
            rels += (
                f'<Relationship Id="rIdNotes" Type="{REL_BASE}notesSlide" '
                f'Target="../notesSlides/notesSlide{n}.xml"/>'
            )
            members.append((f"ppt/notesSlides/notesSlide{n}.xml", notes_part(n, notes[n])))
        if n in diagrams:
            rels += (
                f'<Relationship Id="rIdDm" Type="{REL_BASE}diagramData" '
                f'Target="../diagrams/data{n}.xml"/>'
            )
            members.append((f"ppt/diagrams/data{n}.xml", diagrams[n]))
        if rels:
            members.append((f"ppt/slides/_rels/slide{n}.xml.rels", relationships(rels)))
    members.append(
        (
            "ppt/slideLayouts/slideLayout1.xml",
            (
                f'<?xml version="1.0" encoding="UTF-8"?><p:sldLayout {P_NS}><p:cSld><p:spTree>'
                f"{shape(layout_text)}</p:spTree></p:cSld></p:sldLayout>"
            ).encode(),
        )
    )
    return zip_bytes(members + (extra or []))


def notes_part(number: int, lines: list[str]) -> bytes:
    body = "".join(a_para(line) for line in lines)
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><p:notes {P_NS}><p:cSld><p:spTree>'
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="img"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
        '<p:sp><p:nvSpPr><p:cNvPr id="3" name="n"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr><p:spPr/>'
        f"<p:txBody><a:bodyPr/>{body}</p:txBody></p:sp>"
        '<p:sp><p:nvSpPr><p:cNvPr id="4" name="num"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr><p:spPr/>'
        f"<p:txBody><a:bodyPr/>{a_para(str(number))}</p:txBody></p:sp>"
        "</p:spTree></p:cSld></p:notes>"
    ).encode()
