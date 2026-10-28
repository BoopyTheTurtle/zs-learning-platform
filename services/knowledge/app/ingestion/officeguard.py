"""Active content in Office packages: macros, embedded objects, and links that leave the file.

A PPTX is a ZIP of XML parts. Extraction only reads text from a few of them, so none of this runs
in the service. The check exists because the original is kept, offered for download to curators,
and may travel on to other tools. A package that carries code or reaches outside itself is
rejected at upload, before the scanner or the extractor reads it.

Rejected, with the reason shown to the uploader:
- a macro project (`vbaProject.bin`, a macro-enabled content type) or ActiveX controls;
- embedded OLE objects and packages (`ppt/embeddings/`), which can hold any other file;
- an external relationship of a type that makes the application fetch or open something (OLE
  links, templates, linked workbooks, linked sub-documents), or that points at a local file or
  a network share (`file:` URLs, UNC paths, which leak credentials when opened).

An external hyperlink stays: it is text with an address, inert until a person clicks it.
"""

import re

from lxml import etree

from app.ingestion.zipguard import ArchiveRejected, BudgetedReader, ZipBudget

_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_XML = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)

_MACRO_PARTS = re.compile(r"(^|/)vbaProject\.bin$|(^|/)vbaData\.xml$", re.I)
_ACTIVEX_PARTS = re.compile(r"^(ppt|word)/activeX/", re.I)
_EMBEDDED_PARTS = re.compile(r"^(ppt|word)/embeddings/", re.I)
# Relationship types that open or fetch something outside the package when marked external.
_DANGEROUS_EXTERNAL = (
    "/oleObject",
    "/package",
    "/attachedTemplate",
    "/frame",
    "/subDocument",
    "/externalLink",
    "/externalLinkPath",
    "/control",
    "/vbaProject",
    "/slideMaster",
    "/slideLayout",
    "/slide",
    "/notesSlide",
)
_LOCAL_TARGET = re.compile(r"^(file:|\\\\|//|[a-z]:[\\/])", re.I)
_REL_PARTS = re.compile(r"(^|/)_rels/[^/]*\.rels$|^_rels/\.rels$")


def check_package(data: bytes, budget: ZipBudget) -> None:
    """Raise `ArchiveRejected` when the package carries active content. Reads only the content
    types part and the relationship parts, through the shared budget."""
    with BudgetedReader(data, budget) as reader:
        members = {info.filename: info for info in reader.archive.infolist()}
        for name in members:
            if _MACRO_PARTS.search(name):
                raise ArchiveRejected("The file contains a macro project. Remove the macros.")
            if _ACTIVEX_PARTS.match(name):
                raise ArchiveRejected("The file contains ActiveX controls. Remove them.")
            if _EMBEDDED_PARTS.match(name):
                raise ArchiveRejected(
                    "The file contains embedded objects. Paste their content as text or pictures."
                )
        content_types = members.get("[Content_Types].xml")
        if content_types is not None and b"macroEnabled" in reader.read(content_types):
            raise ArchiveRejected("The file is macro-enabled. Save a copy without macros.")
        for name, info in members.items():
            if _REL_PARTS.search(name):
                _check_relationships(reader.read(info))


def _check_relationships(raw: bytes) -> None:
    try:
        root = etree.fromstring(raw, _XML)
    except etree.XMLSyntaxError as exc:
        raise ArchiveRejected("A relationship part is damaged.") from exc
    for rel in root.iter(_REL + "Relationship"):
        if rel.get("TargetMode") != "External":
            continue
        kind = rel.get("Type") or ""
        target = rel.get("Target") or ""
        if kind.endswith(_DANGEROUS_EXTERNAL):
            raise ArchiveRejected("The file links to an external object. Remove the link.")
        if _LOCAL_TARGET.match(target.strip()):
            raise ArchiveRejected("The file links to a local file or a network share.")
