"""The size a local web page is built for (an alert or overlay made as an HTML file), read from the file itself, so
it comes in at that size on the canvas, its shape kept (user 2026-12-16: "shown at the size it is stored in the
local page"). Only what the page states: a viewport meta with a width and height, or a width and height in px on
html, body, :root or the page's first #id/.class box. Nothing is run or fetched; None when it states no size."""

from __future__ import annotations

import re
from pathlib import Path

MAX_BYTES = 256 * 1024  # a page's head and first styles are well inside this
LIMIT = 7680  # the dialog's largest size

_VIEWPORT = re.compile(r"<meta[^>]+name\s*=\s*[\"']viewport[\"'][^>]*>", re.I)
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_PX = r"\s*:\s*(\d{2,5})(?:\.\d+)?px"


def _pair(text: str, width_pat: str, height_pat: str) -> tuple[int, int] | None:
    w, h = re.search(width_pat, text, re.I), re.search(height_pat, text, re.I)
    if not w or not h:
        return None
    size = int(w.group(1)), int(h.group(1))
    return size if all(0 < v <= LIMIT for v in size) else None


def declared_size(path: str | Path) -> tuple[int, int] | None:
    """(width, height) the page at path says it's built for, or None."""
    try:
        with open(path, "rb") as fh:
            text = fh.read(MAX_BYTES).decode("utf-8", "replace")
    except OSError:
        return None
    for meta in _VIEWPORT.findall(text):
        size = _pair(meta, r"width\s*=\s*(\d{2,5})", r"height\s*=\s*(\d{2,5})")
        if size:
            return size
    boxes: list[tuple[int, int]] = []
    for selectors, body in _RULE.findall(text):
        names = {s.strip().lower() for s in selectors.split(",")}
        size = _pair(body, r"(?<![-\w])width" + _PX, r"(?<![-\w])height" + _PX)
        if not size:
            continue
        if names & {"html", "body", ":root", "html, body"}:
            return size
        if any(n.startswith(("#", ".")) and " " not in n for n in names):
            boxes.append(size)
    return boxes[0] if boxes else None
