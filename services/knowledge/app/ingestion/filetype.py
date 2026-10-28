"""File type by content, not by name (DOC-01).

The extension is a claim; the bytes decide. The pipeline compares both and rejects a mismatch.
"""

import io
import re
import zipfile
from enum import StrEnum


class Format(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"
    TXT = "txt"
    HTML = "html"


EXTENSIONS = {
    ".pdf": Format.PDF,
    ".docx": Format.DOCX,
    ".pptx": Format.PPTX,
    ".txt": Format.TXT,
    ".html": Format.HTML,
    ".htm": Format.HTML,
}

# ZIP containers. They carry embedded images, so they get their own, higher size limit.
OFFICE_FORMATS = frozenset({Format.DOCX, Format.PPTX})

_HTML_START = re.compile(
    r"(<!doctype\s+html|<html[\s>])|"
    r"^\s*(<!--.*?-->\s*)*<(head|body|title|meta|h[1-6]|p|div|table|ul|ol|article|section)[\s>/]",
    re.I | re.S,
)
_TEXT_CONTROLS = frozenset("\t\n\r\f")
_META_CHARSET = re.compile(rb"""charset\s*=\s*["']?([\w.-]+)""", re.I)


def decode_text(data: bytes) -> str | None:
    """Decode text bytes. Tries a byte-order mark, a declared HTML charset, UTF-8, then
    Windows-1257, the Baltic code page older Latvian files use. Returns None for binary data."""
    if b"\x00" in data[:8192] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    candidates = ["utf-8"]
    declared = _META_CHARSET.search(data[:2048])
    if declared:
        candidates.insert(0, declared.group(1).decode("ascii", errors="ignore"))
    candidates.append("cp1257")
    for encoding in candidates:
        try:
            text = data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        return text if _looks_like_text(text) else None
    return None


def _looks_like_text(text: str) -> bool:
    """Reject binary data that happens to decode: more than 1% control characters."""
    head = text[:8192]
    controls = sum(1 for c in head if ord(c) < 32 and c not in _TEXT_CONTROLS)
    return controls <= len(head) // 100


def _office_format(data: bytes) -> Format | None:
    """DOCX or PPTX by the part that names the package's main document; None for any other ZIP."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return None
    if "[Content_Types].xml" not in names:
        return None
    if "word/document.xml" in names:
        return Format.DOCX
    if "ppt/presentation.xml" in names:
        return Format.PPTX
    return None


def detect_format(data: bytes) -> Format | None:
    """The format the bytes show, or None when the pipeline does not handle them."""
    if b"%PDF-" in data[:1024]:
        return Format.PDF
    if data.startswith(b"PK\x03\x04"):
        return _office_format(data)
    text = decode_text(data)
    if text is None:
        return None
    return Format.HTML if _HTML_START.search(text[:4096]) else Format.TXT
