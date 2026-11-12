"""Hidden elements of an HTML source never become content (DOC-01).

A web page carries text its author hides from the reader: counters, anchors for scripts, notes
that open on a click. A browser honours `hidden` and an inline `display: none`; the renderer
here does not, and the stdlib parser does not either. Left alone, such text lands on the page
image and in the index as if the document said it.

`split_hidden` takes the hidden elements out once, for the extractor and the renderer alike.
It reads an element's own attributes only: `hidden`, or an inline `display: none` or
`visibility: hidden`. A rule in a style sheet is not evaluated. The hidden text is returned
beside the page, because the classification check still reads it (SEC-01).
"""

import re

from lxml import etree, html

_HIDDEN_STYLE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", re.I)
# A cheap test first: most pages hide nothing, and those must reach the parser byte for byte.
_MAY_HIDE = re.compile(r"<[^>]*\s(?:hidden\b|style\s*=)", re.I)


def is_hidden(attributes) -> bool:
    """Whether an element's own attributes hide it."""
    return "hidden" in attributes or bool(_HIDDEN_STYLE.search(attributes.get("style") or ""))


def split_hidden(text: str) -> tuple[str, list[str]]:
    """The page without its hidden elements, and the text those elements held.

    A page that hides nothing comes back unchanged. A page the parser cannot read also comes
    back unchanged; the extractor and the renderer then judge it as they did before.
    """
    if not _MAY_HIDE.search(text):
        return text, []
    try:
        root = html.document_fromstring(
            text.encode("utf-8"), parser=html.HTMLParser(encoding="utf-8")
        )
    except (etree.LxmlError, ValueError):
        return text, []
    hidden = [
        el
        for el in root.iter()
        if isinstance(el.tag, str) and el.getparent() is not None and is_hidden(el.attrib)
    ]
    if not hidden:
        return text, []
    held: list[str] = []
    for el in hidden:
        if any(ancestor in hidden for ancestor in el.iterancestors()):
            continue  # it leaves with its hidden ancestor
        held += [part for part in el.itertext() if part.strip()]
        el.drop_tree()  # keeps the text that follows the element
    return html.tostring(root.getroottree(), encoding="unicode"), held
