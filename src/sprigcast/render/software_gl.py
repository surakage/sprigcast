"""CPU drawing for a Windows PC whose graphics can't give OpenGL 3.3: no graphics driver, or graphics from before
2012 (Intel HD 2000/3000 offer 3.1). Instead of "SprigCast can't run here", the picture is drawn on the CPU by
Mesa's llvmpipe, which already ships with SprigCast: Qt's opengl32sw.dll (packaging/prune.py keeps it). The
Windows installer check runs the whole app on it on a runner with no graphics driver (windows-installer.yml).

It's tried by itself, only after the PC's own OpenGL said no, so it costs nothing anywhere else. The drawing is
slower, so app/lowend.py sees "llvmpipe" and offers light settings (user, 2026-11-29: "the bare minimum to stream
is possible"). Linux has Mesa's llvmpipe already, and every Mac offers OpenGL 4.1, so this is Windows only.

Everything that looks OpenGL functions up by hand (render/gl_unlocked.py, render/gpu_wait.py) asks `library()`,
so it reads the same opengl32 the context came from.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

DLL = "opengl32sw.dll"
ACTIVE = False  # this run draws on the CPU through Qt's Mesa


def dll_path() -> Path | None:
    """Qt's Mesa beside PySide6, or None (not Windows, or a copy without it)."""
    if sys.platform != "win32":
        return None
    try:
        import PySide6

        found = Path(PySide6.__file__).parent / DLL
    except Exception:  # noqa: BLE001
        return None
    return found if found.is_file() else None


def library() -> str:
    """The opengl32 to look functions up in: Mesa's while it draws, else the PC's own."""
    return str(dll_path()) if ACTIVE and dll_path() else "opengl32"


def create(moderngl, first: BaseException):
    """An OpenGL 3.3 context on the CPU, once the PC's own OpenGL failed with `first`; None when there's no Mesa
    here or it failed too (the caller then says what the PC's graphics offer)."""
    global ACTIVE
    path = dll_path()
    if path is None:
        return None
    try:
        ctx = moderngl.create_standalone_context(require=330, libgl=str(path))
    except Exception as exc:  # noqa: BLE001
        log.warning("graphics: CPU drawing (Mesa) couldn't start either: %s", exc)
        return None
    ACTIVE = True
    log.warning("graphics: the PC's OpenGL 3.3 didn't start (%s); drawing on the CPU instead (Mesa)", first)
    return ctx
