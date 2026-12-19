"""A3 (creator list 2026-12-09): search SprigCast's help inside the app, offline.

The help's one source is the repo's docs/help/<slug>.md (front matter + Markdown; README there). The wheel carries
that folder as sprigcast/data/help (pyproject force-include); a source checkout reads docs/help itself. The index is
made in memory the first time someone searches (13 small files, a few milliseconds), so nothing is kept running.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from sprigcast.core.lang import machine_words

SITE = "https://sprigcast.slothbloom.com/guide/"
_HERE = Path(__file__).resolve().parent


def help_folder() -> Path | None:
    """Where the help files are: in the installed package, else the source checkout's docs/help."""
    for folder in (_HERE.parent / "data" / "help", _HERE.parents[2] / "docs" / "help"):
        if folder.is_dir() and any(folder.glob("*.md")):
            return folder
    return None


@dataclass
class Page:
    slug: str
    title: str
    group: str = ""
    order: int = 99
    summary: str = ""
    keywords: list[str] = field(default_factory=list)
    opens: str = ""
    body: str = ""

    @property
    def url(self) -> str:
        return SITE + self.slug


def _front(text: str) -> tuple[dict[str, str], str]:
    """(front matter, the Markdown after it)."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    head: dict[str, str] = {}
    for line in text[3:end].splitlines():
        key, sep, value = line.partition(":")
        if sep:
            head[key.strip().lower()] = value.split("  #")[0].strip()
    return head, text[end + 4:].lstrip("\n")


SYSTEMS = {"win32": "Windows", "darwin": "Mac"}


def own_system_first(body: str, platform: str | None = None) -> str:
    """A list with one line per system ("- **Windows:** ...", "- **Mac:** ...", "- **Linux:** ...") with this
    system's line first (Lichen, build 19 Ubuntu: Getting started led with the Windows .exe steps)."""
    import sys

    own = SYSTEMS.get(platform or sys.platform, "Linux")
    lines = body.split("\n")
    marks = tuple(f"- **{name}:**" for name in ("Windows", "Mac", "Linux"))
    i = 0
    while i < len(lines):
        if lines[i].startswith(marks):
            j = i
            while j < len(lines) and lines[j].startswith(marks):
                j += 1
            block = lines[i:j]
            block.sort(key=lambda line: not line.startswith(f"- **{own}:**"))  # stable: the rest keep their order
            lines[i:j] = block
            i = j
        else:
            i += 1
    return "\n".join(lines)


def load(folder: Path | None = None) -> list[Page]:
    """Every help page, in the guide's order."""
    folder = folder or help_folder()
    if folder is None:
        return []
    pages = []
    for path in sorted(folder.glob("*.md")):
        if path.stem.lower() == "readme":
            continue
        head, body = _front(path.read_text(encoding="utf-8"))
        body = machine_words(own_system_first(body), keys=False)  # (pages name ⌘ keys themselves)  # (user 2026-12-18) this system's steps and words
        head["summary"] = machine_words(head.get("summary", ""))
        try:
            order = int(head.get("order") or 99)
        except ValueError:
            order = 99
        pages.append(Page(path.stem, head.get("title") or path.stem.replace("-", " ").capitalize(),
                          head.get("group", ""), order, head.get("summary", ""),
                          [k.strip() for k in head.get("keywords", "").split(",") if k.strip()],
                          head.get("opens", ""), body))
    groups = ("Start here", "Using SprigCast", "Help")
    pages.sort(key=lambda p: (groups.index(p.group) if p.group in groups else len(groups), p.order, p.title))
    return pages


def terms(folder: Path | None = None) -> dict[str, list[str]]:
    """Other apps' words -> SprigCast's (scene -> bloom), from terms.json."""
    folder = folder or help_folder()
    try:
        data = json.loads((folder / "terms.json").read_text(encoding="utf-8")) if folder else {}
    except (OSError, ValueError):
        return {}
    return {str(k).lower(): [str(v).lower() for v in vs] for k, vs in (data.get("terms") or {}).items()}


_WORD = re.compile(r"[\w']+")


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


class Index:
    """search(query) -> pages, best first. Title words count most, then keywords and summary, then the text."""

    def __init__(self, pages: list[Page], synonyms: dict[str, list[str]] | None = None):
        self.pages = pages
        self.synonyms = synonyms or {}
        self._fields = [(set(_words(p.title)), set(_words(" ".join(p.keywords))), set(_words(p.summary)),
                         _words(p.body)) for p in pages]

    def search(self, query: str, most: int = 8) -> list[Page]:
        asked = _words(query)
        if not asked:
            return list(self.pages)
        scored = []
        for page, (title, keys, summary, body) in zip(self.pages, self._fields):
            total, every = 0.0, True
            for word in asked:
                choices = [word, *self.synonyms.get(word, [])]
                best = 0.0
                for w in choices:
                    best = max(best, 10.0 if w in title else 0.0, 6.0 if w in keys else 0.0,
                               4.0 if w in summary else 0.0, min(3.0, 0.5 * body.count(w)))
                    if not best and len(w) >= 3:  # a word still being typed: "reco" finds "recording"
                        best = max(best, 5.0 if any(t.startswith(w) for t in title | keys) else 0.0,
                                   1.0 if any(t.startswith(w) for t in body) else 0.0)
                every = every and best > 0
                total += best
            if total > 0:
                scored.append((total * (1.5 if every else 1.0), page))
        scored.sort(key=lambda s: -s[0])
        return [page for _score, page in scored[:most]]


_INDEX: Index | None = None


def index() -> Index:
    global _INDEX
    if _INDEX is None:
        _INDEX = Index(load(), terms())
    return _INDEX
