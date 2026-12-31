"""Cover Art: the box art of the category (game) you're streaming in, kept up to date by itself.

Add Cover Art (+ → Plugins → Cover Art): it gets a sprig of its own at the bottom right of your bloom, and you can
move and resize it like any Leaf. It reads your category from Twitch (or Kick: Category from) with the sign-in
SprigCast already has for Stream details, about once a minute and only while a Cover Art Leaf is in your garden, so
a change in Stream details (or on the platform's own site) shows by itself. The art sits in a rounded frame you can
recolour or turn off (Border). With no category, or no art for it, it hides.

The art is fetched once per category from the platform's own image servers and kept in SprigCast's Cover Art folder.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.core import moments, painted
from sprigcast.core.source import Source, register
from sprigcast.core.style import qcolor

log = logging.getLogger(__name__)

PLUGIN = {"id": "cover_art", "name": "Cover Art", "version": 73, "adds": "Source",
          "platforms": ("twitch", "kick"),
          "works_with": "Twitch or Kick category",
          "needs": ("The internet, to fetch the category's cover",),
          "about": "The box art of the game you're streaming in, from Twitch or Kick, kept up to date by itself.",
          "new": "A see-through border keeps its color. Before: it turned into another color."}

KIND = "cover_art"
W, H = 285, 380  # 3:4, as Twitch and Kick give it
LOOK_EVERY_MS = 5000
READ_EVERY_S = 60.0
TIMEOUT = 15
MOST_BYTES = 3 * 1024 * 1024
KEEP = 60
FROM = (("twitch", "Twitch"), ("kick", "Kick"))
HOSTS = (".jtvnw.net", ".twitch.tv", ".kick.com", ".kick.cloud", ".cloudfront.net")


def allowed(url: str) -> bool:
    """Only the platforms' own image servers, over https."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h[1:] or host.endswith(h) for h in HOSTS)


def _read_category(where: str) -> tuple[str, str, str]:
    """(category key, name, art address), from the category every plugin shares (sprigcast/channel_info.py: one
    read a minute for Cover Art, Playing Now and the chat bot together)."""
    from sprigcast import channel_info

    found = channel_info.category(where)
    if not found.key:
        return "", "", ""
    return found.key, found.name, found.art_url.replace("{width}", str(W)).replace("{height}", str(H))


READERS = {"twitch": lambda: _read_category("twitch"), "kick": lambda: _read_category("kick")}


def art_dir() -> Path:
    try:
        from PySide6.QtCore import QStandardPaths

        base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))
    except Exception:  # noqa: BLE001
        base = Path.home() / ".sprigcast"
    return base / "Cover Art"


def fetch(key: str, url: str) -> str:
    """The art kept for this category (fetched now if it isn't yet), or ""."""
    if not key or not allowed(url):
        return ""
    folder = art_dir()
    path = folder / f"{key}.img"
    if path.exists() and path.stat().st_size > 0:
        path.touch()
        return str(path)
    folder.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url), timeout=TIMEOUT) as response:
        body = response.read(MOST_BYTES + 1)
    if not body or len(body) > MOST_BYTES:
        return ""
    part = path.with_suffix(".part")
    part.write_bytes(body)
    part.replace(path)
    tidy(folder)
    return str(path)


