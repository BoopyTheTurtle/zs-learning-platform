"""Render a document to a PDF and page images (DOC-11), so a learner sees the slide or the page a
citation names.

Every format ends up as a PDF and one PNG per page. A PDF upload skips conversion. PPTX, DOCX,
TXT, and HTML go through LibreOffice running headless in this container, with no network, a
memory cap, and a wall-clock limit. A rasterizer (pdfium) turns each page into an image. Both
steps run in child processes, so a hostile file can crash, hang, or exhaust only the child.

This module sits behind the malware scan and the archive guards in `pipeline.py`: the converter
never sees an unscanned file.

Where the results live: beside the original in the blob store, under `<blob key>.render/`
(`document.pdf` and `<n>.png`). `render_prefix`, `pdf_key`, and `page_key` name the keys.
"""

import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app.ingestion.blobstore import BlobStore
from app.ingestion.filetype import Format, decode_text
from app.ingestion.htmlvisible import split_hidden

log = logging.getLogger("knowledge.render")

SERVICE_ROOT = Path(__file__).resolve().parents[2]  # the directory that holds `app/`
_KEEP_ENV = ("PATH", "SYSTEMROOT", "LANG", "LC_ALL", "VIRTUAL_ENV")

# LibreOffice picks the export filter from the document type; Impress needs the option that
# keeps hidden slides, or the PDF has fewer pages than the deck has slides.
_FILTERS = {
    Format.PPTX: 'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}',
    Format.DOCX: "pdf:writer_pdf_Export",
    Format.TXT: "pdf:writer_pdf_Export",
    Format.HTML: "pdf:writer_web_pdf_Export",
}
_SUFFIXES = {
    Format.PPTX: ".pptx",
    Format.DOCX: ".docx",
    Format.TXT: ".txt",
    Format.HTML: ".html",
}


