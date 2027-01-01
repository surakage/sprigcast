"""Sponsors: your sponsor banners in a corner, one after another, every one the same size.

Add Sponsors (+ → Plugins → Sponsors): it gets a sprig of its own in the bottom right corner of your bloom. Put each
sponsor's banner (a picture: PNG, JPG, WebP...) in one folder and pick the folder.

Every banner is fitted into the same box (Width x Height, 900 x 240 to start) without stretching: a banner of
another shape sits in the middle with see-through edges, so the box never jumps about between sponsors. Each shows
for Seconds (8 to start), then fades (or slides, or cuts) to the next. Shuffle mixes the order. Show every: 0 keeps
it going; any other number of minutes shows each sponsor once, then rests that long before going round again, so
viewers don't tune it out.

Light: only the banner on screen and the next one are made (on a worker thread, never the render thread), nothing is
drawn while a banner holds, and the fade is a third of a second of blending two small pictures. Off screen it does
nothing.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.core.source import Source, register

PLUGIN = {"id": "sponsors", "name": "Sponsors", "version": 73, "adds": "Source",
          "works_with": "Your sponsors' banners",
          "about": "Your sponsor banners in a corner, one after another, all the same size, with a soft fade.",
          "new": "Pick a size by name. "
                 "Before: it was a width and a height in px."}

log = logging.getLogger(__name__)

KIND = "sponsors"
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
FADE_S = 0.35
TRANSITIONS = (("fade", "Fade"), ("slide", "Slide"), ("cut", "Cut"))


def banners_in(folder: str) -> list[Path]:
    """The pictures in the folder, by name; none if it can't be read."""
    if not str(folder or "").strip():  # no folder picked: Path("") is the working folder, whose pictures aren't yours
        return []
    try:
        files = [p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in PICTURES]
    except OSError:
        return []
    return sorted(files, key=lambda p: p.name.lower())