def tidy(folder: Path) -> None:
    """Keep the KEEP pictures used most recently."""
    try:
        files = sorted(folder.glob("*.img"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for f in files[KEEP:]:
        try:
            f.unlink()
        except OSError:
            pass


class Cover:
    def __init__(self):
        self.lock = threading.Lock()
        self.name = ""
        self.path = ""
        self.where = ""
        self.read_at = -1e9
        self.busy = False

    def want(self, where: str) -> None:
        with self.lock:
            if where != self.where:
                self.where, self.name, self.path, self.read_at = where, "", "", -1e9
            if self.busy or time.monotonic() - self.read_at < READ_EVERY_S:
                return
            self.busy = True
        threading.Thread(target=self._read, args=(where,), name="cover-art", daemon=True).start()

    def _read(self, where: str) -> None:
        name, path = "", ""
        try:
            key, name, url = READERS.get(where, READERS["twitch"])()
            path = fetch(key, url)
        except Exception as exc:  # noqa: BLE001 (signed out, offline: the art hides, tried again later)
            log.info("cover art: couldn't read the category's art: %s", type(exc).__name__)
        with self.lock:
            if where == self.where:
                self.name, self.path = name.strip()[:80], path
            self.read_at, self.busy = time.monotonic(), False


COVER = Cover()


def look_now(api) -> None:
    if api is None:
        return
    found = [s for s in api.col.sources if s.kind == KIND]
    if found:
        COVER.want(str(found[0].settings.get("follow", "twitch")))


def _window_api():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else []:
        if isinstance(getattr(type(widget), "api", None), property) and getattr(widget, "control", None) is not None:
            try:
                return widget.api
            except Exception:
                return None
    return None


def _make_timer():
    from PySide6.QtCore import QTimer

    timer = QTimer()
    timer.setInterval(LOOK_EVERY_MS)
    timer.timeout.connect(lambda: look_now(_window_api()))
    timer.start()
    return timer


_TIMER = None
try:
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _TIMER = _make_timer()
except Exception:  # pragma: no cover
    log.debug("cover art: no timer", exc_info=True)


def paint_art(path: str, settings: dict[str, Any], detail: float = 1.0):
    """The art filling a rounded W x H frame, with a border in its colour (Border off: none)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainterPath, QPen

    image, p = painted.canvas(W, H, detail)
    try:
        edge = _number(settings, "border_width", 6, 0, 30) if settings.get("border", True) else 0.0
        radius = _number(settings, "corner_radius", 14, 0, 60)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(edge / 2, edge / 2, W - edge, H - edge), radius, radius)
        art = QImage(path)
        if not art.isNull():
            p.save()
            p.setClipPath(shape)
            k = max(W / art.width(), H / art.height())  # fill it, cropped, never stretched
            w, h = art.width() * k, art.height() * k
            p.drawImage(QRectF((W - w) / 2, (H - h) / 2, w, h), art)
            p.restore()
        if edge > 0:
            colour = qcolor(str(settings.get("border_color") or "#a970ff"))
            p.setPen(QPen(colour if colour.isValid() else QColor("#a970ff"), edge))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape)
    finally:
        p.end()
    return image


def _number(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value)) if value == value else default


@register(KIND)
class CoverArtSource(Source):
    label = "Cover Art"
    defaults = {"follow": "twitch", "border": True, "border_color": "#a970ff", "border_width": 6,
                "corner_radius": 14}
    choices = {"follow": FROM}
    ranges = {"border_width": (0, 30, 1, " px"), "corner_radius": (0, 60, 1, " px")}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (("Cover Art", ("follow",)), ("Border", ("border_width", "border_color", "corner_radius")))
    card_switches = {"Border": "border"}
    # (user 2026-12-22, Petal's step pages) numbered steps
    # (user 2026-12-27 "Looks good" on Petal's plugins11) Quick Start holds what you set first; the rest is under More
    steps = (("Quick Start", ("follow",)),
             ("Pick a Look", ("border", "border_width", "border_color", "corner_radius")))
    labels = {"follow": "Category From", "border_width": "Border Width", "border_color": "Border Color",
              "corner_radius": "Corners"}
    shows_when = {"border_width": ("border", (True,)), "border_color": ("border", (True,))}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "bottom_right"
    own_sprig_height = 0.3
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """A stand-in cover in these settings' border (the pop-up's Preview)."""
        from sprigcast.community import sample_art

        return paint_art(sample_art("pumpkit"), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden = False
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden = False
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings, path = self.settings, COVER.path
        if not path:
            if self._hidden:
                return None
            self._hidden = True
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(W, H)
        self._hidden = False
        key = (path, settings.get("border"), settings.get("border_color"), settings.get("border_width"),
               settings.get("corner_radius"), self.detail)
        return self._card.picture(key, paint_art, path, dict(settings), self.detail)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _moment(settings, moment, _gone, detail, _size):
    from sprigcast.community import sample_art

    return paint_art(sample_art("moplet" if moment == "next" else "pumpkit"), settings, detail)


moments.add(CoverArtSource, (("game", "Game Picked"), ("next", "Another Game")), _moment)
