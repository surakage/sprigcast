"""Helpers for sources that draw their frames with QPainter (store plugins like Snap and Death count).

PySide keeps Python's lock (the GIL) for the whole of every QPainter call, so while a source paints,
no other Python thread runs: not the encoders, not the sound. The 60-minute soak showed what that
costs: a death count drawing its SVGs from scratch every frame missed render ticks and starved the
recording's encoder into dropping frames. So:

- art(): an SVG is drawn to a picture once per size and reused; drawing a picture is cheap.
- Frame: hands the painted QImage to the GPU exactly as QPainter left it (premultiplied BGRA, "pBGRA"),
  without a conversion or a NumPy copy; the compositor draws it like a sprig's texture.
- Stills: once a show stops moving (a held polaroid, a gravestone standing still) a source returns
  None, so nothing is painted or uploaded until it moves again.
"""

from __future__ import annotations

import logging
import os
import time
import weakref
from collections.abc import Callable
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

_FONTS_LOADED: list[str] = []


NUNITO_WEIGHTS = ("Regular", "Medium", "SemiBold", "Bold", "ExtraBold", "Black")  # data/fonts/Nunito-<weight>.ttf


def brand_fonts() -> list[str]:
    """Load SprigCast's own font (Nunito, data/fonts, SIL Open Font License) into Qt once, so captions, the
    stream timer, the clock and Now playing look the same on every PC (it isn't on Windows: they fell back to
    Segoe UI, and to plain Segoe UI on Windows 10). Returns the family names it added (empty if it couldn't)."""
    if _FONTS_LOADED:
        return [f for f in _FONTS_LOADED if f]
    from importlib import resources

    from PySide6.QtGui import QFontDatabase

    from PySide6.QtCore import QByteArray

    # One file per weight, not the one variable font: its built-in weight is ExtraLight (200), and Windows drew
    # every weight Qt asked of it at that, so the app's text came out thin and blurry, a short-barred "t" read as
    # "l" ("Starling Soon") and the letters looked spaced out (user's PC, V1 build, 2026-12-03).
    for weight in NUNITO_WEIGHTS:
        try:
            data = resources.files("sprigcast.data").joinpath("fonts", f"Nunito-{weight}.ttf").read_bytes()
            font_id = QFontDatabase.addApplicationFontFromData(QByteArray(data))
            for family in QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []:
                if family not in _FONTS_LOADED:
                    _FONTS_LOADED.append(family)
        except Exception:  # noqa: BLE001 (a missing font only means the next one in the list is used)
            pass
    _FONTS_LOADED.append("")  # tried: don't try again
    return [f for f in _FONTS_LOADED if f]


UNUSED_S = 180.0  # a kept picture nothing drew from for this long is let go, on air or not
_KEPTS: weakref.WeakSet[Kept] = weakref.WeakSet()


class Kept(dict):
    """A cache of pictures that are made again when they're needed, each knowing when it was last used.

    forget_art() runs once nothing is going out. A stream that never ends never got there, so the pictures of every
    card and game shown stayed: 85 MB of medal cards and 40 MB of ponds after one turn of each plugin at 1080p, and
    the 24/7 Mac climbed all day (Maple, 0.7 test builds 5 and 6)."""

    __hash__ = object.__hash__  # (by identity, for the list of them)

    def __init__(self):
        super().__init__()
        self._used: dict = {}
        _KEPTS.add(self)

    def __getitem__(self, key):
        value = super().__getitem__(key)
        self._used[key] = time.monotonic()
        return value

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:  # (not "in" first: it may go between the two, on another thread)
            return default

    def __setitem__(self, key, value) -> None:
        self._used[key] = time.monotonic()
        super().__setitem__(key, value)

    def forget_unused(self, before: float) -> int:
        """Let go of what was last used before that moment. Returns how many went."""
        gone = [key for key, used in list(self._used.items()) if used < before]
        for key in gone:
            self._used.pop(key, None)
            self.pop(key, None)
        return len(gone)


