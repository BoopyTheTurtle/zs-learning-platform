"""One budget for every ZIP container (DOCX and PPTX today; XLSX later).

An archive is hostile input. A few kilobytes can inflate to gigabytes, and the header that says
how big a member is can lie. The pipeline calls `check_archive` right after type detection and
before anything inflates a member. Every reader (the scanner, the DOCX and PPTX extractors)
then reads through `read_member`, which counts the bytes that actually come out and stops at the
budget.

The budget has three limits, all configurable (see `Settings`): total uncompressed size, member
count, and the compression ratio of any sizeable member.
"""

import io
import zipfile
from dataclasses import dataclass

CHUNK = 64 * 1024
# Small members may compress very well (a block of spaces); only sizeable ones face the ratio.
RATIO_APPLIES_FROM = 256 * 1024


@dataclass(frozen=True)
class ZipBudget:
    max_uncompressed_bytes: int = 200 * 1024 * 1024
    max_members: int = 2000
    max_ratio: float = 200.0


class ArchiveRejected(Exception):
    """The archive breaks the budget or cannot be read. The message is fit for the uploader."""


def open_archive(data: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise ArchiveRejected("The archive is damaged.") from exc


def check_archive(data: bytes, budget: ZipBudget) -> None:
    """Judge the archive from its headers, before inflating anything."""
    with open_archive(data) as archive:
        members = archive.infolist()
        if len(members) > budget.max_members:
            raise ArchiveRejected(f"The archive holds more than {budget.max_members} members.")
        total = 0
        for info in members:
            total += info.file_size
            if total > budget.max_uncompressed_bytes:
                raise ArchiveRejected("The archive is too large once unpacked.")
            if (
                info.file_size >= RATIO_APPLIES_FROM
                and info.file_size / max(info.compress_size, 1) > budget.max_ratio
            ):
                raise ArchiveRejected("The archive compresses suspiciously well.")


class BudgetedReader:
    """Reads members and counts the bytes that really come out, whatever the headers claim."""

    def __init__(self, data: bytes, budget: ZipBudget):
        self.archive = open_archive(data)
        self.budget = budget
        self.used = 0

    def __enter__(self) -> "BudgetedReader":
        return self

    def __exit__(self, *exc) -> None:
        self.archive.close()

    def read(self, info: zipfile.ZipInfo) -> bytes:
        """The member's bytes. Any failure (bad CRC, encryption, odd compression, an archive that
        inflates past its budget) raises `ArchiveRejected`; the caller never sees a raw zlib or
        zipfile error."""
        out = bytearray()
        try:
            with self.archive.open(info) as member:
                while chunk := member.read(CHUNK):
                    out += chunk
                    self.used += len(chunk)
                    if len(out) > info.file_size or self.used > self.budget.max_uncompressed_bytes:
                        raise ArchiveRejected("The archive inflates beyond its declared size.")
        except ArchiveRejected:
            raise
        except (
            Exception
        ) as exc:  # zlib.error, BadZipFile, RuntimeError, NotImplementedError, EOFError
            raise ArchiveRejected(f"Member {info.filename!r} cannot be read.") from exc
        return bytes(out)
