"""The Tesseract adapter: one run of the local binary per page image.

Tesseract is the closed-mode engine the owner chose on 2026-11-13: it runs on a CPU with no
network, and a page it cannot read comes out as garbage, never as plausible invented text.
The engine and its language data have rows in `docs/models/register.md` (ADR-0013).

The binary runs as a child in its own process group, with a bare environment (no secret
reaches it), an address-space cap, and a wall-clock limit. Its input is always a local file
the rasterizer wrote. The engine can fetch an image when its input is a URL; this adapter
never passes one.

Command line, from the engine's manual page: `tesseract FILE stdout -l LANG+LANG --psm 3`.
Page segmentation mode 3 is the default: automatic layout analysis, no orientation detection.
"""

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.ingestion.ocr import OcrError
from app.ingestion.render import run_child

log = logging.getLogger("knowledge.ocr")

NAME = "tesseract"
# The service names languages by ISO 639-1; the engine wants its own three-letter names.
LANGUAGES = {"lv": "lav", "en": "eng"}
# The engine prints this and carries on with the languages that did load, so a missing
# Latvian file would pass for a successful run that reads Latvian as English.
MISSING_DATA = ("Failed loading language", "Error opening data file", "couldn't load any")


@dataclass(frozen=True)
class TesseractEngine:
    command: tuple[str, ...] = ("tesseract",)
    languages: tuple[str, ...] = ("lv", "en")
    data_dir: str = ""  # empty leaves the engine's built-in location
    memory_mb: int = 2048
    name: str = NAME

    def read_page(self, image: Path, *, timeout_s: float) -> str:
        argv = [
            *self.command,
            str(image),
            "stdout",
            "-l",
            "+".join(LANGUAGES.get(code, code) for code in self.languages),
            "--psm",
            "3",
        ]
        if self.data_dir:
            argv += ["--tessdata-dir", self.data_dir]
        try:
            done = run_child(
                argv,
                input_bytes=None,
                timeout_s=timeout_s,
                memory_mb=self.memory_mb,
                home=str(image.parent),
                cwd=image.parent,
            )
        except FileNotFoundError as exc:
            log.error("OCR engine not installed: %s", exc)
            raise OcrError(
                "ocr_unavailable", "The OCR engine is not installed. Try again later.", 503
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise OcrError(
                "ocr_timeout",
                f"Reading the page took longer than {timeout_s:g} seconds, so OCR was stopped.",
            ) from exc
        errors = (done.stderr or b"").decode("utf-8", errors="replace")
        if any(marker in errors for marker in MISSING_DATA):
            log.error("OCR language data missing: %s", errors[-500:])
            raise OcrError(
                "ocr_unavailable",
                "The OCR engine lacks the data for a configured language. Try again later.",
                503,
            )
        if done.returncode != 0:
            log.error("OCR engine failed (%s): %s", done.returncode, errors[-500:])
            raise OcrError("ocr_failed", "The OCR engine could not read the page image.")
        return done.stdout.decode("utf-8", errors="replace")


def build(settings: Settings) -> TesseractEngine:
    return TesseractEngine(
        command=(settings.ocr_command,) if settings.ocr_command else (NAME,),
        languages=tuple(code.strip() for code in settings.ocr_languages.split(",") if code.strip()),
        data_dir=settings.ocr_data_dir,
        memory_mb=settings.ocr_memory_mb,
    )
