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
import os
import sys
import threading
import time
from pathlib import Path

from sprigcast import codepack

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
    # In plain text, one folder at a time: with a Path worked out for each of 1,300 files this thread kept Python busy
    # for 135 ms in the cloud (18 ms this way), taken from the window being made at the same time (2026-12-25).
    found: list[tuple[tuple, str]] = []
    rank = {name: i for i, name in enumerate(FIRST)}
    top = str(package)
    for folder, _folders, names in os.walk(top):
        inside = folder[len(top) + 1:].replace(os.sep, "/")
        compiled_here = inside.endswith("__pycache__")
        home = inside[:-len("__pycache__")].rstrip("/") if compiled_here else inside  # the folder of its source
        module = ".".join([package.name, *filter(None, home.split("/"))])
        for name in names:
            if not name.endswith((".py", ".pyc")):
                continue
            stem = name.split(".")[0] if compiled_here else name.rsplit(".", 1)[0]
            if (module if stem == "__init__" else f"{module}.{stem}") in loaded:
                continue
            path = f"{folder}{os.sep}{name}"
            first = inside.split("/")[0] or name
            found.append(((0 if f"{home}/{stem}" in SOONEST else 1, rank.get(first, len(FIRST)), path), path))
    # A source whose compiled file is there is never opened by an import (the builds compile unchecked, and PySide's
    # own source read is skipped: core/pyside_reads.py), so only the compiled file is read ahead: half the files the
    # PC's virus scanner looks at on a cold start.
    return compiled_only([Path(path) for _order, path in sorted(found)])


def _stem(package: Path, path: Path) -> str:
    rel = str(path)[len(str(package)) + 1:].replace(os.sep, "/").split("/")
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
        pack = codepack.current()  # one file has most of the code: read first, and its modules not one by one
        files = files_to_warm(package, set(sys.modules) | set(pack.modules if pack else ()))
        soonest = [f for f in files if _stem(package, f) in SOONEST]
        files = soonest + other_files() + [f for f in files if f not in soonest]
        if pack is not None:
            packed = {os.path.normcase(pack.file_of(name)) for name in pack.modules}
            files = [Path(pack.path), *(f for f in files if os.path.normcase(f) not in packed)]
        count, total = warm(files)
        log.info("start-up: read %d code files ahead (%.1f MB) in %.1f s", count, total / 2**20,
                 time.monotonic() - began)

    thread = threading.Thread(target=run, name="sprigcast-warm-files", daemon=True)
    thread.start()
    return thread
