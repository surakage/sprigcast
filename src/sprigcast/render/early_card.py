"""macOS: open the graphics card at the very start of SprigCast, on a thread of its own.

A MacBook Pro with two chips starts on the built-in one, and the first program that asks for OpenGL without
automatic switching wakes the other. moderngl's start is such an ask, and it keeps Python's lock the whole time
(glcontext has no Py_BEGIN_ALLOW_THREADS), so the window stood still while it was being made: in the logs of a
2018 MacBook Pro (Maple, 0.7 test build 2) the Radeon's line came about 0.95 s after the line before it when
SprigCast had started on the Intel chip, and 0.06 s after when the Radeon was already on.

Here the same ask is made through ctypes, which lets go of Python's lock, while SprigCast reads its settings and
garden. The context is only held until the compositor has its own (render/compositor.py create_context), so the
card doesn't go back to sleep in between. Nothing is drawn with it.

Off switch: SPRIGCAST_NO_EARLY_CARD=1. Any failure leaves the start as it was.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time

log = logging.getLogger(__name__)

FRAMEWORK = "/System/Library/Frameworks/OpenGL.framework/OpenGL"
WAIT_S = 5.0  # the compositor waits this long at most, then starts OpenGL itself as before
# glcontext's own attributes (darwin.cpp), so the same chip is picked: OpenGL 4.1 core, else 3.2 core
PROFILE, GL4_CORE, GL3_CORE = 99, 0x4100, 0x3200


class EarlyCard:
    def __init__(self, load=ctypes.CDLL):
        self._load = load
        self._gl = None
        self._context = ctypes.c_void_p()
        self._thread = threading.Thread(target=self._open, name="sprigcast-early-card", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _open(self) -> None:
        began = time.perf_counter()
        try:
            gl = self._load(FRAMEWORK)
            pointer = ctypes.POINTER(ctypes.c_void_p)
            gl.CGLChoosePixelFormat.argtypes = [ctypes.POINTER(ctypes.c_int), pointer, ctypes.POINTER(ctypes.c_int)]
            gl.CGLCreateContext.argtypes = [ctypes.c_void_p, ctypes.c_void_p, pointer]
            for name in ("CGLDestroyPixelFormat", "CGLSetCurrentContext", "CGLDestroyContext"):
                getattr(gl, name).argtypes = [ctypes.c_void_p]
            picture, count = ctypes.c_void_p(), ctypes.c_int()
            for profile in (GL4_CORE, GL3_CORE):
                gl.CGLChoosePixelFormat((ctypes.c_int * 3)(PROFILE, profile, 0), ctypes.byref(picture),
                                        ctypes.byref(count))
                if picture.value:
                    break
            else:
                log.info("graphics: the card couldn't be opened early (no OpenGL 3.2 here)")
                return
            context = ctypes.c_void_p()
            made = gl.CGLCreateContext(picture, None, ctypes.byref(context))
            gl.CGLDestroyPixelFormat(picture)
            if made != 0 or not context.value:
                log.info("graphics: the card couldn't be opened early (%s)", made)
                return
            gl.CGLSetCurrentContext(context)  # the driver does some of its loading only now
            gl.CGLSetCurrentContext(None)
            self._gl, self._context = gl, context
            log.info("graphics: the card was opened early, in %.0f ms", 1000 * (time.perf_counter() - began))
        except Exception as exc:  # noqa: BLE001 (only a head start: the compositor opens the card itself)
            log.info("graphics: the card couldn't be opened early (%s)", exc)

    def wait(self) -> None:
        """Until the card is open. Python's lock is free meanwhile."""
        self._thread.join(WAIT_S)

    def close(self) -> None:
        """The compositor has a context of its own now."""
        if self._thread.is_alive():
            return  # still opening after WAIT_S: left for the end of the process
        gl, context = self._gl, self._context
        self._gl, self._context = None, ctypes.c_void_p()
        if gl is not None and context.value:
            gl.CGLDestroyContext(context)


_early: EarlyCard | None = None


def start() -> None:
    """Called once, early in app/main.py. Does nothing off a Mac."""
    global _early
    if sys.platform != "darwin" or os.environ.get("SPRIGCAST_NO_EARLY_CARD") == "1" or _early is not None:
        return
    _early = EarlyCard()
    _early.start()


def wait() -> None:
    if _early is not None:
        _early.wait()


def close() -> None:
    global _early
    early, _early = _early, None
    if early is not None:
        early.close()