def fitted(path: Path, box: tuple[int, int]) -> np.ndarray | None:
    """The banner scaled to fit the box (never stretched), centred on a see-through box of exactly that size, RGBA.
    Runs on a worker thread (Pillow lets go of Python's lock while it decodes and scales)."""
    bw, bh = max(1, int(box[0])), max(1, int(box[1]))
    try:
        from PIL import Image, ImageOps

        with Image.open(path) as img:
            img.draft("RGB", (bw, bh))
            img = ImageOps.exif_transpose(img).convert("RGBA")
            scale = min(bw / img.width, bh / img.height)
            size = max(1, round(img.width * scale)), max(1, round(img.height * scale))
            if size != img.size:
                img = img.resize(size, Image.Resampling.LANCZOS)
            out = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            out.paste(img, ((bw - size[0]) // 2, (bh - size[1]) // 2))
            return np.asarray(out, dtype=np.uint8).copy()
    except Exception:  # noqa: BLE001
        log.info("sponsors: couldn't read %s", path.name)
        return None


def ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def blend(a: np.ndarray, b: np.ndarray, t: float, how: str) -> np.ndarray:
    """The picture `t` of the way (0-1) from banner a to banner b."""
    t = ease(t)
    if how == "slide":
        w = a.shape[1]
        shift = int(round(w * t))
        out = np.zeros_like(a)
        out[:, : w - shift] = a[:, shift:]
        out[:, w - shift:] = b[:, : shift]
        return out
    return (a.astype(np.float32) * (1.0 - t) + b.astype(np.float32) * t).astype(np.uint8)


@register(KIND)
class SponsorsSource(Source):
    label = "Sponsors"
    defaults = {"folder": "", "seconds": 8.0, "transition": "fade", "shuffle": False, "every_minutes": 0,
                "width": 900, "height": 240}
    choices = {"transition": TRANSITIONS}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Banners", ("folder", "seconds", "every_minutes", "transition", "shuffle")),
        ("Size", ("width", "height")),
    )
    units = {"seconds": "s", "every_minutes": "min"}
    ranges = {"seconds": (1.0, 60.0, 0.5, "s")}  # (user 2026-12-24) decimal sliders
    # (user 2026-12-22 "with this style") the step page
    # (user 2026-12-27 "Looks good" on Petal's plugins11) Quick Start holds what you set first; the rest is under More
    number_only = ("seconds",)
    size_picks = {"width": ("height", "Banner Size", (("Small", 600, 160), ("Medium", 900, 240),
                                                      ("Large", 1200, 320), ("Square", 480, 480)))}
    steps = (("Quick Start", ("folder", "seconds", "transition", "width", "height", "shuffle", "every_minutes")),)
    labels = {"folder": "Banner Folder", "seconds": "Each Banner For", "every_minutes": "Rest For"}
    off_at_zero = {"every_minutes": ("Rest Between Rounds", 5)}
    sleeps = True
    keeps_picture = True  # back on screen it shows the banner it had and goes on from there
    own_sprig = (900, 240)
    own_sprig_corner = "bottom_right"
    own_sprig_height = 0.16

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """The pop-up's Preview: the folder's first banner in the box (premultiplied RGBA), or a dashed "Your
        banner here" box the size banners get when no folder is picked yet. Nothing starts."""
        w = max(16, min(3840, int(settings.get("width", 900) or 900)))
        h = max(16, min(2160, int(settings.get("height", 240) or 240)))
        banners = banners_in(str(settings.get("folder", "") or ""))
        if banners:
            made = fitted(banners[0], (w, h))
            if made is not None:
                alpha = made[..., 3:4].astype(np.uint16)
                made[..., :3] = (made[..., :3].astype(np.uint16) * alpha // 255).astype(np.uint8)
                return made
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

        image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = max(2.0, h / 60)
        box = QRectF(edge, edge, w - 2 * edge, h - 2 * edge)
        p.setBrush(QColor(21, 28, 25, 200))
        p.setPen(QPen(QColor("#4fd88f"), edge, Qt.PenStyle.DashLine))
        p.drawRoundedRect(box, h / 10, h / 10)
        font = QFont("Nunito")
        font.setPixelSize(max(10, int(h * 0.2)))
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor("#f2f7f3"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, "Your banner here")
        p.end()
        return image

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._lock = threading.Lock()
        self._ready: dict[tuple, np.ndarray | None] = {}
        self._making: set[tuple] = set()
        self._order: list[Path] = []
        self._index = -1
        self._shown: np.ndarray | None = None  # the banner on screen
        self._from: np.ndarray | None = None  # the one it's changing from, during a fade
        self._change_at = 0.0
        self._fade_at = 0.0
        self._rest_until = 0.0
        self._resting = False
        self._dirty = True
        self._load()

    def _box(self) -> tuple[int, int]:
        w = int(self.settings.get("width", 900) or 900)
        h = int(self.settings.get("height", 240) or 240)
        return max(16, min(3840, w)), max(16, min(2160, h))

    @property
    def size(self) -> tuple[int, int]:
        return self._box()

    def _load(self) -> None:
        self._order = banners_in(str(self.settings.get("folder", "")))
        if self.settings.get("shuffle"):
            random.shuffle(self._order)
        self._index = -1
        self._shown = self._from = None
        self._change_at = 0.0
        self._resting = False
        self._dirty = True
        with self._lock:
            self._ready.clear()
        self.status = "ok" if self._order else ("Pick the folder with your banners" if not self.settings.get("folder")
                                                else "No pictures in that folder")

    def update(self, settings: dict[str, Any]) -> None:
        changed = any(settings.get(k) != self.settings.get(k) for k in ("folder", "shuffle", "width", "height"))
        super().update(settings)
        if changed:
            self._load()

    def wake(self) -> None:
        pass

    def _clear(self) -> np.ndarray:
        w, h = self._box()
        return np.zeros((h, w, 4), dtype=np.uint8)

    def video_frame(self) -> np.ndarray | None:
        now = time.monotonic()
        if not self._order:
            if self._dirty:
                self._dirty = False
                return self._clear()
            return None
        box = self._box()
        if self._resting:  # shown each once: rest, see-through, until it's time to go round again
            if now < self._rest_until:
                return None
            self._resting = False
            self._index = -1
            self._shown = None
        if self._from is not None:  # changing banners
            t = (now - self._fade_at) / FADE_S
            if t >= 1.0:
                self._from = None
                return self._shown
            return blend(self._from, self._shown, t, str(self.settings.get("transition", "fade")))
        if self._index >= 0 and now < self._change_at:
            return None
        nxt = (self._index + 1) % len(self._order)
        every = float(self.settings.get("every_minutes", 0) or 0)
        if self._index >= 0 and nxt == 0 and every > 0:  # went round once: rest
            self._resting = True
            self._rest_until = now + every * 60
            self._from, self._shown = self._shown, self._clear()
            self._fade_at = now
            return self._fade_out()
        picture = self._take((self._order[nxt], box))
        if picture is None:
            return None  # being made: the banner on screen stays a moment longer
        if nxt == 0 and self._index >= 0 and self.settings.get("shuffle") and len(self._order) > 1:
            random.shuffle(self._order)
        self._index = nxt
        self._change_at = now + max(1.0, float(self.settings.get("seconds", 8.0) or 8.0))
        if len(self._order) > 1:
            self._make((self._order[(nxt + 1) % len(self._order)], box))
        before, self._shown = self._shown, picture
        if before is None or before.shape != picture.shape or self.settings.get("transition") == "cut":
            return picture
        self._from, self._fade_at = before, now
        return before

    def _fade_out(self) -> np.ndarray:
        return self._from if self._from is not None else self._clear()

    def _take(self, want: tuple) -> np.ndarray | None:
        with self._lock:
            if want in self._ready:
                picture = self._ready.pop(want)
                if picture is None:
                    self.status = f"Can't read {want[0].name}"
                    return self._clear()
                self.status = "ok"
                return picture
        self._make(want)
        return None

    def _make(self, want: tuple) -> None:
        with self._lock:
            if want in self._making or want in self._ready:
                return
            self._making.add(want)
            if len(self._ready) > 2:  # only the next one or two are kept
                self._ready.clear()

        def run() -> None:
            picture = fitted(*want)
            with self._lock:
                self._making.discard(want)
                self._ready[want] = picture

        from sprigcast.core import workers

        workers.picture(run, name="sponsors-next")
