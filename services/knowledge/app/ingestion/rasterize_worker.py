"""Child-process entry point for page rendering: `python -m app.ingestion.rasterize_worker <json>`.

The parent (`render.py`) sends the PDF on stdin and a JSON string of options as the argument. The
child writes `<n>.png` for each page into `out_dir`, then one JSON document to stdout with the page
count and each page's text. pdfium is C code that parses an untrusted file, so it runs here and
not in the service process. Its text reading is the one the paging step trusts: pypdf garbles the
Latvian letters in a LibreOffice PDF, pdfium does not.
"""

import json
import sys
from pathlib import Path

MAX_SCALE = 4.0  # a page smaller than the target width is drawn at most this much larger
MAX_SIDE = 4000  # pixels; a very tall page is drawn smaller than the target width


def main() -> int:
    options = json.loads(sys.argv[1])
    data = sys.stdin.buffer.read()
    out_dir = Path(options["out_dir"])
    try:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(data)
        count = len(pdf)
        if count > options["max_pages"]:
            result = {
                "ok": False,
                "message": f"The file has more than {options['max_pages']} pages.",
            }
        else:
            texts = []
            for number in range(count):
                page = pdf[number]
                width, height = page.get_size()
                scale = min(options["width"] / width, MAX_SIDE / height, MAX_SCALE)
                bitmap = page.render(scale=scale, grayscale=options.get("grayscale", False))
                bitmap.to_pil().save(out_dir / f"{number + 1}.png")
                textpage = page.get_textpage()
                texts.append(textpage.get_text_range())
                textpage.close()
                page.close()
            result = {"ok": True, "page_count": count, "texts": texts}
    except MemoryError:
        result = {"ok": False, "message": "The pages need more memory than the renderer may use."}
    except Exception as exc:  # pdfium raises PdfiumError for a damaged or protected file
        result = {"ok": False, "message": f"The pages could not be drawn ({type(exc).__name__})."}
    sys.stdout.buffer.write(json.dumps(result).encode("ascii"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