class RenderError(Exception):
    """The file could not be rendered. `code` is stable, `message` is safe to show."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass(frozen=True)
class RenderConfig:
    """Every limit the render stage enforces. `from_settings` reads them from the environment."""

    soffice: str = "soffice"
    convert_timeout_s: float = 120.0
    convert_memory_mb: int = 4096  # address-space cap; LibreOffice reserves much more than it uses
    raster_timeout_s: float = 120.0
    raster_memory_mb: int = 2048
    image_width: int = 1600  # pixels; a 16:9 slide comes out 1600 by 900
    max_pages: int = 2000

    @classmethod
    def from_settings(cls, settings) -> "RenderConfig":
        return cls(
            soffice=settings.render_soffice,
            convert_timeout_s=settings.render_convert_timeout_s,
            convert_memory_mb=settings.render_convert_memory_mb,
            raster_timeout_s=settings.render_raster_timeout_s,
            raster_memory_mb=settings.render_raster_memory_mb,
            image_width=settings.render_image_width,
        )


@dataclass
class Rendered:
    """The result of the render stage. `pdf` is None for an uploaded PDF, whose original bytes
    are the PDF. The page images wait in a temporary directory until `close()` (or collection),
    so a 300-page document does not sit in memory."""

    page_count: int
    pdf: bytes | None
    page_texts: list[str]  # the text of each page, in order, as pdfium reads the rendered PDF
    _images: tempfile.TemporaryDirectory = field(repr=False)

    def image_path(self, page: int) -> Path:
        return Path(self._images.name) / f"{page}.png"

    def close(self) -> None:
        self._images.cleanup()


def render_prefix(blob_key: str) -> str:
    return f"{blob_key}.render"


def pdf_key(blob_key: str) -> str:
    return f"{render_prefix(blob_key)}/document.pdf"


def page_key(blob_key: str, page: int) -> str:
    return f"{render_prefix(blob_key)}/{page}.png"


def save(blobs: BlobStore, blob_key: str, rendered: Rendered) -> None:
    """Write the PDF (when the original is not one) and every page image beside the original."""
    if rendered.pdf is not None:
        blobs.put(pdf_key(blob_key), rendered.pdf)
    for page in range(1, rendered.page_count + 1):
        blobs.put(page_key(blob_key, page), rendered.image_path(page).read_bytes())


def page_texts_key(blob_key: str) -> str:
    return f"{render_prefix(blob_key)}/page_texts.json"


def save_page_texts(blobs: BlobStore, blob_key: str, page_texts: list[str]) -> None:
    """The text of each page, beside the images: a retry of a later stage places the units on
    pages without drawing the document again (#254). ASCII-escaped, so any locale reads it."""
    blobs.put(page_texts_key(blob_key), json.dumps(page_texts).encode("ascii"))


def load_page_texts(blobs: BlobStore, blob_key: str) -> list[str]:
    return json.loads(blobs.get(page_texts_key(blob_key)).decode("ascii"))


# --- child processes ---


def _child_env(home: str) -> dict[str, str]:
    env = {key: os.environ[key] for key in _KEEP_ENV if key in os.environ}
    env.update({"HOME": home, "TMPDIR": home, "TEMP": home, "TMP": home})
    return env


def _limit_memory(megabytes: int):
    """A `preexec_fn` that caps the child's address space, where the OS supports it."""
    if megabytes <= 0 or sys.platform == "win32":
        return None

    def apply() -> None:
        import resource

        limit = megabytes * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

    return apply


def _kill_tree(process: subprocess.Popen) -> None:
    """LibreOffice starts `soffice.bin` under a wrapper, so killing the wrapper alone leaves the
    real process running."""
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass
    process.kill()


def _run(
    argv: list[str],
    *,
    input_bytes: bytes | None,
    timeout_s: float,
    memory_mb: int,
    home: str,
    cwd: Path,
) -> subprocess.CompletedProcess:
    """Run a child in its own process group under a time and memory limit. Raises
    `subprocess.TimeoutExpired` after killing the whole group."""
    process = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=_child_env(home),
        start_new_session=sys.platform != "win32",
        preexec_fn=_limit_memory(memory_mb),
    )
    try:
        stdout, stderr = process.communicate(input_bytes, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        process.communicate()
        raise
    return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


# --- conversion ---


def _prepare_input(fmt: Format, data: bytes) -> bytes:
    """LibreOffice guesses the encoding of text and HTML from the system locale. Decode here and
    hand it UTF-8 with a byte-order mark, so Latvian diacritics survive. An HTML page loses its
    hidden elements first: LibreOffice would draw them (see `htmlvisible`)."""
    if fmt not in (Format.TXT, Format.HTML):
        return data
    text = decode_text(data)
    if text is None:
        raise RenderError(
            "render_failed", "The text file uses an encoding the renderer cannot read."
        )
    if fmt is Format.HTML:
        text, _ = split_hidden(text)
    return b"\xef\xbb\xbf" + text.encode("utf-8", errors="replace")


def convert_to_pdf(fmt: Format, data: bytes, config: RenderConfig) -> bytes:
    """LibreOffice, headless, with a fresh profile per run so two conversions never share state.
    The caller has scanned `data` and passed the archive guards."""
    with tempfile.TemporaryDirectory(prefix="render-") as work_name:
        work = Path(work_name)
        source = work / f"document{_SUFFIXES[fmt]}"
        out = work / "out"
        profile = work / "profile"
        out.mkdir()
        profile.mkdir()
        source.write_bytes(_prepare_input(fmt, data))
        argv = [
            config.soffice,
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--nodefault",
            "--nologo",
            f"-env:UserInstallation={profile.as_uri()}",
            "--convert-to",
            _FILTERS[fmt],
            "--outdir",
            str(out),
            str(source),
        ]
        try:
            done = _run(
                argv,
                input_bytes=None,
                timeout_s=config.convert_timeout_s,
                memory_mb=config.convert_memory_mb,
                home=work_name,
                cwd=work,
            )
        except FileNotFoundError as exc:
            log.error("renderer not installed: %s", exc)
            raise RenderError(
                "renderer_unavailable",
                "The document renderer is not installed. Try again later.",
                status=503,
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise RenderError(
                "render_timeout",
                f"Converting the file took longer than {config.convert_timeout_s:g} seconds, "
                "so it was stopped. Split the document or upload it as a PDF.",
            ) from exc
        result = out / "document.pdf"
        if done.returncode != 0 or not result.is_file() or result.stat().st_size == 0:
            log.error(
                "conversion failed (%s): %s",
                done.returncode,
                (done.stderr or b"")[-500:].decode("utf-8", errors="replace"),
            )
            raise RenderError(
                "render_failed",
                "The file could not be converted to a PDF. It may be damaged, or it may need "
                "more memory than the converter may use. Upload it as a PDF instead.",
            )
        return result.read_bytes()


def rasterize(pdf: bytes, out_dir: Path, config: RenderConfig) -> list[str]:
    """Render every page of `pdf` to `<out_dir>/<n>.png`; returns the text of each page."""
    arguments = json.dumps(
        {
            "out_dir": str(out_dir),
            "width": config.image_width,
            "max_pages": config.max_pages,
        }
    )
    try:
        done = _run(
            [sys.executable, "-m", "app.ingestion.rasterize_worker", arguments],
            input_bytes=pdf,
            timeout_s=config.raster_timeout_s,
            memory_mb=config.raster_memory_mb,
            home=str(out_dir),
            cwd=SERVICE_ROOT,
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderError(
            "render_timeout",
            f"Drawing the pages took longer than {config.raster_timeout_s:g} seconds, "
            "so it was stopped.",
        ) from exc
    if done.returncode != 0:
        log.error("rasterizer failed (%s): %s", done.returncode, done.stderr[-500:])
        raise RenderError(
            "render_failed",
            "The pages could not be drawn: the renderer stopped unexpectedly. "
            "The file may be damaged or too large.",
        )
    try:
        result = json.loads(done.stdout)
    except ValueError as exc:
        raise RenderError("render_failed", "The pages could not be drawn.") from exc
    if not result["ok"]:
        raise RenderError("render_failed", result["message"])
    return list(result["texts"])


def render(fmt: Format, data: bytes, config: RenderConfig) -> Rendered:
    """The PDF and page images of a scanned, guarded file."""
    pdf = None if fmt == Format.PDF else convert_to_pdf(fmt, data, config)
    images = tempfile.TemporaryDirectory(prefix="pages-")
    try:
        texts = rasterize(data if pdf is None else pdf, Path(images.name), config)
    except BaseException:
        images.cleanup()
        raise
    if not texts:
        images.cleanup()
        raise RenderError("render_failed", "The file has no pages to show.")
    return Rendered(page_count=len(texts), pdf=pdf, page_texts=texts, _images=images)


def discard(blobs: BlobStore, blob_key: str) -> None:
    """Remove a version's rendered files (a failed upload, a deleted version)."""
    blobs.delete(render_prefix(blob_key))
