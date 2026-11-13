"""Child-process entry point for extraction: `python -m app.ingestion.worker <format> <limits>`.

The parent (`isolated.py`) sends the file on stdin and a JSON string of limits as the second
argument. The child writes one JSON document to stdout. It imports no settings and sees no
secrets: the parent gives it a bare environment.
"""

import json
import sys

from app.ingestion.extractors import EXTRACTORS, ExtractionError, ExtractLimits
from app.ingestion.filetype import Format
from app.ingestion.zipguard import ZipBudget


def _cap_memory(megabytes: int) -> None:
    try:
        import resource  # POSIX only
    except ImportError:
        return
    if megabytes > 0:
        limit = megabytes * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def main() -> int:
    fmt = Format(sys.argv[1])
    raw = json.loads(sys.argv[2])
    _cap_memory(raw.get("memory_mb", 0))
    limits = ExtractLimits(
        max_units=raw["max_units"],
        max_pdf_pages=raw["max_pdf_pages"],
        zip_budget=ZipBudget(*raw["zip"]),
    )
    data = sys.stdin.buffer.read()
    try:
        doc = EXTRACTORS[fmt].extract(data, limits)
        result = {
            "ok": True,
            "units": [[u.kind, u.text, u.level, u.page] for u in doc.units],
            "page_count": doc.page_count,
            "raw_lines": doc.raw_lines,
            "control_chars": doc.control_chars,
        }
    except ExtractionError as exc:
        result = {"ok": False, "message": str(exc)}
    except MemoryError:
        result = {"ok": False, "message": "The file needs more memory than the reader may use."}
    sys.stdout.buffer.write(json.dumps(result).encode("ascii"))  # ASCII-escaped: any locale works
    return 0


if __name__ == "__main__":
    sys.exit(main())