def forget_unused(now: float | None = None) -> int:
    """Every Kept's pictures not used for UNUSED_S go (every 10 s, app/main.py). A card on screen keeps its own
    picture: only what it was painted from goes. SPRIGCAST_KEEP_UNUSED_ART=1 keeps them all, as before."""
    if os.environ.get("SPRIGCAST_KEEP_UNUSED_ART") == "1":
        return 0
    before = (time.monotonic() if now is None else now) - UNUSED_S
    return sum(kept.forget_unused(before) for kept in list(_KEPTS))


_ART: dict[tuple, object] = Kept()  # (file, w, h) -> QImage
_SVG: dict[Path, bytes] = {}
MOST_ART = 64


def art(path: Path, width: float, height: float):
    """The SVG at path drawn into a see-through picture of this size (cached)."""
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    w, h = max(1, round(width)), max(1, round(height))
    key = (path, w, h)
    image = _ART.get(key)
    if image is not None:
        return image
    data = _SVG.get(path)
    if data is None:
        data = _SVG[path] = path.read_bytes()
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    renderer = QSvgRenderer(QByteArray(data))
    renderer.render(p, QRectF(0, 0, w, h))
    p.end()
    del renderer
    if len(_ART) >= MOST_ART:
        _ART.pop(next(iter(_ART)))
    _ART[key] = image
    return image


_AT_REST: dict[str, Callable[[], None]] = {}


def at_rest(name: str, let_go: Callable[[], None]) -> None:
    """let_go() is called with forget_art: a cache of pictures that are made again when they're needed. One for each
    name, so a plugin that is loaded again takes its old one's place. Called on the window's thread."""
    _AT_REST[name] = let_go


def forget_art() -> None:
    """Let the cached art go (when the show ends, a minute after a bloom switch with nothing going out); it's drawn
    again the next time it's needed."""
    _ART.clear()
    _SVG.clear()
    for name, let_go in list(_AT_REST.items()):
        try:
            let_go()
        except Exception as exc:  # noqa: BLE001 (a plugin's: the others still let go of theirs)
            log.warning("%s couldn't let go of its pictures: %s", name, exc)


def draw(p, path: Path, rect, sharp_at: float = 1.0) -> None:
    """Draw the SVG into rect (painter units). sharp_at: how many pixels one unit covers at most."""
    from PySide6.QtCore import QRectF

    image = art(path, rect.width() * sharp_at, rect.height() * sharp_at)
    p.drawImage(rect, image, QRectF(0, 0, image.width(), image.height()))


BOX_TEXT = "sprigcast-box"


def box_of(image) -> tuple[int, int] | None:
    """The box (width, height in units) a canvas() picture was painted for, or None (painted some other way)."""
    try:
        w, h = (int(v) for v in str(image.text(BOX_TEXT) or "").split("x"))
    except (AttributeError, TypeError, ValueError):
        return None
    return (w, h) if w > 0 and h > 0 else None


