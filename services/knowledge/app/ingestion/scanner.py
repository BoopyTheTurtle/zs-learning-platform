"""Malware scan behind an interface (DOC-02, spec 5.2).

The pipeline calls `Scanner.scan` and nothing else. A ClamAV or equivalent adapter implements
the same protocol and registers under a new name; `KNOWLEDGE_SCANNER` selects it. The stub below
makes no network call: it recognizes the EICAR test string, the harmless file every antivirus
product flags on purpose.

Contract every adapter must meet (the tests in `tests/test_ingestion.py` run against the stub and
name the cases):
- Fail closed. A file the scanner cannot read to the end is not clean. Return an unclean
  `ScanResult` (or raise `ScannerUnavailable`); never return clean after an error.
- Never raise anything else. A damaged archive, an encrypted member, or an odd compression
  method must not surface as a 500.
- Look inside containers, member by member, under the shared `ZipBudget`.
"""

from dataclasses import dataclass
from typing import Protocol

from app.config import Settings
from app.ingestion.zipguard import ArchiveRejected, BudgetedReader, ZipBudget

# Assembled from parts so this source file does not trip antivirus products itself.
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}" + b"$EICAR-STANDARD-ANTIVIRUS-" + b"TEST-FILE!$H+H*"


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
    """Flags the EICAR test string, also inside the members of a ZIP container (DOCX, PPTX).
    A container it cannot read to the end is flagged too."""

    name = "eicar-stub"

    def __init__(self, budget: ZipBudget | None = None):
        self.budget = budget or ZipBudget()

    def scan(self, data: bytes, filename: str) -> ScanResult:
        if EICAR in data:
            return ScanResult(False, self.name, "Eicar-Test-Signature")
        if data.startswith(b"PK\x03\x04"):
            return self._scan_archive(data)
        return ScanResult(True, self.name)

    def _scan_archive(self, data: bytes) -> ScanResult:
        try:
            with BudgetedReader(data, self.budget) as reader:
                for info in reader.archive.infolist():
                    if EICAR in reader.read(info):
                        return ScanResult(False, self.name, "Eicar-Test-Signature")
        except ArchiveRejected:
            return ScanResult(False, self.name, "Unreadable-Archive")
        except Exception:  # fail closed on anything unforeseen
            return ScanResult(False, self.name, "Unreadable-Archive")
        return ScanResult(True, self.name)


def _stub(settings: Settings) -> Scanner:
    return EicarStubScanner(settings.zip_budget())


SCANNERS = {EicarStubScanner.name: _stub}


def build_scanner(settings: Settings) -> Scanner:
    try:
        factory = SCANNERS[settings.scanner]
    except KeyError:
        raise RuntimeError(f"unknown KNOWLEDGE_SCANNER {settings.scanner!r}") from None
    return factory(settings)
