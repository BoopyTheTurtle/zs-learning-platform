"""OCR engine adapters. An engine's name, binary, and quirks live here and nowhere else.

To add an engine: register it in `docs/models/register.md` first (ADR-0013), write a module
with a `NAME` and a `build(settings)` that returns an `OcrEngine`, and list it in `ENGINES`.
"""

from app.config import Settings
from app.ingestion.ocr import OcrEngine
from app.ingestion.ocr.engines import tesseract

OFF = "off"
ENGINES = {tesseract.NAME: tesseract.build}


def build_ocr(settings: Settings) -> OcrEngine | None:
    """The engine `KNOWLEDGE_OCR_ENGINE` names, or None when OCR is switched off."""
    if settings.ocr_engine == OFF:
        return None
    try:
        factory = ENGINES[settings.ocr_engine]
    except KeyError:
        raise RuntimeError(f"unknown KNOWLEDGE_OCR_ENGINE {settings.ocr_engine!r}") from None
    return factory(settings)