def canvas(width: int, height: int, detail: float = 1.0):
    """A see-through picture for a card of width x height box units, drawn `detail` pixels per unit (a sharp
    source's Source.detail), and a QPainter on it scaled so the card is drawn in box units at any detail:
    text and shapes are drawn as outlines at the real size, so they stay crisp. Returns (image, painter);
    end the painter before handing the image on."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter

    brand_fonts()  # once: Nunito ready for any card's text
    k = detail if detail > 0 else 1.0
    image = QImage(max(1, round(width * k)), max(1, round(height * k)), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    image.setText(BOX_TEXT, f"{round(width)}x{round(height)}")  # its box in units: Aside.box (the pixels are box x detail)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if k != 1.0:
        p.scale(image.width() / width, image.height() / height)
    return image, p


class Frame:
    """Turns painted QImages into frames for the GPU, keeping each one alive until the next."""

    # QImage's ARGB32 is B, G, R, A in memory on Windows and Linux PCs; "p": colours already multiplied
    # by alpha, the way QPainter paints. Converting to straight alpha cost a full copy of every frame.
    channel_order = "pBGRA"

    def __init__(self):
        self._held = None

    def __call__(self, image) -> np.ndarray:
        from PySide6.QtGui import QImage

        if image.format() != QImage.Format.Format_ARGB32_Premultiplied:
            image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        w, h = image.width(), image.height()
        # The array is a view of the image, and keeps it alive itself: a picture the render thread holds back
        # (the native engine draws, Python's compositor gets it later) outlives the next one painted. Kept only
        # here before, a held-back Stream timer read freed memory in glBufferData (PC run 2026-11-18, 18:37).
        rows = np.frombuffer(_Kept(image), dtype=np.uint8).reshape(h, image.bytesPerLine())[:, : w * 4]
        self._held = image
        return rows.reshape(h, w, 4)

    def release(self) -> None:
        self._held = None


DRAW_ASIDE = True  # clock cards are painted on the pictures lane (core/workers.py); tests turn it off


class Aside:
    """A card painted on the pictures lane, not on the render thread: picture(key, paint, *args) gives the newest
    finished frame (or None: nothing new). The card on screen stays as it is until the new one lands, a frame or
    two later. Painting a Stream timer or Local time card took 15-27 ms of the PC's render thread each second it
    changed, and on every bloom switch that brought one back (2026-11-18 heavy run, "waking frame")."""

    def __init__(self, frame: Frame):
        self._frame = frame
        self._job = None  # (key, Future) being painted
        self._shown = None  # key of the last frame handed over (or being painted)
        self.landed = None  # key of the last frame handed over: what's on screen from the next tick
        # The box (units) of the last frame handed over. Its pixels are the box x the detail it was painted at, so a
        # card's size is this, never the frame's shape: taking the shape made a card shown big or in a sprig grow
        # by its detail and squash (user 2026-12-07: "when moving a sprig ... the countdown changes size").
        self.box: tuple[int, int] | None = None

    def forget(self) -> None:
        """Paint it again next time, even if the key is the same (a new look)."""
        self._shown = None

    def drop(self) -> None:
        """Something else is on the card now (a clear frame): a painting still running is never handed over."""
        self._job = None
        self._shown = None

    def picture(self, key, paint, *args) -> np.ndarray | None:
        """(`paint` may also give a core/drawn.Drawn: it's handed over as it is.)"""
        job = self._job
        if job is not None:
            if not job[1].done():
                return None  # the one being painted lands first; a newer key is painted after it
            self._job = None
            frame, self.box = job[1].result()  # its error (a plugin's paint) is the source's, as when painted here
            self.landed = job[0]
            if key != job[0]:
                self._start(key, paint, args)
            return frame
        if key == self._shown:
            return None
        if not DRAW_ASIDE:
            self._shown = key
            frame, self.box = self._paint(paint, args)
            self.landed = key
            return frame
        self._start(key, paint, args)
        return None

    def _start(self, key, paint, args) -> None:
        from sprigcast.core import workers

        self._shown = key
        self._job = (key, workers.picture(lambda: self._paint(paint, args), name="card painting"))

    def _paint(self, paint, args):
        image = paint(*args)
        if hasattr(image, "places"):  # a list of pictures for the engine (core/drawn.py): nothing to turn into a frame
            return image, (image.width, image.height)
        return self._frame(image), box_of(image)

    def width(self, frame: np.ndarray) -> int:
        """The width in units of `frame`, just handed over by picture(): its box, not its pixels."""
        return self.box[0] if self.box else int(frame.shape[1])

    def detail(self, frame: np.ndarray) -> float:
        """Pixels per unit of `frame`, just handed over by picture()."""
        return frame.shape[1] / self.box[0] if self.box else 1.0


class _Kept:
    """A QImage's bytes for NumPy, keeping the image alive as long as an array of them is (Python 3.12's buffer
    protocol: NumPy holds this object, not only a pointer)."""

    __slots__ = ("image",)

    def __init__(self, image):
        self.image = image

    def __buffer__(self, flags: int) -> memoryview:
        return memoryview(self.image.constBits())


class Clear(np.ndarray):
    """A picture with nothing in it: a plugin with nothing to show right now (no break due, no song playing). The
    engine notes it (Source.idle), so Build can show the leaf's sample where it sits; viewers see nothing."""


def clear_frame(w: int, h: int) -> np.ndarray:
    return np.zeros((h, w, 4), dtype=np.uint8).view(Clear)
