"""Read SprigCast's own code files once in the background, from early in start-up.

Parts of the window are loaded the first time they're used (pop-outs, the status word...). Right after an install
the first read of each file waited on the PC's virus scanner while the window stood still: 4.3 s at reopen_projectors
on V1 build 5 and 4.1-4.3 s at _show_render_health on build 40, with the window's thread waiting, not working, and
under 5% of the PC's CPU used (Dew, 2026-12-04). Reading each file that isn't loaded yet on a thread of its own has
the scanner look at it there, so a later import finds it checked and in memory. Reading a file lets Python's lock
go, so the window keeps answering meanwhile.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

CHUNK = 1 << 20
FIRST = ("app", "store", "output", "sources")  # where the parts loaded later live, read first
# Loaded within seconds of the window showing, and seen waiting on the scanner there: read before anything else.
# (Mike, build 20) read ahead from before the garden loads now: the window's own file, and the ones it imports as it is
# made that waited on a cold disk there (zoom_control, keys, updates, chat_bot, menu_look, chat_panel, stinger).
WINDOW = ("app/main_window", "app/zoom_control", "app/keys", "app/updates", "core/update", "app/chat_bot",
          "app/menu_look", "app/chat_panel", "render/stinger", "app/transitions_panel")
SOONEST = (*WINDOW, "app/projector", "app/health_word", "app/garden_check", "app/stats_panel")
# Other packages SprigCast loads within seconds, read right after SOONEST: the chat card's first sample picture
# imported PIL's ImageOps on the window's thread and the window stood still 6.8 s, 15 s after start (PC, 0.6 build
# 5, Dew: "loading main > ImageOps > ImagePalette").
OTHERS = ("PIL",)


def compiled_only(files: list[Path]) -> list[Path]:
    """Leaves out each source whose compiled file (in __pycache__ beside it) is in the list too."""
    compiled = {(p.parent.parent, p.name.split(".")[0]) for p in files if p.suffix == ".pyc"}
    return [p for p in files if p.suffix != ".py" or (p.parent, p.stem) not in compiled]


def other_files(names: tuple[str, ...] = OTHERS) -> list[Path]:
    """The code files of these other packages (wherever they are installed), for warm()."""
    import importlib.util

    out: list[Path] = []
    for name in names:
        try:
            spec = importlib.util.find_spec(name)
        except (ImportError, ValueError):
            continue
        if spec is None or not spec.submodule_search_locations:
            continue
        for place in spec.submodule_search_locations:
            out += sorted(p for p in Path(place).rglob("*") if p.suffix in (".py", ".pyc", ".pyd", ".so"))
    return compiled_only(out)


def files_to_warm(package: Path, loaded: set[str]) -> list[Path]:
    """The package's code files whose module isn't loaded yet (compiled .pyc beside them too), app/ first."""
    def module_of(path: Path) -> str:
        rel = path.relative_to(package.parent).with_suffix("")
        parts = [p for p in rel.parts if p != "__pycache__"]
        if path.suffix == ".pyc":
            parts[-1] = parts[-1].split(".")[0]  # name.cpython-312.pyc
        if parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts)

    found = [p for p in package.rglob("*") if p.suffix in (".py", ".pyc") and module_of(p) not in loaded]
    # A source whose compiled file is there is never opened by an import (the builds compile unchecked, and PySide's
    # own source read is skipped: core/pyside_reads.py), so only the compiled file is read ahead: half the files the
    # PC's virus scanner looks at on a cold start.
    found = compiled_only(found)
    rank = {name: i for i, name in enumerate(FIRST)}

    def order(path: Path) -> tuple:
        rel = path.relative_to(package).parts
        stem = "/".join(p for p in rel[:-1] if p != "__pycache__") + "/" + rel[-1].split(".")[0]
        return (0 if stem in SOONEST else 1), rank.get(rel[0], len(FIRST)), str(path)

    return sorted(found, key=order)


def _stem(package: Path, path: Path) -> str:
    rel = path.relative_to(package).parts
    return "/".join(p for p in rel[:-1] if p != "__pycache__") + "/" + rel[-1].split(".")[0]


def warm(files: list[Path], stop: threading.Event | None = None) -> tuple[int, int]:
    """Read each file through. Returns (files, bytes) read."""
    count = total = 0
    for path in files:
        if stop is not None and stop.is_set():
            break
        try:
            with open(path, "rb") as f:
                while chunk := f.read(CHUNK):
                    total += len(chunk)
            count += 1
        except OSError:
            continue
    return count, total


def start() -> threading.Thread:
    """Read the not-yet-loaded code files on a background thread (once, at start-up)."""
    import sprigcast

    package = Path(sprigcast.__file__).resolve().parent

    def run() -> None:
        began = time.monotonic()
        files = files_to_warm(package, set(sys.modules))
        soonest = [f for f in files if _stem(package, f) in SOONEST]
        files = soonest + other_files() + [f for f in files if f not in soonest]
        count, total = warm(files)
        log.info("start-up: read %d code files ahead (%.1f MB) in %.1f s", count, total / 2**20,
                 time.monotonic() - began)

    thread = threading.Thread(target=run, name="sprigcast-warm-files", daemon=True)
    thread.start()
    return thread
