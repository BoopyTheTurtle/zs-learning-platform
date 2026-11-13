"""Run an extractor in a child process under a wall-clock limit.

Parsing is the riskiest step: a hostile file can spin a parser for minutes or eat memory. In the
service process that would stall a worker thread and, in time, the whole thread pool, `/health`
included. Here the parent waits at most `timeout_s`, then kills the child and rejects the upload.
The child gets a bare environment, so no secret reaches code that parses untrusted bytes.
"""

import json
import logging
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from app.ingestion.extractors import EXTRACTORS, ExtractedDoc, ExtractionError, ExtractLimits, Unit
from app.ingestion.filetype import Format

log = logging.getLogger("knowledge.ingestion")

SERVICE_ROOT = Path(__file__).resolve().parents[2]  # the directory that holds `app/`
_KEEP_ENV = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "VIRTUAL_ENV", "LANG", "LC_ALL")


class ExtractionTimeout(ExtractionError):
    """The extractor did not finish in time and was killed."""


def worker_argv(fmt: Format, arguments: str) -> list[str]:
    """The command that runs the extraction worker. The supervisor takes any function with this
    shape, so a test can substitute a worker that never finishes and exercise the kill path
    without racing a real clock."""
    return [sys.executable, "-m", "app.ingestion.worker", fmt.value, arguments]


def extract_isolated(
    fmt: Format,
    data: bytes,
    limits: ExtractLimits,
    *,
    timeout_s: float,
    memory_mb: int = 0,
    command: Callable[[Format, str], Sequence[str]] | None = None,
) -> ExtractedDoc:
    """Extract in a child process. `timeout_s` of zero runs in this process instead. `command`
    builds the child's argv; the default runs `app.ingestion.worker`."""
    if timeout_s <= 0:
        return EXTRACTORS[fmt].extract(data, limits)
    arguments = json.dumps(
        {
            "max_units": limits.max_units,
            "max_pdf_pages": limits.max_pdf_pages,
            "zip": [
                limits.zip_budget.max_uncompressed_bytes,
                limits.zip_budget.max_members,
                limits.zip_budget.max_ratio,
            ],
            "memory_mb": memory_mb,
        }
    )
    env = {key: os.environ[key] for key in _KEEP_ENV if key in os.environ}
    try:
        done = subprocess.run(
            list((command or worker_argv)(fmt, arguments)),
            input=data,
            capture_output=True,
            timeout=timeout_s,
            cwd=SERVICE_ROOT,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtractionTimeout(
            f"Reading the file took longer than {timeout_s:g} seconds, so it was stopped."
        ) from exc
    if done.returncode != 0:
        log.error("extraction child failed (%s): %s", done.returncode, done.stderr[-500:])
        raise ExtractionError("The file could not be read: the reader stopped unexpectedly.")
    try:
        result = json.loads(done.stdout)
    except ValueError as exc:
        raise ExtractionError("The file could not be read.") from exc
    if not result["ok"]:
        raise ExtractionError(result["message"])
    return ExtractedDoc(
        [Unit(kind, text, level, page) for kind, text, level, page in result["units"]],
        page_count=result["page_count"],
        raw_lines=result["raw_lines"],
        control_chars=result.get("control_chars", 0),
    )
