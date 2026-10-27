"""Malware scan behind an interface (DOC-02, spec 5.2).

The pipeline calls `Scanner.scan` and nothing else. A ClamAV or equivalent adapter implements
the same protocol and registers under a new name; `KNOWLEDGE_SCANNER` selects it. The stub below
makes no network call: it recognizes the EICAR test string, the harmless file every antivirus
product flags on purpose.
"""

import io
import zipfile
from dataclasses import dataclass
from typing import Protocol

from app.config import Settings

# Assembled from parts so this source file does not trip antivirus products itself.
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}" + b"$EICAR-STANDARD-ANTIVIRUS-" + b"TEST-FILE!$H+H*"
# An archive member larger than this is not unpacked by the stub scanner.
_MAX_MEMBER_BYTES = 50 * 1024 * 1024


@dataclass(frozen=True)
class ScanResult:
    clean: bool
    scanner: str
    signature: str | None = None


class ScannerUnavailable(Exception):
    """The scanner could not give a verdict. The pipeline fails closed: no verdict, no intake."""


class Scanner(Protocol):
    name: str

    def scan(self, data: bytes, filename: str) -> ScanResult: ...


class EicarStubScanner:
    """Flags the EICAR test string, also inside the members of a ZIP container (DOCX)."""

    name = "eicar-stub"

    def scan(self, data: bytes, filename: str) -> ScanResult:
        if EICAR in data:
            return ScanResult(False, self.name, "Eicar-Test-Signature")
        if data.startswith(b"PK\x03\x04"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    for info in archive.infolist():
                        if info.file_size > _MAX_MEMBER_BYTES:
                            return ScanResult(False, self.name, "Oversized-Archive-Member")
                        if EICAR in archive.read(info):
                            return ScanResult(False, self.name, "Eicar-Test-Signature")
            except zipfile.BadZipFile:
                pass  # the type check rejects it later
        return ScanResult(True, self.name)


SCANNERS: dict[str, type[Scanner]] = {EicarStubScanner.name: EicarStubScanner}


def build_scanner(settings: Settings) -> Scanner:
    try:
        return SCANNERS[settings.scanner]()
    except KeyError:
        raise RuntimeError(f"unknown KNOWLEDGE_SCANNER {settings.scanner!r}") from None
