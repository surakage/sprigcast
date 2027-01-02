"""A widget that shows one canvas and lets you edit the active scene's items with the mouse.

- Click an item to select it; drag to move or resize it (both snap; options in the right-click menu → Snapping).
- Drag a corner handle to scale; hold Alt while dragging a handle to crop instead (or turn on Crop in the quick bar).
- The picked leaf gets a quick bar (app/quick_bar.py): Fit, Fill, Center, Align, Lock and Crop.
- Arrow keys nudge the selected item by 1 px, or 10 px with Shift.
- Double-click a part to edit it in place: the show stays on screen, dimmed around the part, and the
  mouse edits the part's own items. Double-click outside it or press Esc to finish.
"""

from __future__ import annotations

import math
import os
import sys
import weakref
from typing import ClassVar

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import QSizePolicy, QWidget

from sprigcast.app import leaf_border, safe_zones, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.terms import PART, a
from sprigcast.core import edit
from sprigcast.core.scene import Scene, SceneItem
from sprigcast.core.lang import tr, tt

HANDLE_PX = 10  # a corner dot, green edge included (user 2026-12-22: the squares looked clunky)
SIDE_PX = (16, 6)  # a side's pill: along the line, across it
PIN_PX = 9  # the turning point's ring
HIT_PX = 10  # how near a handle a press grabs it, screen pixels (more than is drawn: small to see, easy to grab)
ZOOM_MIN, ZOOM_MAX = 0.25, 8.0  # Build canvas zoom, 1 = fits
SNAP_PX = 10  # default snap distance on screen
# The old way (smoothed previews, a 1x checker tile) for comparison: main_window.sharp_screen_cap reads it too.
SMOOTH_UP = bool(os.environ.get("SPRIGCAST_PREVIEW_SMOOTH_UP"))


def snap_settings() -> dict:
    """Snapping options from Build's right-click → Snapping (QSettings "editing/..."), with OBS-like defaults."""
    from PySide6.QtCore import QSettings

    q = QSettings()
    return {
        "enabled": q.value("editing/snap", True, type=bool),
        "distance": q.value("editing/snap_distance", float(SNAP_PX), type=float),
        "edges": q.value("editing/snap_edges", True, type=bool),
        "sources": q.value("editing/snap_sources", True, type=bool),
        "center": q.value("editing/snap_center", True, type=bool),
        "thirds": q.value("editing/snap_thirds", False, type=bool),
        # (Petal README 13 cv=drag, user OK 12-22) a margin in from each edge: off unless picked, so snapping is
        # as it always was until then
        "margin": q.value("editing/snap_margin", False, type=bool),
    }


MARGIN_BLUE = "#7fb8ff"  # the margin lines and their chips: drawn on the canvas picture, so one colour in both modes
MARGIN_OF_1080 = 48  # Keep Away From Edges: 48 px on a 1080 canvas, the same share on any other


def edge_margin(width: float, height: float) -> float:
    return round(min(width, height) * MARGIN_OF_1080 / 1080)
# (Petal, user 2026-12-29) the frame, its pin and the guides lie on the canvas picture, which is dark in both themes: the
# dark theme's bright green always (a light theme's deep green nearly vanished on it)
ACCENT = QColor(theme.palette("slothbloom", theme.colors_in_use)["ACCENT"])
NUDGE_PILL_S = 1.2  # the X/Y pill stays this long after an arrow-key nudge


_NATIVE_GESTURE = QEvent.Type.NativeGesture



_memcmp = None


def _compare():
    """libc's memcmp, or False when it can't be had (then every frame repaints, as before)."""
    global _memcmp
    if _memcmp is None:
        try:
            import ctypes

            lib = ctypes.cdll.msvcrt if sys.platform == "win32" else ctypes.CDLL(None)
            _memcmp = lib.memcmp
            _memcmp.restype = ctypes.c_int
            _memcmp.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t)
        except (OSError, AttributeError):
            _memcmp = False
    return _memcmp


def same_picture(shown: QImage | None, shown_bytes, data, width: int, height: int, fmt) -> bool:
    """True when `data` is the very picture already shown (same size, format and pixels): an idle canvas hands the
    preview the same picture 15-30 times a second, and each one was copied and repainted (U2, quiet when idle).
    A C compare: ~0.1-0.4 ms for a preview-sized picture, stopping at the first pixel that differs.
    SPRIGCAST_REPAINT_EVERY_FRAME=1 turns it off."""
    if shown is None or shown.isNull() or os.environ.get("SPRIGCAST_REPAINT_EVERY_FRAME", "0") not in ("", "0"):
        return False
    if shown.width() != width or shown.height() != height or shown.format() != fmt:
        return False
    size = width * height * 4
    if isinstance(data, bytes) and isinstance(shown_bytes, bytes):
        return len(data) == len(shown_bytes) == size and data == shown_bytes
    memcmp = _compare()
    if not memcmp or shown_bytes is not None or shown.bytesPerLine() != width * 4:
        return False  # (shown over someone's bytes: its bits() would copy them first)
    try:
        import ctypes

        view = memoryview(data).cast("B")
        if view.readonly or view.nbytes < size:
            return False  # (no pointer to read-only memory without a copy: repaint as before)
        theirs = (ctypes.c_char * size).from_buffer(view)
        mine = (ctypes.c_char * size).from_buffer(shown.bits())  # this preview's own picture (kept_copy)
        return memcmp(mine, theirs, size) == 0
    except (TypeError, ValueError, BufferError):
        return False


def kept_copy(kept: QImage | None, data, width: int, height: int, fmt) -> QImage:
    """data (width x height, 4 bytes a pixel) copied into kept when it has that size and format, else into a new
    picture. A new picture for every frame was a fresh block of memory each time: on Windows one that size comes
    and goes from the system, every page of it faulted in anew (E2-7110 PC in Build, 30-36k page faults a second)."""
    size = width * height * 4
    if (kept is None or kept.isNull() or kept.width() != width or kept.height() != height
            or kept.format() != fmt or kept.bytesPerLine() != width * 4):
        return QImage(data, width, height, width * 4, fmt).copy()
    kept.setDevicePixelRatio(1.0)
    bits = kept.bits()  # (also detaches it from a copy Qt may still hold for a paint)
    bits[:size] = memoryview(data).cast("B")[:size]
    return kept


def ready_picture(kept: QImage | None, data, width: int, height: int):
    """`data` (RGBA) in the form Qt copies straight to the window, kept in one picture: (picture, the box of pixels
    that changed or None, whether nothing in it is see-through). None without the engine's library, and with
    SPRIGCAST_OLD_PREVIEW_PAINT=1: then the preview shows the RGBA picture as before, which Qt converts and blends
    pixel by pixel on several threads at every paint (about 40% of a core on the 2018 MacBook Pro with nothing live,
    0.7 test build 5, 2026-12-26)."""
    if os.environ.get("SPRIGCAST_OLD_PREVIEW_PAINT", "0") not in ("", "0"):
        return None
    from sprigcast import sprigcore

    fresh = kept is None or kept.isNull() or kept.width() != width or kept.height() != height or kept.depth() != 32
    if fresh:
        kept = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    if kept.isNull() or kept.bytesPerLine() != width * 4:
        return None
    try:
        got = sprigcore.preview_keep(data, kept.bits(), width, height)
    except (TypeError, ValueError, BufferError):
        return None
    if got is None:
        return None
    box, solid = got
    # Nothing see-through: a plain copy, and no checkerboard under it
    form = QImage.Format.Format_RGB32 if solid else QImage.Format.Format_ARGB32_Premultiplied
    if kept.format() != form:
        kept.reinterpretAsFormat(form)
        fresh = True
    return kept, ((0, 0, width, height) if fresh else box), solid


class _Pinch(QObject):
    """A touchpad pinch on an editable preview zooms it at the fingers (see Preview.editable)."""

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        # (`is`: enum members are singletons, and == went through Python's enum code for every event)
        if event.type() is _NATIVE_GESTURE and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            watched.zoom_at(1 + event.value(), event.position())
            return True
        return False


OVERFLOW_KEY = "preview/show_overflow"  # Settings → Preview: "Show what's outside the canvas" (bool, off by default)


KEEP_SIZE_KEY = "editing/keep_original_size"  # Settings › Building: new cameras and captures keep their own size


def keep_original_size_setting() -> bool:
    """(user 2026-12-25) Off: a new camera, capture or screen comes in as big as fits the canvas. On: at the size it's
    read (still shrunk to fit a smaller canvas, never blown up)."""
    from PySide6.QtCore import QSettings

    return str(QSettings().value(KEEP_SIZE_KEY, False)).lower() in ("true", "1")


def show_overflow_setting() -> bool:
    from PySide6.QtCore import QSettings

    return str(QSettings().value(OVERFLOW_KEY, False)).lower() in ("true", "1")


SAMPLES_KEY = "preview/show_samples"  # Settings → Preview: "Plugin samples" (bool, on by default)


def show_samples_setting() -> bool:
    """Build draws a sample where each idle plugin sits. Off (user 2026-12-06 "so it does not actively take up
    space"): only the picked one's sample shows; the others show only when they really pop up."""
    from PySide6.QtCore import QSettings

    return str(QSettings().value(SAMPLES_KEY, True)).lower() in ("true", "1")


_OPEN: weakref.WeakSet = weakref.WeakSet()  # every Preview made, gone with it


def set_show_samples(on: bool) -> None:
    """Remember it and redraw every canvas open now."""
    import shiboken6
    from PySide6.QtCore import QSettings

    QSettings().setValue(SAMPLES_KEY, bool(on))
    # Its own list, not QApplication.allWidgets(): walking every widget made Python wrappers for ones being torn
    # down and crashed (CI segfault in test_updates.py, 2026-12-19); this is also lighter
    for widget in list(_OPEN):
        if not shiboken6.isValid(widget):
            continue
        try:
            if widget.show_samples != bool(on):
                widget.show_samples = bool(on)
                widget.update()
        except RuntimeError:  # deleted under us
            continue


class Preview(QWidget):
    # canvas id, item index (-1 = nothing selected)
    selected = Signal(str, int)
    # canvas id, finished: False while dragging, True when the edit is done (save then)
    edited = Signal(str, bool)
    # canvas id, item index: double-click on an item (a part opens in place), or -1 outside / Esc
    opened = Signal(str, int)
    # canvas id, item index (-1 = empty canvas), where on screen: right-click asks for a menu there
    menu_requested = Signal(str, int, QPoint)
    # canvas id: the small "twin" of the other shape in Build was clicked (swap to editing it)
    swap_requested = Signal(str)
    # canvas id, source id, new width, new height: a leaf that lays itself out again (Chat) was resized by a handle
    reflowed = Signal(str, str, int, int)
    back_requested = Signal()  # Esc with nothing open inside: the sprig editor goes back to its bloom
    # A sprig dragged in from the library: canvas id, part id.
    sprig_dropped = Signal(str, str)
    zoom_changed = Signal()  # the zoom or the widget's size changed (Build's top-bar % follows it)
    # canvas id, what: the leaf quick bar was clicked: "fit", "fill", "center", "lock" or "align:<side>"
    quick_action = Signal(str, str)
    hint_clicked = Signal(str)  # the empty card's button (Start From Horizontal): this canvas's id

    def __init__(self, canvas_id: str, title: str, aspect: tuple[int, int], parent: QWidget | None = None):
        super().__init__(parent)
        _OPEN.add(self)
        self.canvas_id = canvas_id
        self.title = title
        self.subtitle = ""
        self.show_title = True  # Build's big canvas hides it: the bloom's name is already above the card
        self.aspect = aspect
        self.scene: Scene | None = None
        self.sizes: dict[str, tuple[int, int]] = {}
        self.statuses: dict[str, str] = {}  # source id -> status, from the engine (empty pages get a placeholder)
        # source id -> (its sample picture or None, its name): plugins with nothing to show now ("idle"), drawn
        # where they sit in Build only, so they can be seen, moved and sized (user 2026-12-05). Viewers see nothing.
        self.samples: dict[str, tuple] = {}
        self.idle_ids: frozenset[str] = frozenset()  # plugins with nothing to show now, whatever their status says
        # sprig placement source id -> the idle plugin leaves inside that sprig (its layout for this canvas): a plugin
        # in its own sprig (scene.own_sprig) sits on the bloom as a sprig, so its sample is drawn through the sprig's
        # place (user 2026-12-06: most plugins showed nothing on the canvas).
        self.sprig_insides: dict[str, list] = {}
        # source id -> the solid part of its picture (left, top, right, bottom), for the border (leaf_border.py)
        self.inks: dict[str, tuple] = {}
        # (x, y, w, h) of this sprig that shows on its canvas when its bloom crops it: dragged leaves snap to its edges
        self.shown_area: tuple[float, float, float, float] | None = None
        self.paused = False  # Preview while live: Off (the main window sets it; nothing is copied back meanwhile)
        self.selected_index: int | None = None
        self.transparent = True  # show see-through canvas areas as a checkerboard
        self.live_look = False  # Live's stage: no checkerboard frame, room for the on-air ring
        self.beside: tuple = ()  # Live's pictures side by side: all as tall as the least of them
        self.align = "center"  # Live's stage: "right"/"left" so two canvases sit together, evenly spaced
        self.ring: str | None = None
        self.zoom = 1.0  # 1 = the whole canvas fits; the wheel zooms at the mouse (Build only), Ctrl+0 fits again
        self.show_zoom_bar = True  # off where the window has its own zoom (Build's top bar)
        self.zoom_locked = False  # Build's "Fit to window, locked": the wheel and drags leave the view alone
        self.output_size = None  # Build: a callable giving the canvas's output size, for the scaling menu
        self.pan = QPointF(0, 0)  # widget pixels the zoomed canvas is shifted by (middle-drag or Space+drag)
        self._panning: QPointF | None = None
        self._space_down = False
        self.keep_aspect = True  # resizing keeps the shape; Shift while dragging does the opposite
        # (user 2026-12-08 "chat to be resize freely so it can shape to any chat border") a source id -> True for a
        # leaf that draws itself at any size (Chat): its handles shape it freely and, let go, it lays itself out
        # again at that size (its Width and Height) instead of stretching. The main window sets it.
        self.reflows = lambda _source_id: False
        self.twin = False  # Build's small view of the other shape: click to swap, never edited
        self.ghost_index: int | None = None  # on a twin: the item matching the one selected, outlined  # a colour ring round the picture, such as LIVE pink while on air
        self.editable = True  # False in Live mode: the previews only show, so a stray click can't move things
        # Editing a part in place: where its layout sits on this canvas (see set_inner).
        self.inner: tuple[float, float, float, float, float] | None = None  # x, y, scale, crop left, crop top
        self.inner_size: tuple[int, int] | None = None  # the part layout's own size
        self.inner_rect: tuple[float, float, float, float] | None = None  # visible part area, canvas pixels
        self._inner_image: QImage | None = None
        self.empty_text = "Starting Preview…"  # shown until the first frame arrives (Petal, build 16: not "renderer")
        self.hint: tuple[str, str] | None = None  # an empty bloom or sprig: a title and a line, in a card
        self.hint_button: str | None = None  # and a button on it (an empty canvas whose other canvas has leaves)
        self._hint_button_rect: QRectF | None = None
        self.safe_zones = "Off"  # see safe_zones.CHOICES; only portrait canvases draw them
        self.show_overflow = False  # Build: hatch the parts of things hanging off the canvas (OVERFLOW_KEY)
        self.edge_only: set[str] = set()  # shown samples the plugin draws itself: only their edge and chip here
        self.show_samples = show_samples_setting()  # Build: idle plugins' samples in sprigs (SAMPLES_KEY); off: the picked one
        self.live_safe_zones = "Off"  # Live keeps its own choice (off unless picked on the canvas's right-click)
        self.names: dict[str, str] = {}  # source id -> its name, for the picked leaf's label
        self.size_words = ""  # Build: the canvas's size and frame rate, in a chip in its corner
        self.part_names: dict[str, str] = {}  # placement source id -> part name, for the hover hint  # the part alone, drawn bright over the dimmed show
        self._image: QImage | None = None
        self._image_data: bytes | None = None  # what _image draws from, kept alive while it does
        self._drag: tuple[str, int | None, QPointF, SceneItem] | None = None  # mode, corner, start, item copy
        self.show_quick_bar = True  # Build: the leaf quick bar over the picked leaf (app/quick_bar.py)
        self._quick_hover: str | None = None
        self._crop_index: int | None = None  # the leaf the quick bar's Crop is on for: its handles crop
        # (U1 size check, 2026-12-09: 160 tall kept Build 46 px too tall for a 1024x768 screen once the app's own
        # font and spacing were on; its title line and the canvas still show whole at 120)
        self.setMinimumSize(160, 120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)  # sprigs dragged in from the library
        # paintEvent fills every pixel, so Qt needn't paint what's behind: without this each frame (30-60 a second)
        # also repainted the main window, the stage card and both splitters under it (6 paints a frame, 2026-12-03)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._ready = False  # _image is ready_picture's: only it may write there
        self._solid = False  # and nothing in it is see-through
        self._held = False  # the picture shown was kept but not painted yet (a pop-up was being made)
        self.same_frames = 0  # pictures skipped because nothing on the canvas changed (U2)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        # paintEvent fills the whole widget, so the cards and pages behind it needn't repaint with every frame: they
        # did, 30 times a second each, about 165 MP/s at 1080p with the window idle (Dew, build 38, 2026-12-03).
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    # Data from the main window -------------------------------------------------

    def set_frame(self, data: bytes, width: int, height: int, canvas_size: tuple[int, int] | None = None) -> None:
        """An image of the canvas; it may be smaller than the canvas (shrunk to fit on screen)."""
        if self._set_ready(data, width, height, canvas_size or (width, height)):
            return
        if self._ready:
            self._image, self._ready, self._solid = None, False, False
        fmt = QImage.Format.Format_RGBA8888_Premultiplied if self.transparent else QImage.Format.Format_RGBA8888
        if not self._held and same_picture(self._image, self._image_data, data, width, height, fmt):
            # Nothing on the canvas moved (U2, quiet when idle): no copy, no repaint. Overlays (selection, guides,
            # zoom bar) ask for their own repaint.
            self.aspect = canvas_size or (width, height)
            self.same_frames += 1
            return
        if isinstance(data, bytes):
            # bytes never change, so the image can use them in place while we hold them: no copy per frame.
            self._image_data = data
            self._image = QImage(data, width, height, width * 4, fmt)
        else:  # a reused or changing buffer: copied into the picture this preview keeps (its own, never one
            # showing someone's bytes in place: writing there would change them)
            own = self._image if self._image_data is None else None
            self._image_data = None
            self._image = kept_copy(own, data, width, height, fmt)
        self.aspect = canvas_size or (width, height)  # editing works in canvas pixels, whatever the image size
        self._held = theme.bursting()  # a pop-up being made: the next frame paints (77 ms under Hotkeys on the PC),
        if not self._held:  # even when it's the same picture (it was never painted)
            self.update()

    def _set_ready(self, data, width: int, height: int, aspect: tuple[int, int]) -> bool:
        """set_frame by ready_picture: only the part of the canvas that changed is painted again. False: not here."""
        got = ready_picture(self._image if self._ready else None, data, width, height)
        if got is None:
            return False
        shown, moved = self._ready and self._image is not None, self.aspect != aspect
        self._image, box, self._solid = got
        self._image_data, self._ready, self.aspect = None, True, aspect
        if box is None and not self._held and os.environ.get("SPRIGCAST_REPAINT_EVERY_FRAME", "0") in ("", "0"):
            self.same_frames += 1
            return True
        whole = not shown or moved or self._held or box is None or box == (0, 0, width, height)
        self._held = theme.bursting()  # as in set_frame
        if self._held:
            return True
        if whole:
            self.update()
            return True
        r = self.canvas_rect()
        kx, ky = r.width() / width, r.height() / height
        # (two picture pixels more each way: a smoothed picture's edge reaches into the next one)
        part = QRectF(r.x() + (box[0] - 2) * kx, r.y() + (box[1] - 2) * ky,
                      (box[2] - box[0] + 4) * kx, (box[3] - box[1] + 4) * ky)
        self.update(part.toAlignedRect().adjusted(-1, -1, 1, 1).intersected(self.rect()))
        return True

    def set_inner_frame(self, data: bytes, width: int, height: int) -> None:
        """The part being edited in place, rendered alone (premultiplied RGBA)."""
        if self.inner is None:
            return
        self._inner_image = QImage(data, width, height, width * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()
        self.update()

    def set_scene(self, scene: Scene | None, selected_index: int | None) -> None:
        if (scene.id if scene is not None else None) != (self.scene.id if getattr(self, "scene", None) else None):
            import time

            self.scene_since = time.monotonic()  # its frames may be the old bloom's a little longer (thumbs wait)
        self.scene = scene
        self.selected_index = selected_index
        self.update()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        """A preview that isn't showing keeps no picture (up to 8 MB); a new one arrives when it is shown."""
        self._image = self._inner_image = self._image_data = None
        super().hideEvent(event)

    def set_inner(self, placement: SceneItem | None, part_size: tuple[int, int] | None) -> None:
        """Edit a part in place: `placement` is the part's item in the show, `part_size` its layout's size.

        Mouse and keyboard then work in the part's coordinates, and set_scene() takes the part layout.
        None goes back to editing the show.
        """
        if placement is None or not part_size:
            self.inner = self.inner_size = self.inner_rect = None
            self._inner_image = None
        else:
            left, top, _r, _b = placement.crop
            px, py, pw, ph = placement.picture_rect(part_size)
            k = placement.picture_scale(part_size)[0]
            self.inner = (placement.x + px, placement.y + py, k, left, top)
            self.inner_size = part_size
            self.inner_rect = (placement.x + px, placement.y + py, pw, ph)
        self._drag = None
        self.update()

    # Coordinates -------------------------------------------------------------------

    def canvas_rect(self, snap: bool = True) -> QRectF:
        """Where the canvas is drawn inside the widget, leaving room for the title line. snap=False: the fitted
        size only, never the last picture's own (what to ask the engine for: Dew, 0.7 test build 4, the vertical
        preview flipped between 337x599 and 338x600 every 0.25 s, each picture changing the next ask)."""
        top = 24.0 if self.show_title else 4.0
        pad = self._edge_pad()
        avail_w, avail_h = float(self.width()) - 2 * pad, float(self.height()) - top - pad
        aw, ah = self.aspect
        scale = self._fit_scale() * self.zoom
        w, h = aw * scale, ah * scale
        spare = avail_w - w
        x = pad + (spare if self.align == "right" else 0.0 if self.align == "left" else spare / 2)
        # On whole screen pixels, as the picture is drawn: a border worked out from anything else was up to a pixel off
        # the leaf (user 2026-12-22 "make sure it is accurate to the pixel")
        dpr = self.devicePixelRatioF() or 1.0
        iw, ih = (self._image.width(), self._image.height()) if self._image is not None and snap else (0, 0)
        w = iw / dpr if abs(iw - w * dpr) <= 1.5 and abs(ih - h * dpr) <= 1.5 else max(1, round(w * dpr)) / dpr
        h = ih / dpr if w == iw / dpr and abs(ih - h * dpr) <= 1.5 else max(1, round(h * dpr)) / dpr
        x, y = x + self.pan.x(), top + (avail_h - h) / 2 + self.pan.y()
        return QRectF(round(x * dpr) / dpr, round(y * dpr) / dpr, w, h)

    def _fit_scale(self) -> float:
        """Screen pixels per canvas pixel when the whole canvas fits, no taller than the one beside it on Live."""
        scale = self._own_scale()
        for other in self.beside if self.live_look else ():
            if other.isVisible():
                scale = min(scale, other._own_scale() * other.aspect[1] / self.aspect[1])
        return scale

    def _own_scale(self) -> float:
        top = 24.0 if self.show_title else 4.0
        pad = self._edge_pad()
        avail_w, avail_h = float(self.width()) - 2 * pad, float(self.height()) - top - pad
        aw, ah = self.aspect
        return max(1e-6, min(avail_w / aw, avail_h / ah))

    def _edge_pad(self) -> float:
        """Room round the canvas: Live's on-air ring, or Build's selection handles, which hang half outside a leaf
        at the canvas edge (Dew's sweep 29: cut along the bottom)."""
        if self.live_look:
            return 6.0
        return HANDLE_PX / 2 + 3 if self.editable else 0.0  # the dot, its dark edge, and the border under it

    def pixel_scale(self) -> float:
        """Screen pixels per canvas pixel right now: 1.0 is the canvas at its real size (OBS's 100%)."""
        return self._fit_scale() * self.zoom

    def set_pixel_scale(self, k: float) -> None:
        """Show the canvas at `k` screen pixels per canvas pixel, centred (1.0 = real size)."""
        self.zoom = min(ZOOM_MAX, max(ZOOM_MIN, k / self._fit_scale()))
        self.pan = QPointF(0, 0)
        self.update()
        self.zoom_changed.emit()

    def zoom_at(self, factor: float, at: QPointF | None = None) -> None:
        """Zoom by `factor` keeping the canvas point under `at` (widget pixels) where it is."""
        at = at or QPointF(self.width() / 2, self.height() / 2)
        before = self.canvas_rect()
        if self.zoom_locked:
            return
        new = min(ZOOM_MAX, max(ZOOM_MIN, self.zoom * factor))
        if abs(new - 1.0) < 0.04:  # passing through "fits" snaps to it, so it's easy to land on
            new = 1.0
        if new == self.zoom:
            return
        fx = (at.x() - before.x()) / before.width()
        fy = (at.y() - before.y()) / before.height()
        self.zoom = new
        if new == 1.0:
            self.pan = QPointF(0, 0)
        else:
            after = self.canvas_rect()
            self.pan += QPointF(at.x() - (after.x() + fx * after.width()), at.y() - (after.y() + fy * after.height()))
        self.update()
        self.zoom_changed.emit()

    def fit_view(self) -> None:
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.update()
        self.zoom_changed.emit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.zoom_changed.emit()

    def _space(self) -> tuple[float, float, float]:
        """Widget x, y of the editing space's origin and widget pixels per space pixel.

        The space is the canvas, or the part's layout while a part is edited in place.
        """
        r = self.canvas_rect()
        k = r.width() / self.aspect[0]
        if self.inner is None:
            return r.x(), r.y(), k
        x, y, scale, left, top = self.inner
        return r.x() + (x - left * scale) * k, r.y() + (y - top * scale) * k, k * scale

    def _scale(self) -> float:
        return self._space()[2]

    def _bounds(self) -> tuple[int, int]:
        """Size of the editing space, for snapping to its edges."""
        return self.inner_size or self.aspect

    def to_canvas(self, p: QPointF) -> tuple[float, float]:
        """A widget point in editing-space pixels (canvas pixels, or the part's while editing in place)."""
        ox, oy, s = self._space()
        return (p.x() - ox) / s, (p.y() - oy) / s

    def to_widget(self, x: float, y: float) -> QPointF:
        ox, oy, s = self._space()
        return QPointF(ox + x * s, oy + y * s)

    def _other_rects(self, moving: SceneItem) -> list[tuple[float, float, float, float]]:
        """Screen-aligned boxes of the other visible items, for snapping to them."""
        rects = []
        for other in self.scene.items if self.scene else []:
            size = self.sizes.get(other.source)
            if other is moving or not other.visible or not size or other.rotation % 360 != 0:
                continue
            w, h = other.drawn_size(size)
            if w and h:
                rects.append((other.x, other.y, w, h))
        return rects

    def _selected_item(self) -> tuple[SceneItem, tuple[int, int]] | None:
        if self.scene is None or self.selected_index is None or self.selected_index >= len(self.scene.items):
            return None
        item = self.scene.items[self.selected_index]
        size = self.sizes.get(item.source)
        return (item, size) if size and size[0] and size[1] else None

    # Painting --------------------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        p = QPainter(self)
        rect = self.canvas_rect()
        covered = self._image is not None and not self.paused and (self._solid or not self.transparent)
        if covered:
            # The opaque canvas paints over its own area: only the margins around it are filled. Filling the whole
            # widget too was a third of the idle Mac's preview time (Bramble, build 41, 2026-12-04).
            region = QRegion(self.rect()).subtracted(QRegion(rect.toAlignedRect().adjusted(1, 1, -1, -1)))
            for part in region:
                p.fillRect(part, QColor(theme.BG))  # (0.8) the stage's well round the picture
        else:
            p.fillRect(self.rect(), QColor(theme.BG))
        p.save()
        band = 22 if self.show_title else 0  # zoomed in, the canvas stays under the title (when there is one)
        p.setClipRect(QRectF(0, band, self.width(), self.height() - band))
        # Square corners: the canvas is drawn exactly as it goes out to the stream and the recording.
        if self._image is None or self.paused:
            p.fillRect(rect, QColor("#000000"))
            p.setPen(QColor("#c9cdc4"))  # (Petal, build 16) light on the black in both themes: MUTED was 2:1 in Light
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       (tr("Preview off") if self.paused else tr(self.empty_text)))
        else:
            if self.transparent and not self._solid:
                self._paint_checker(p, rect)
            self._draw_image(p, rect)
        p.restore()
        p.setPen(QColor(theme.MUTED))
        label = f"{self.title}  ·  {self.subtitle}" if self.subtitle else self.title
        if self.zoom != 1.0 and not self._zoom_bar_shown():
            label += f"   ·   {self.pixel_scale() * 100:.0f}%  (Ctrl+0 to fit)"
        if not self.show_title:
            if self.zoom != 1.0 and not self._zoom_bar_shown():  # only the zoom, in a small chip in the corner
                text = f"{self.zoom * 100:.0f}%  ·  Ctrl+0 to fit"
                chip = QRectF(0, 0, p.fontMetrics().horizontalAdvance(text) + 20, 22)
                chip.moveTopRight(QPointF(rect.right() - 8 if rect.right() < self.width() else self.width() - 8, 8))
                p.save()
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 150))
                p.drawRoundedRect(chip, 11, 11)
                p.setPen(QColor(theme.TEXT))
                p.drawText(chip, Qt.AlignmentFlag.AlignCenter, tr(text))
                p.restore()
        elif self.live_look:  # the title starts where the canvas does, and never runs past it
            left = max(8.0, rect.x() + 2)
            label = p.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, int(max(60.0, rect.width() - 4)))
            p.drawText(int(left), 17, tr(label))
        else:
            p.drawText(8, 17, tr(label))
        if self.live_look:
            if self.ring:
                p.setPen(QPen(QColor(self.ring), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(rect.adjusted(-3, -3, 3, 3))  # square, like the canvas it frames
        self._paint_empty_pages(p)
        self._paint_hint(p, rect)
        self._paint_inner(p)
        self._paint_overflow(p, rect, band)
        self._paint_safe_zones(p)
        self._paint_size_chip(p, rect)
        self._paint_selection(p)
        self._paint_quick_bar(p)
        self._paint_zoom_bar(p)
        p.end()

    def _draw_image(self, p: QPainter, rect: QRectF) -> None:
        """The canvas picture into rect. When the picture already has the pixels rect covers on screen (the engine
        copies it at that size), it's copied as it is: smoothing it to a size a pixel off made Qt filter every pixel
        on every frame, half of an idle Mac's CPU (Bramble, build 41, 2026-12-04)."""
        image = self._image
        dpr = self.devicePixelRatioF() or 1.0
        if abs(image.width() - rect.width() * dpr) <= 1.5 and abs(image.height() - rect.height() * dpr) <= 1.5:
            image.setDevicePixelRatio(dpr)
            p.drawImage(QPointF(round(rect.x() * dpr) / dpr, round(rect.y() * dpr) / dpr), image)
            return
        image.setDevicePixelRatio(1.0)
        if (dpr >= 1.99 and abs(dpr - round(dpr)) < 0.01 and abs(image.width() - rect.width()) <= 1.0
                and abs(image.height() - rect.height()) <= 1.0 and not SMOOTH_UP):
            # One picture pixel a point on a 2x screen (main_window.sharp_screen_cap): each pixel doubled as it is,
            # not smoothed. Smoothing it up was most of the Mac's preview time with a News Ticker moving (Maple,
            # build 22, 2026-12-20).
            p.drawImage(QRectF(round(rect.x() * dpr) / dpr, round(rect.y() * dpr) / dpr,
                               image.width(), image.height()), image)
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(rect, image)

    def _zoom_bar_shown(self) -> bool:
        return self.show_zoom_bar and self.editable and not self.twin and not self.live_look and self.width() > 260

    def _zoom_bar(self) -> dict[str, QRectF]:
        """The little zoom pill in the bottom-right corner: −, the zoom (click: fit), +."""
        h, button, label = 28.0, 28.0, 60.0
        right, bottom = self.width() - 12.0, self.height() - 12.0
        left = right - (button * 2 + label)
        return {"out": QRectF(left, bottom - h, button, h), "fit": QRectF(left + button, bottom - h, label, h),
                "in": QRectF(left + button + label, bottom - h, button, h)}

    def _paint_zoom_bar(self, p: QPainter) -> None:
        if not self._zoom_bar_shown():
            return
        parts = self._zoom_bar()
        whole = parts["out"].united(parts["in"])
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(QColor(theme.PANEL))
        p.drawRoundedRect(whole, whole.height() / 2, whole.height() / 2)
        hover = getattr(self, "_zoom_hover", None)
        for key, rect in parts.items():
            if key == hover:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(theme.RAISED))
                p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 12, 12)
            text = {"out": "−", "in": "+"}.get(key, ("Fit" if self.zoom_locked else f"{self.pixel_scale() * 100:.0f}%"))
            p.setPen(QColor(theme.TEXT if key != "fit" or self.zoom != 1.0 else theme.MUTED))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr(text))
        p.restore()

    def _scaling_menu(self, at, above: bool = True) -> None:
        """Like OBS's Preview Scaling: fit (or fit and locked), the canvas's real size, its output size, zoom."""

        menu = V1Menu("", self)
        aw, ah = self.aspect
        fit = menu.addAction(tt("Fit to window"))
        fit.setCheckable(True)
        fit.setChecked(self.zoom == 1.0 and self.pan.isNull() and not self.zoom_locked)
        fit.triggered.connect(lambda: (self.set_zoom_locked(False), self.fit_view()))
        lock = menu.addAction(tt("Fit and lock"))
        lock.setCheckable(True)
        lock.setChecked(self.zoom_locked)
        lock.triggered.connect(lambda on: self.set_zoom_locked(on))
        menu.addSeparator()
        real = menu.addAction(tt("Canvas ({aw} x {ah})", aw=aw, ah=ah))
        real.triggered.connect(lambda: (self.set_zoom_locked(False), self.set_pixel_scale(1.0)))
        out = self.output_size() if callable(self.output_size) else None
        if out and tuple(out) != (aw, ah):
            action = menu.addAction(tt("Output ({value} x {value2})", value=out[0], value2=out[1]))
            action.triggered.connect(lambda: (self.set_zoom_locked(False), self.set_pixel_scale(out[0] / aw)))
        menu.addSeparator()
        menu.addAction(tt("Zoom in\tCtrl+=")).triggered.connect(lambda: (self.set_zoom_locked(False), self.zoom_at(1.25)))
        menu.addAction(tt("Zoom out\tCtrl+-")).triggered.connect(lambda: (self.set_zoom_locked(False), self.zoom_at(0.8)))
        menu.exec(at - QPoint(0, menu.sizeHint().height() + 6) if above else at)
        menu.deleteLater()  # a new menu each time: kept, each held a window handle for good
        self.zoom_changed.emit()

    def set_zoom_locked(self, on: bool, remember: bool = True) -> None:
        """Locked: fitted, and the wheel, the zoom buttons and dragging leave the view alone (user, 2026-11-20:
        the top bar's lock). remember=False when Build sets its other canvases to match."""
        self.zoom_locked = bool(on)
        if on:
            self.fit_view()
        if remember:
            from PySide6.QtCore import QSettings

            QSettings().setValue("build/zoom_locked", self.zoom_locked)
        self.update()
        self.zoom_changed.emit()

    def _zoom_bar_at(self, pos: QPointF) -> str | None:
        if not self._zoom_bar_shown():
            return None
        return next((key for key, rect in self._zoom_bar().items() if rect.contains(pos)), None)

    _mark = None  # the SprigCast S (data/mark.svg), loaded once

    @classmethod
    def _brand_mark(cls):
        if cls._mark is None:
            from sprigcast.app.main import brand_mark

            cls._mark = brand_mark()
        return cls._mark

    def _paint_hint(self, p: QPainter, rect: QRectF) -> None:
        """A friendly card in the middle of an empty bloom or sprig, instead of a bare checkerboard."""
        # a tall canvas can be narrower than the card: the card may stand over its sides (it's the editor's own note)
        room = max(rect.width(), min(self.width() - 24, 340.0) if self.hint_button else rect.width())
        if self.hint is None or self.twin or self.inner is not None or room < 220:
            return
        from sprigcast.app import icons

        title, line = self.hint
        button = self.hint_button
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        big = QFont(self.font())
        big.setPixelSize(16)
        big.setWeight(QFont.Weight.DemiBold)
        small = QFont(self.font())
        small.setPixelSize(12)
        strong = QFont(self.font())
        strong.setPixelSize(13)
        strong.setWeight(QFont.Weight.Bold)
        button_w = QFontMetrics(strong).horizontalAdvance(button) + 36 if button else 0
        width = min(room - 40, max(QFontMetrics(big).horizontalAdvance(title),
                                           QFontMetrics(small).horizontalAdvance(line), button_w) + 56)
        card = QRectF(0, 0, width, 156 if button else 112)
        card.moveCenter(rect.center())
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(QColor(theme.PANEL))
        p.drawRoundedRect(card, 20, 20)
        icons.paint_icon(p, QRectF(card.center().x() - 11, card.y() + 16, 22, 22), "sprig", theme.ACCENT)
        p.setFont(big)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(card.x() + 12, card.y() + 44, card.width() - 24, 24), Qt.AlignmentFlag.AlignCenter, tr(title))
        p.setFont(small)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(card.x() + 12, card.y() + 70, card.width() - 24, 22), Qt.AlignmentFlag.AlignCenter,
                   QFontMetrics(small).elidedText(line, Qt.TextElideMode.ElideRight, int(card.width() - 24)))
        self._hint_button_rect = None
        if button:
            pill = QRectF(0, 0, min(button_w, card.width() - 24), 32)
            pill.moveCenter(QPointF(card.center().x(), card.y() + 116))
            p.setPen(QPen(QColor(theme.shade(theme.PEARL, -0.3)), 1))
            p.setBrush(QColor(theme.PEARL))
            p.drawRoundedRect(pill, 16, 16)
            p.setFont(strong)
            p.setPen(QColor(theme.PEARL_INK))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, button)
            self._hint_button_rect = pill
        p.restore()

    def _paint_empty_pages(self, p: QPainter) -> None:
        """A browser source with no page yet: a solid card with the SprigCast S and its size, so it can be
        placed and sized before the page exists. Only here in the editor: viewers see nothing."""
        if not self.editable or self.scene is None or self._image is None:
            return
        self._chips: list[QRectF] = []  # each sample's box: its "Sample" chip is placed once all are known
        try:
            self._paint_empty_pages_in(p)
        finally:
            self._place_sample_chips(p)

    def _place_sample_chips(self, p: QPainter) -> None:
        """Each sample's "Sample" chip beside its box, never over another sample's card or another chip: with
        cards stacked, a chip above one sat on the card over it (Dew, 0.6 test build 5: over the Ads Soon card).
        Above, below, right or left of its box, else inside its own bottom-right corner."""
        boxes, self._chips = self._chips, []
        self._sample_boxes = list(boxes)  # (the size chip stays off a shown sample's words)
        if not boxes:
            return
        text = tr("Sample")
        room = self.canvas_rect()
        taken: list[QRectF] = []
        p.save()
        for box in boxes:
            chip = QRectF(0, 0, p.fontMetrics().horizontalAdvance(text) + 14, 18)
            spots = [lambda c: c.moveBottomLeft(QPointF(box.left(), box.top() - 3)),
                     lambda c: c.moveTopLeft(QPointF(box.left(), box.bottom() + 3)),
                     lambda c: c.moveBottomRight(QPointF(box.right(), box.top() - 3)),
                     lambda c: c.moveTopRight(QPointF(box.right(), box.bottom() + 3)),
                     lambda c: c.moveTopLeft(QPointF(box.right() + 3, box.top())),
                     lambda c: c.moveTopRight(QPointF(box.left() - 3, box.top()))]
            placed = None
            for spot in spots:
                spot(chip)
                if room.contains(chip) and not any(chip.intersects(o) for o in boxes if o is not box) and \
                        not any(chip.intersects(t) for t in taken):
                    placed = QRectF(chip)
                    break
            if placed is None:  # no side has room: inside its own corner
                chip.moveBottomRight(QPointF(box.right() - 4, box.bottom() - 4))
                placed = QRectF(chip)
            taken.append(placed)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawRoundedRect(placed, 9, 9)
            p.setPen(QColor("#ffffff"))  # (white on its own dark chip in both looks: Light drew dark on dark)
            p.drawText(placed, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    def _paint_empty_pages_in(self, p: QPainter) -> None:
        for index, item in enumerate(self.scene.items):
            status = self.statuses.get(item.source) if item.visible else None
            # Samples show in sprigs, where plugins are arranged (user 2026-12-06 "should show on sprigs but not on
            # blooms so i can organize them in my nested scenes"); on a bloom, only the picked one's. Switch off:
            # only the picked one's anywhere.
            # (user 12-27 20:07Z) each plugin's own right-click Show Sample: samples holds only those turned on
            sample = (index == self.selected_index or item.source in self.samples
                      or item.source in self.sprig_insides)
            # (or one the engine hasn't opened, so it has no status: the window painted its sample all the same;
            # Break & End Guard's sprig opened from the Sprigs list stayed empty on Horizontal, Dew build 18)
            if status == "idle" or (item.visible and (item.source in self.idle_ids or item.source in self.edge_only
                                                      or (status is None and item.source in self.samples))):
                if sample:
                    self._paint_sample(p, item)
                continue
            if item.visible and item.source in self.sprig_insides:
                if sample:
                    self._paint_sprig_samples(p, item)
                continue
            if status != "No page set":
                continue
            size = self.sizes.get(item.source)
            quad = item.quad(size) if size and size[0] and size[1] else None
            if not quad:
                continue
            top_left, top_right, bottom_left, bottom_right = (self.to_widget(x, y) for x, y, _u, _v in quad)
            shape = QPolygonF([top_left, top_right, bottom_right, bottom_left])
            box = shape.boundingRect()
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(ACCENT, 1.5))
            p.setBrush(QColor(theme.STAGE_EMPTY))
            p.drawPolygon(shape)
            side = min(box.width(), box.height())
            if side >= 24:
                mark = min(72.0, side * 0.4)
                text_h = 34 if box.height() >= mark + 44 else 0
                top = box.center().y() - (mark + text_h) / 2
                self._brand_mark().paint(p, QRectF(box.center().x() - mark / 2, top, mark, mark).toRect())
                if text_h and box.width() >= 90:
                    p.setPen(QColor(theme.TEXT))
                    font = p.font()
                    font.setPointSizeF(max(7.0, font.pointSizeF() * 0.9))
                    p.setFont(font)
                    p.drawText(QRectF(box.left() + 4, top + mark + 4, box.width() - 8, text_h),
                               Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                               tr("Web Pages · {value}×{value2}\nAdd a link in its settings", value=size[0], value2=size[1]))
            p.restore()

    def _sample_size(self, source_id: str) -> tuple[int, int] | None:
        """A leaf's size from the engine, else its sample picture's: a leaf the engine hasn't opened has none."""
        size = self.sizes.get(source_id)
        if size and size[0] and size[1]:
            return size
        picture = self.samples.get(source_id, (None, ""))[0]
        if picture is not None and hasattr(picture, "width") and picture.width() and picture.height():
            return picture.width(), picture.height()
        return None

    def _paint_sample(self, p: QPainter, item) -> None:
        """A plugin with nothing to show right now (no break due, no song): its sample where it sits, a little faded,
        a dashed edge and a "Sample" chip, so it can be moved and sized. Only here in the editor."""
        size = self._sample_size(item.source)
        quad = item.quad(size) if size and size[0] and size[1] else None
        if not quad:
            return
        top_left, top_right, bottom_left, bottom_right = (self.to_widget(x, y) for x, y, _u, _v in quad)
        self._paint_sample_in(p, item.source, QPolygonF([top_left, top_right, bottom_right, bottom_left]),
                              QPolygonF(self.canvas_rect()))

    def _paint_sprig_samples(self, p: QPainter, placement, through=None, clip: QPolygonF | None = None,
                             depth: int = 0) -> None:
        """The idle plugins inside a sprig placed on this bloom: each one's sample where it shows on the canvas (its
        place in the sprig, then the sprig's place, crop and turn here), cut to the sprig's box. A sprig inside the
        sprig is followed the same way (through: a point of the layout holding the placement -> the canvas), so a
        plugin two sprigs deep shows too (user 2026-12-16: Break & End Guard in Be Right Back's sprig drew blank)."""
        size = self.sizes.get(placement.source)
        quad = placement.quad(size) if size and size[0] and size[1] else None
        if not quad:
            return
        (x0, y0, u0, v0), (x1, y1, u1, _), (x2, y2, _, v2), (x3, y3, _, _) = quad
        if u1 == u0 or v2 == v0:
            return
        place = through or (lambda px, py: (px, py))

        def to_canvas(px: float, py: float) -> tuple[float, float]:  # a point of the sprig's picture -> canvas
            a, b = (px / size[0] - u0) / (u1 - u0), (py / size[1] - v0) / (v2 - v0)
            return place(x0 + a * (x1 - x0) + b * (x2 - x0), y0 + a * (y1 - y0) + b * (y2 - y0))

        outer = QPolygonF([self.to_widget(*place(x, y)) for x, y in ((x0, y0), (x1, y1), (x3, y3), (x2, y2))])
        outer = outer.intersected(clip if clip is not None else QPolygonF(self.canvas_rect()))  # and the canvas
        for inner in self.sprig_insides.get(placement.source, []):
            if not inner.visible:
                continue
            if inner.source in self.sprig_insides and inner.source not in self.samples:
                if depth < 8:  # (a sprig never holds itself: contains() refuses it; 8 is only a guard)
                    self._paint_sprig_samples(p, inner, to_canvas, outer, depth + 1)
                continue
            inner_size = self._sample_size(inner.source)
            inner_quad = inner.quad(inner_size) if inner_size and inner_size[0] and inner_size[1] else None
            if not inner_quad or inner.source not in self.samples:
                continue
            tl, tr_, bl, br = (self.to_widget(*to_canvas(x, y)) for x, y, _u, _v in inner_quad)
            shape = QPolygonF([tl, tr_, br, bl])
            if not shape.intersected(outer).isEmpty():
                self._paint_sample_in(p, inner.source, shape, outer)

    def _paint_sample_in(self, p: QPainter, source_id: str, shape: QPolygonF, clip: QPolygonF | None = None) -> None:
        """One idle plugin's sample (or a plain stand-in) in shape, in widget pixels; clip: kept inside it."""
        picture, name = self.samples.get(source_id, (None, ""))
        box = shape.boundingRect()
        if box.width() < 6 or box.height() < 6:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.save()
        if clip is not None:  # inside a sprig: only what shows through its place
            path = QPainterPath()
            path.addPolygon(clip)
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        if source_id in self.edge_only:
            pass  # its card is in the canvas picture already
        elif picture is not None and not picture.isNull():
            p.setOpacity(0.82)
            k = min(box.width() / picture.width(), box.height() / picture.height())
            w, h = picture.width() * k, picture.height() * k
            p.drawImage(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), picture)
            p.setOpacity(1.0)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.STAGE_EMPTY))
            p.drawPolygon(shape)
            if name and box.width() >= 70 and box.height() >= 22:
                p.setPen(QColor(theme.TEXT))
                p.drawText(box.adjusted(6, 2, -6, -2), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                           tr("{name}\nShows here when it has something", name=name))
        p.restore()
        if clip is not None:  # its edge too stays inside the sprig's place (it ran past the canvas, Dew 12-08)
            shape = shape.intersected(clip)
            box = shape.boundingRect()
            if box.width() < 6 or box.height() < 6:
                p.restore()
                return
        p.setPen(QPen(ACCENT, 1.2, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(shape)
        if box.width() >= 64 and box.height() >= 26:
            # Outside its box, never over its words (Dew's sweep 6: a card at the canvas top got it on its time),
            # always on the canvas (above it sits the title line, Dew build 4), and never on another sample's card:
            # placed once every sample's box is known (_place_sample_chips)
            chips = getattr(self, "_chips", None)
            if chips is not None:
                chips.append(QRectF(box))
        p.restore()

    def _snap_rects(self) -> list:
        """Boxes a dragged leaf's edges also snap to, besides the canvas: what shows of a cropped sprig, and the
        clear middle of the safe zones while they're drawn (user 2026-12-16: placement easy to use; vertical)."""
        rects = [self.shown_area] if self.shown_area else []
        if self.safe_zones != "Off" and self.inner is None and self.editable and not self.live_look:
            clear = safe_zones.clear_area(self.safe_zones, *self.aspect)
            if clear is not None:
                rects.append(clear)
        return rects

    def _margin_rects(self, prefs: dict) -> list:
        """Keep Away From Edges: the canvas less its margin, a box a dragged leaf's edges snap to."""
        if not prefs.get("margin"):
            return []
        w, h = self._bounds()
        m = edge_margin(w, h)
        return [(m, m, w - 2 * m, h - 2 * m)] if w > 2 * m and h > 2 * m else []

    def _paint_margins(self, p: QPainter) -> None:
        """While moving a leaf with Keep Away From Edges on: the margin's dashed lines, and a chip with the gap
        to the edge for each margin line the leaf sits on (Petal README 13 cv=drag)."""
        prefs = getattr(self, "_drag_prefs", None)
        if self._drag is None or self._drag[0] != "move" or not prefs or not prefs.get("margin"):
            return
        rects = self._margin_rects(prefs)
        if not rects:
            return
        mx, my, mw, mh = rects[0]
        w, h = self._bounds()
        p.save()
        p.setPen(QPen(QColor(MARGIN_BLUE), 1, Qt.PenStyle.DashLine))  # (Petal's mock: blue; on the picture, any mode)
        p.setBrush(Qt.BrushStyle.NoBrush)
        corners = [self.to_widget(mx, my), self.to_widget(mx + mw, my + mh)]
        p.drawRect(QRectF(corners[0], corners[1]))
        guides = getattr(self, "_guides", None) or []
        on = {(axis, round(at)) for axis, at in guides}
        font = QFont(p.font())
        font.setPointSizeF(max(7.5, font.pointSizeF() * 0.8))
        p.setFont(font)
        metrics = QFontMetricsF(font)
        gap = str(int(mx))
        cx, cy = w / 2, h / 2  # the chip sits level with the leaf, between it and the edge
        selected = self._selected_item()
        if selected is not None:
            box = selected[0].box(selected[1])
            if box:
                cx, cy = sum(x for x, _ in box) / len(box), sum(y for _, y in box) / len(box)
        for axis, at, edge in ((0, mx, 0), (0, mx + mw, w), (1, my, 0), (1, my + mh, h)):
            if (axis, round(at)) not in on:
                continue
            a = self.to_widget(*((edge, cy) if axis == 0 else (cx, edge)))
            b = self.to_widget(*((at, cy) if axis == 0 else (cx, at)))
            middle = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
            chip_w, chip_h = metrics.horizontalAdvance(gap) + 12, metrics.height() + 4
            room_across = abs(b.x() - a.x()) if axis == 0 else abs(b.y() - a.y())
            if room_across < (chip_w if axis == 0 else chip_h) + 2:
                continue  # the gap is too small on this screen for its chip: the line says it, the chip would crowd
            # off the leaf's middle handle along the line, and always whole on the canvas (never cut)
            middle += QPointF(0, chip_h * 1.6) if axis == 0 else QPointF(chip_w * 1.4, 0)
            chip = QRectF(middle.x() - chip_w / 2, middle.y() - chip_h / 2, chip_w, chip_h)
            room = QRectF(self.to_widget(0, 0), self.to_widget(w, h)).adjusted(2, 2, -2, -2)
            chip.moveLeft(max(room.left(), min(chip.left(), room.right() - chip_w)))
            chip.moveTop(max(room.top(), min(chip.top(), room.bottom() - chip_h)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(MARGIN_BLUE))
            p.drawRoundedRect(chip, chip_h / 2, chip_h / 2)
            p.setPen(QColor("#0b2236"))
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, gap)
        p.restore()

    def _paint_others(self, p: QPainter) -> None:
        """While moving a leaf: faint outlines of the other leaves, the ones it can line up with."""
        others = getattr(self, "_drag_others", None) if self._drag is not None and self._drag[0] == "move" else None
        if not others:
            return
        p.save()
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))  # (on the picture: the same in both modes, as the start outline)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x, y, w, h in others:
            p.drawRect(QRectF(self.to_widget(x, y), self.to_widget(x + w, y + h)))
        p.restore()

    def _paint_safe_zones(self, p: QPainter) -> None:
        """Where the vertical apps put their buttons and captions: tinted boxes, and the clear middle outlined."""
        w, h = self.aspect
        found = safe_zones.zones(self.live_safe_zones if self.live_look else self.safe_zones, w, h)
        if not found or self._image is None or self.inner is not None or not (self.editable or self.live_look):
            return
        p.save()
        font = p.font()
        font.setPointSizeF(max(6.5, font.pointSizeF() * 0.8))
        p.setFont(font)
        for label, x, y, zw, zh in found:
            a, b = self.to_widget(x, y), self.to_widget(x + zw, y + zh)
            box = QRectF(a, b)
            p.fillRect(box, QColor(255, 95, 162, 38))
            p.setPen(QPen(QColor(255, 95, 162, 150), 1, Qt.PenStyle.DashLine))
            p.drawRect(box)
            # One line, cut short with … when it doesn't fit, and only when a whole line fits the box:
            # a label never spills out of its zone (Lichen, 0.6 test build 5).
            room = box.adjusted(3, 2, -3, -2)
            metrics = p.fontMetrics()
            if room.width() > 24 and room.height() >= metrics.height():
                from sprigcast.app.fit import fit_font

                # (Lichen, Ubuntu build 21: "Captions and na…" on a short window's Vertical canvas) a little
                # smaller, then on two lines when the zone is tall enough, before "…"
                words = tr(label)
                small = fit_font(font, words, room.width())
                metrics = QFontMetrics(small)
                flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
                wrapped = metrics.boundingRect(room.toRect(), int(flags | Qt.TextFlag.TextWordWrap), words)
                p.save()
                p.setFont(small)
                p.setPen(QColor(255, 220, 235))
                p.setClipRect(box)
                fits = metrics.horizontalAdvance(words) <= room.width()
                if not fits and wrapped.height() <= room.height() and wrapped.width() <= room.width():
                    p.drawText(room, int(flags | Qt.TextFlag.TextWordWrap), words)
                elif not fits and room.height() > room.width() \
                        and QFontMetrics(font).horizontalAdvance(words) <= room.height():
                    # (Lichen, Ubuntu build 22: "Side…" in a normal window's Vertical canvas) a tall, narrow zone
                    # (the side buttons) reads its name down its length, whole, in the zones' own size
                    p.setFont(font)
                    p.translate(room.right(), room.top())
                    p.rotate(90)
                    p.drawText(QRectF(0, 0, room.height(), room.width()), int(flags), words)
                else:
                    p.drawText(room, flags, metrics.elidedText(words, Qt.TextElideMode.ElideRight, int(room.width())))
                p.restore()
        clear = safe_zones.clear_area(self.safe_zones, w, h)
        if clear is not None:
            x, y, cw, ch = clear
            p.setPen(QPen(QColor(61, 220, 132, 200), 1.5, Qt.PenStyle.DashLine))
            p.drawRect(QRectF(self.to_widget(x, y), self.to_widget(x + cw, y + ch)))
        p.restore()

    _checkers: ClassVar[dict[float, QBrush]] = {}

    @classmethod
    def _paint_checker(cls, p: QPainter, rect: QRectF, cell: int = 12) -> None:
        """A checkerboard of cell-point squares. The tile has the screen's own pixels: a 1x tile on a 2x screen had
        Qt scale the tile for every pixel it filled, 3 to 4 times the time (Maple, Mac build 22, 2026-12-20)."""
        device = p.device()
        dpr = 1.0 if SMOOTH_UP or device is None else round(float(device.devicePixelRatioF()) or 1.0, 2)
        brush = cls._checkers.get(dpr)
        if brush is None:
            side = round(cell * dpr)
            tile = QPixmap(2 * side, 2 * side)
            tile.fill(QColor("#2b2b2b"))
            tp = QPainter(tile)
            tp.fillRect(0, 0, side, side, QColor("#3d3d3d"))
            tp.fillRect(side, side, side, side, QColor("#3d3d3d"))
            tp.end()
            tile.setDevicePixelRatio(dpr)
            brush = cls._checkers[dpr] = QBrush(tile)
        p.fillRect(rect, brush)

    def _paint_inner(self, p: QPainter) -> None:
        """While a part is edited in place: dim the rest of the show and outline the part.

        With the part's own image, the whole show dims and the part is drawn bright on top (so a part
        that fills the canvas still stands out); until that arrives, only the area around it dims.
        """
        if self.inner_rect is None:
            return
        r = self.canvas_rect()
        k = r.width() / self.aspect[0]
        x, y, w, h = self.inner_rect
        part = QRectF(r.x() + x * k, r.y() + y * k, w * k, h * k)
        p.save()
        p.setClipRect(r)
        shade = QColor(0, 0, 0, 150)
        image = self._inner_image
        if image is not None and self.inner is not None and self.inner_size == (image.width(), image.height()):
            p.fillRect(r, shade)
            if self.transparent:  # the part's see-through areas look as they did, not dimmed (26q, 2026-11-26)
                p.save()
                p.setClipRect(part.intersected(r))
                self._paint_checker(p, r)
                p.restore()
            _x, _y, scale, left, top = self.inner
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(part, image, QRectF(left, top, w / scale, h / scale))
        else:
            p.fillRect(QRectF(r.left(), r.top(), r.width(), max(0.0, part.top() - r.top())), shade)
            p.fillRect(QRectF(r.left(), part.bottom(), r.width(), max(0.0, r.bottom() - part.bottom())), shade)
            p.fillRect(QRectF(r.left(), part.top(), max(0.0, part.left() - r.left()), part.height()), shade)
            p.fillRect(QRectF(part.right(), part.top(), max(0.0, r.right() - part.right()), part.height()), shade)
        pen = QPen(ACCENT, 1.0, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(part)
        p.restore()

    def _paint_ghost(self, p: QPainter) -> None:
        """On a twin: a dashed outline round the same thing as is selected in the shape being edited."""
        if not self.twin or self.scene is None or self.ghost_index is None or self.ghost_index >= len(self.scene.items):
            return
        item = self.scene.items[self.ghost_index]
        size = self.sizes.get(item.source)
        box = item.box(size) if size and size[0] and size[1] else None
        if not box:
            return
        top_left, top_right, bottom_left, bottom_right = (self.to_widget(x, y) for x, y in box)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(ACCENT, 1.5)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF([top_left, top_right, bottom_right, bottom_left]))

    def _paint_overflow(self, p: QPainter, rect: QRectF, band: int) -> None:
        """Show what's outside the canvas: each visible thing's box, hatched, where it hangs past the edge.
        Drawn only here, in Build's paint, from the boxes we already know: nothing extra is rendered."""
        if (not self.show_overflow or not self.editable or self.live_look or self.twin or self.inner is not None
                or self.scene is None or self.paused):
            return
        outside = QRegion(0, band, self.width(), self.height() - band) - QRegion(rect.toAlignedRect())
        if outside.isEmpty():
            return
        cw, ch = self.aspect
        boxes = []
        for item in self.scene.items:
            size = self.sizes.get(item.source)
            if not item.visible or not size or not size[0] or not size[1]:
                continue
            box = item.box(size)
            if not box:
                continue
            xs, ys = [x for x, _ in box], [y for _, y in box]
            if min(xs) >= 0 and min(ys) >= 0 and max(xs) <= cw and max(ys) <= ch:
                continue  # all on the canvas
            boxes.append(QPolygonF([self.to_widget(x, y) for x, y in (box[0], box[1], box[3], box[2])]))
        if not boxes:
            return
        p.save()
        p.setClipRegion(outside)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tint = QColor(theme.MUTED)
        fill = QColor(tint)
        fill.setAlpha(40)
        hatch = QColor(tint)
        hatch.setAlpha(110)
        edge = QPen(tint, 1.2, Qt.PenStyle.DashLine)
        for poly in boxes:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawPolygon(poly)
            p.setBrush(QBrush(hatch, Qt.BrushStyle.BDiagPattern))
            p.drawPolygon(poly)
            p.setPen(edge)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolygon(poly)
        p.restore()

    def _paint_guides(self, p: QPainter) -> None:
        """While dragging: the lines the item has snapped to, across the whole canvas."""
        self._paint_others(p)
        self._paint_margins(p)
        self._paint_even(p)
        self._paint_thirds(p)
        self._paint_start(p)
        guides = getattr(self, "_guides", None) if self._drag is not None else None
        if not guides:
            return
        bw, bh = self._bounds()
        p.setPen(QPen(ACCENT, 1, Qt.PenStyle.DashLine))
        for axis, at in guides:
            a, b = ((at, 0), (at, bh)) if axis == 0 else ((0, at), (bw, at))
            p.drawLine(self.to_widget(*a), self.to_widget(*b))
        self._paint_snap_hint(p)

    def _paint_start(self, p: QPainter) -> None:
        """While moving a leaf (Petal README 13 cv=drag): a faint dashed outline of where it started."""
        if self._drag is None or self._drag[0] != "move":
            return
        selected = self._selected_item()
        if selected is None:
            return
        box = self._drag[3].box(selected[1])
        if not box or self._drag[3].x == selected[0].x and self._drag[3].y == selected[0].y:
            return
        a, b, c, d = (self.to_widget(x, y) for x, y in box)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 110), 1, Qt.PenStyle.DashLine))
        p.drawPolygon(QPolygonF([a, b, d, c]))
        p.restore()

    def _paint_snap_hint(self, p: QPainter) -> None:
        """Snapped: a small pill at the canvas foot saying so and how to move freely (Ctrl turns snapping off)."""
        if self._drag is None or self._drag[0] != "move":
            return
        text = tr("Snapped · Hold Cmd to Move Freely") if sys.platform == "darwin" \
            else tr("Snapped · Hold Ctrl to Move Freely")  # (Qt's Control is the Mac's Cmd key)
        font = QFont(p.font())
        font.setPointSizeF(max(8.0, font.pointSizeF() * 0.85))
        p.save()
        p.setFont(font)
        metrics = QFontMetricsF(font)
        width, height = metrics.horizontalAdvance(text) + 20.0, metrics.height() + 8.0
        if width > self.width() - 16:
            p.restore()
            return  # no room for it whole: leave it out, never cut it
        foot = self.to_widget(*self._bounds())
        top = min(foot.y(), self.height()) - height - 10
        pill = QRectF((self.width() - width) / 2, max(4.0, top), width, height)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(ACCENT, 1))
        p.setBrush(QColor(theme.PANEL))
        p.drawRoundedRect(pill, height / 2, height / 2)
        p.setPen(QColor(theme.TEXT))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    def _paint_even(self, p: QPainter) -> None:
        """Equal gaps the dragged leaf sits in: a solid line across each gap with end ticks, so even spacing
        shows at a glance."""
        marks = getattr(self, "_even", None) if self._drag is not None else None
        if not marks:
            return
        p.save()
        p.setPen(QPen(ACCENT, 1.5))
        for axis, start, end, across in marks:
            a, b = ((start, across), (end, across)) if axis == 0 else ((across, start), (across, end))
            wa, wb = self.to_widget(*a), self.to_widget(*b)
            p.drawLine(wa, wb)
            for end_point in (wa, wb):
                tick = QPointF(0, 5) if axis == 0 else QPointF(5, 0)
                p.drawLine(end_point - tick, end_point + tick)
        p.restore()

    def _paint_thirds(self, p: QPainter) -> None:
        """While dragging with thirds snapping on: the thirds lines, faint (where faces and text sit well)."""
        prefs = getattr(self, "_drag_prefs", None)
        dragging = self._drag is not None and prefs and prefs.get("thirds")
        if not dragging and not (getattr(self, "thirds_shown", False) and self.editable):
            return  # (the Thirds Grid switch beside the zoom shows them while a leaf is picked, too)
        bw, bh = self._bounds()
        p.save()
        p.setPen(QPen(QColor(255, 255, 255, 70), 1, Qt.PenStyle.DotLine))
        for share in (1 / 3, 2 / 3):
            p.drawLine(self.to_widget(bw * share, 0), self.to_widget(bw * share, bh))
            p.drawLine(self.to_widget(0, bh * share), self.to_widget(bw, bh * share))
        p.restore()

    def border_corners(self, item: SceneItem, size: tuple[int, int], box=None) -> list[QPointF]:
        """The picked leaf's border on screen: its box, without the few clear pixels round a card or text (inks)."""
        r = self.canvas_rect()
        kx, ky = r.width() / self.aspect[0], r.height() / self.aspect[1]
        ox, oy, k = 0.0, 0.0, 1.0  # the editing space on the canvas, in canvas pixels
        if self.inner is not None:
            x, y, k, left, top = self.inner
            ox, oy = x - left * k, y - top * k
        # (the canvas draws an unturned leaf on whole pixels of its own, then the screen shows it smaller)
        whole = (lambda v: v) if item.rotation % 90 else round
        corners = [QPointF(r.x() + whole(ox + x * k) * kx, r.y() + whole(oy + y * k) * ky)
                   for x, y in box or item.box(size)]
        if item.bounded:
            return corners  # its box is the room it's given, not its picture
        return leaf_border.inside(corners, leaf_border.trimmed(size, item.crop, self.inks.get(item.source)))

    def _paint_selection(self, p: QPainter) -> None:
        self._paint_ghost(p)
        self._paint_guides(p)
        selected = self._selected_item() if self.editable else None
        if selected is None:
            return
        item, size = selected
        box = item.box(size)
        if not box:
            return
        corners = self.border_corners(item, size, box)
        top_left, top_right, bottom_left, bottom_right = corners
        halo = QColor(0, 0, 0, 150)  # a dark edge round the green, so the box shows on any picture
        p.setBrush(Qt.BrushStyle.NoBrush)
        whole = leaf_border.edges(corners, self.devicePixelRatioF() or 1.0)
        if whole is not None:  # right beside the leaf's own pixels, none of them covered
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            for colour, near, far in ((halo, 2, 3), (ACCENT, 0, 2)):
                a, b = whole.adjusted(-far, -far, far, far), whole.adjusted(-near, -near, near, near)
                for part in (QRectF(a.left(), a.top(), a.width(), b.top() - a.top()),
                             QRectF(a.left(), b.bottom(), a.width(), a.bottom() - b.bottom()),
                             QRectF(a.left(), b.top(), b.left() - a.left(), b.height()),
                             QRectF(b.right(), b.top(), a.right() - b.right(), b.height())):
                    p.fillRect(part, colour)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            ring = whole.adjusted(-1, -1, 1, 1)  # the handles sit on the middle of the line
            top_left, top_right, bottom_left, bottom_right = (ring.topLeft(), ring.topRight(), ring.bottomLeft(),
                                                              ring.bottomRight())
        else:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            outline = QPolygonF([top_left, top_right, bottom_right, bottom_left])
            p.setPen(QPen(halo, 4))
            p.drawPolygon(outline)
            p.setPen(QPen(ACCENT, 2))
            p.drawPolygon(outline)
        if not item.locked:  # a locked leaf has nothing to grab: the outline only
            turn = math.degrees(math.atan2(top_right.y() - top_left.y(), top_right.x() - top_left.x()))
            cropping = self.cropping()
            fill = ACCENT if cropping else QColor("#eef4f0")  # Crop on: the handles turn green
            edge = QColor("#0b120f") if cropping else ACCENT

            ratio = self.devicePixelRatioF() or 1.0

            def handle(at: QPointF, w: float, h: float) -> None:
                """A round dot or pill: filled shapes inside each other, on whole pixels, so its edge stays smooth."""
                p.save()
                p.translate(QPointF(round(at.x() * ratio) / ratio, round(at.y() * ratio) / ratio))
                p.rotate(turn)
                for colour, more in ((halo, 1.0), (edge, 0.0), (fill, -1.5)):
                    rect = QRectF(-w / 2, -h / 2, w, h).adjusted(-more, -more, more, more)
                    r = min(rect.width(), rect.height()) / 2
                    p.setBrush(colour)
                    p.drawRoundedRect(rect, r, r)
                p.restore()

            p.setPen(Qt.PenStyle.NoPen)
            # Side handles: drag to stretch (aspect unlocked) or, with Crop (or Alt), to crop that side. A short side's
            # pill shrinks to a dot, clear of the corners.
            long, short = SIDE_PX
            for a_, b_, across in ((top_left, bottom_left, False), (top_right, bottom_right, False),
                                   (top_left, top_right, True), (bottom_left, bottom_right, True)):
                side = math.hypot(b_.x() - a_.x(), b_.y() - a_.y())
                size_ = max(short, min(long, side - HANDLE_PX - 10))
                handle((a_ + b_) / 2, size_ if across else short, short if across else size_)
            for corner in (top_left, top_right, bottom_left, bottom_right):
                handle(corner, HANDLE_PX, HANDLE_PX)
        # The pin point: where it turns around, and what Place's X and Y measure.
        pin = self.to_widget(*item.pin(size))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for colour, width in ((halo, 3), (ACCENT, 1.5)):
            p.setPen(QPen(colour, width))
            p.drawEllipse(pin, PIN_PX / 2, PIN_PX / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ACCENT)
        p.drawEllipse(pin, 2, 2)
        if (self._drag is not None and self._drag[0] in ("move", "scale", "crop")) or self._nudging():
            self._paint_readout(p, item, size, (top_left, top_right, bottom_left, bottom_right))
        elif self._drag is None:
            self._paint_name(p, item, size, (top_left, top_right, bottom_left, bottom_right))

    def _nudging(self) -> bool:
        import time as _time

        return self._drag is None and _time.monotonic() - getattr(self, "_nudged_at", -1e9) < NUDGE_PILL_S

    # The leaf quick bar (app/quick_bar.py) ---------------------------------------------------

    def cropping(self) -> bool:
        """The quick bar's Crop is on for the picked leaf: its handles crop instead of resize."""
        return self._crop_index is not None and self._crop_index == self.selected_index

    def _quick_bar(self) -> tuple[QRectF, bool] | None:
        """Where the quick bar is now and whether its words show, or None while it's hidden."""
        if (not self.show_quick_bar or not self.editable or self.twin or self.live_look or self.scene is None
                or self._drag is not None or self._panning is not None):
            return None
        selected = self._selected_item()
        if selected is None:
            return None
        box = selected[0].box(selected[1])
        if not box:
            return None
        from sprigcast.app import quick_bar

        width, height, words = quick_bar.bar_size(self.width())
        if words and getattr(self, "quick_icons", False):  # (Petal, under 1100 wide) icons only: more canvas in sight
            (width, height), words = quick_bar.small_size(), False
        if not width or self.height() < height + 8:
            return None
        corners = [self.to_widget(x, y) for x, y in box]
        area = QRectF(self.rect())
        if not quick_bar.clear(corners, height, area):
            # no room above or below (a leaf as tall as a short canvas): icons only if that clears it, else folded
            # into two rows beside the leaf, so the picked leaf and its handles stay in sight (Lichen, build 16)
            small_w, small_h = quick_bar.small_size()
            if words and quick_bar.clear(corners, small_h, area) and small_w + 8 <= self.width():
                return quick_bar.place(corners, small_w, small_h, area), False
            for with_words in ((True, False) if words else (False,)):
                side = quick_bar.beside(corners, *quick_bar.block_size(with_words), area)
                if side is not None:
                    return side, with_words
        return quick_bar.place(corners, width, height, area), words

    def _quick_at(self, pos: QPointF) -> str | None:
        """The quick bar's cell under pos ("bar" for the pill's edge between cells), or None."""
        bar = self._quick_bar()
        if bar is None or not bar[0].contains(pos):
            return None
        from sprigcast.app import quick_bar

        return next((k for k, r in quick_bar.cells(*bar).items() if r.contains(pos)), "bar")

    def _paint_quick_bar(self, p: QPainter) -> None:
        bar = self._quick_bar()
        if bar is None:
            return
        from sprigcast.app import quick_bar

        item = self._selected_item()[0]
        quick_bar.paint(p, bar[0], bar[1], self._quick_hover, item.locked, self.cropping(), self.font())

    def _quick_click(self, key: str) -> None:
        selected = self._selected_item()
        if selected is None or key == "bar":
            return
        locked = selected[0].locked
        if key == "lock":
            self._crop_index = None
            self.quick_action.emit(self.canvas_id, "lock")
        elif key == "settings":  # (Petal B1) a locked leaf's settings open too
            self.quick_action.emit(self.canvas_id, "settings")
        elif locked:
            return
        elif key == "crop":
            self._crop_index = None if self.cropping() else self.selected_index
        elif key == "align":
            from sprigcast.app import quick_bar

            bar = self._quick_bar()
            pop = quick_bar.AlignPop(self)
            pop.picked.connect(lambda side: self.quick_action.emit(self.canvas_id, "align:" + side))
            cell = quick_bar.cells(*bar)["align"]
            pop.adjustSize()
            below = self.mapToGlobal(QPoint(round(cell.center().x() - pop.width() / 2), round(bar[0].bottom() + 6)))
            screen = self.screen().availableGeometry() if self.screen() else None
            if screen is not None and below.y() + pop.height() > screen.bottom():  # no room under: above it
                below.setY(self.mapToGlobal(QPoint(0, round(bar[0].top() - 6 - pop.height()))).y())
            pop.move(below)
            pop.show()
        else:
            self.quick_action.emit(self.canvas_id, key)
        self.update()

    def _pill(self, p: QPainter, words: str, place) -> QRectF:
        """Words in a small dark pill: place(width, height) -> its top left corner. Returns where it went."""
        font = QFont(p.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Bold)
        metrics = QFontMetricsF(font)
        width, height = metrics.horizontalAdvance(words) + 18, 22.0
        pill = QRectF(place(width, height), QSizeF(width, height))
        p.save()
        p.setFont(font)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(12, 18, 15, 205))  # dark in both looks: it sits on the picture
        p.drawRoundedRect(pill, 11, 11)
        p.setPen(QColor("#eef4f0"))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, words)
        p.restore()
        return pill

    def _paint_size_chip(self, p: QPainter, rect: QRectF) -> None:
        """Build: how to leave a sprig that's open in place, in the canvas's corner (its size is said over the canvas)."""
        self._size_chip = QRectF()
        self._canvas_rect = QRectF(rect)
        if not self.size_words or self.live_look or self.twin or not self.editable or self.show_title:
            return
        words = tr(self.subtitle) if self.inner is not None and self.subtitle else ""
        if not words:
            return
        spot = QRectF(max(rect.left(), 0) + 8, max(rect.top(), 0) + 8,
                      p.fontMetrics().horizontalAdvance(words) + 24, 26)
        if any(spot.intersects(b) for b in getattr(self, "_sample_boxes", ())):  # (Petal) a sample shows there
            return
        self._size_chip = self._pill(p, words, lambda _w, _h: QPointF(max(rect.left(), 0) + 8, max(rect.top(), 0) + 8))

    def _paint_name(self, p: QPainter, item, size, corners) -> None:
        """The picked leaf's name and size over its corner; below or inside it when the quick bar is there."""
        name = self.names.get(item.source, "")
        if not name or self.live_look or self.twin:
            return
        w, h = item.drawn_size(size)
        metrics = QFontMetricsF(p.font())
        words = f"{metrics.elidedText(name, Qt.TextElideMode.ElideRight, 180)} · {round(w)}×{round(h)}"
        xs, ys = [c.x() for c in corners], [c.y() for c in corners]
        bar = self._quick_bar()
        taken = [r for r in (bar[0] if bar else None, getattr(self, "_size_chip", None)) if r is not None and r.isValid()]
        # It stays on the canvas, never on the card round it (Petal README 13b: small screens)
        canvas = getattr(self, "_canvas_rect", None) or QRectF(self.rect())
        room = canvas.intersected(QRectF(self.rect())).adjusted(4, 4, -4, -4)

        def place(width: float, height: float) -> QPointF:
            left = max(room.left(), min(min(xs), room.right() - width))
            right = max(room.left(), min(max(xs) - width - 10, room.right() - width))  # at the leaf's right edge
            spots = (min(ys) - height - 9, max(ys) + 9, min(ys) + 10, max(ys) - height - 10)
            for x in (left, right):
                for top in spots:
                    spot = QRectF(x, top, width, height)
                    if room.contains(spot) and not any(spot.intersects(r) for r in taken):
                        return spot.topLeft()
            return QPointF(right, max(room.top(), min(spots[2], room.bottom() - height)))

        self._pill(p, words, place)

    def _paint_readout(self, p: QPainter, item, size, corners) -> None:
        """While dragging (user 2026-12-16: placement easy to use): a small pill under the box with where it is
        (moving) or how big it shows (resizing, cropping), in the canvas pixels Place shows."""
        if self._drag is None or self._drag[0] == "move":
            x, y = item.pin(size)  # the pin point, as Place's X and Y show it (Petal 371)
            text = f"X {round(x)}  ·  Y {round(y)}"
        else:
            w, h = item.drawn_size(size)
            text = f"{round(w)} × {round(h)}"
        font = QFont(p.font())
        font.setPointSizeF(max(8.0, font.pointSizeF() * 0.9))
        p.save()
        p.setFont(font)
        metrics = QFontMetricsF(font)
        pad_w, pad_h = 10.0, 4.0
        width, height = metrics.horizontalAdvance(text) + 2 * pad_w, metrics.height() + 2 * pad_h
        xs, ys = [c.x() for c in corners], [c.y() for c in corners]
        left = (min(xs) + max(xs) - width) / 2
        top = max(ys) + 8
        if top + height > self.height() - 4:  # no room under it: above it, else inside the bottom edge
            top = min(ys) - 8 - height if min(ys) - 8 - height > 4 else self.height() - 4 - height
        left = max(4.0, min(left, self.width() - 4 - width))
        pill = QRectF(left, top, width, height)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(QColor(theme.PANEL))
        p.drawRoundedRect(pill, height / 2, height / 2)
        p.setPen(QColor(theme.TEXT))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    # Mouse and keyboard --------------------------------------------------------------------

    def _takes_sprig(self, event) -> bool:
        from sprigcast.app.library import SPRIG_MIME

        return self.editable and not self.twin and self.scene is not None and event.mimeData().hasFormat(SPRIG_MIME)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._takes_sprig(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        self.dragEnterEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        from sprigcast.app.library import SPRIG_MIME

        if not self._takes_sprig(event):
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self.sprig_dropped.emit(self.canvas_id, bytes(event.mimeData().data(SPRIG_MIME)).decode())

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.twin:
            if event.button() == Qt.MouseButton.LeftButton:
                self.swap_requested.emit(self.canvas_id)
            return
        hint = self._hint_button_rect if self.hint is not None and self.hint_button else None
        if hint is not None and event.button() == Qt.MouseButton.LeftButton and hint.contains(event.position()):
            self.hint_clicked.emit(self.canvas_id)
            return
        bar = self._zoom_bar_at(event.position()) if event.button() == Qt.MouseButton.LeftButton else None
        if bar is not None:
            if bar == "fit":
                self._scaling_menu(self.mapToGlobal(self._zoom_bar()["fit"].topLeft().toPoint()))
            elif not self.zoom_locked:  # locked: the lock in the top bar (or the scaling menu) lets go
                self.zoom_at(1.25 if bar == "in" else 1 / 1.25)
            return
        quick = self._quick_at(event.position()) if event.button() == Qt.MouseButton.LeftButton else None
        if quick is not None:
            self._quick_click(quick)
            return
        middle = event.button() == Qt.MouseButton.MiddleButton
        can_pan = self.editable and not self.zoom_locked and (self.zoom != 1.0 or not self.pan.isNull())
        if (middle or (self._space_down and event.button() == Qt.MouseButton.LeftButton)) and can_pan:
            self._panning = event.position() - self.pan  # pan the zoomed canvas
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == Qt.MouseButton.RightButton and self.scene is not None and self.editable:
            index = edit.hit_test(self.scene.items, self.sizes, self.to_canvas(event.position()))
            if index != self.selected_index:
                self.selected_index = index
                self.selected.emit(self.canvas_id, -1 if index is None else index)
                self.update()
            self.menu_requested.emit(self.canvas_id, -1 if index is None else index,
                                     event.globalPosition().toPoint())
            return
        if event.button() == Qt.MouseButton.RightButton and not self.editable and not self.twin:
            self.menu_requested.emit(self.canvas_id, -1, event.globalPosition().toPoint())  # Live: projector menu
            return
        if event.button() != Qt.MouseButton.LeftButton or self.scene is None or not self.editable:
            return
        point = self.to_canvas(event.position())
        radius = HIT_PX / self._scale()
        selected = self._selected_item()
        if selected is not None and not selected[0].locked:
            item, size = selected
            corner = edit.handle_at(item, size, point, radius)
            if corner is not None:
                alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
                self._drag = ("crop" if alt != self.cropping() else "scale", corner, event.position(), item.model_copy())
                self._drag_prefs = snap_settings()  # resizing snaps too, read once per drag
                self._drag_others = None
                return
        index = edit.hit_test(self.scene.items, self.sizes, point)
        was = self.selected_index
        if was is not None and was != index and was in edit.hits(self.scene.items, self.sizes, point):
            index = was  # the picked leaf, though under another here: it stays picked (a drag moves it)
        # clicked on the picked leaf again: once let go without moving, the leaf under it is picked (_pick_under)
        self._cycle_at = point if index is not None and index == was else None
        self.selected_index = index
        self.selected.emit(self.canvas_id, -1 if index is None else index)
        if index is not None:
            self._drag = ("move", None, event.position(), self.scene.items[index].model_copy())
            self._drag_prefs = snap_settings()  # read once per drag, not on every mouse move
            self._drag_others = None
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._panning is not None:
            self.pan = event.position() - self._panning
            self.update()
            return
        if self._drag is None:
            quick = self._quick_at(event.position())
            if quick != self._quick_hover:
                self._quick_hover = quick
                self.update()
            if quick is not None:
                selected = self._selected_item()
                if quick == "bar" or selected is None:
                    self.unsetCursor()
                    self.setToolTip("")
                    return
                from sprigcast.app import quick_bar

                self.setCursor(Qt.CursorShape.PointingHandCursor)
                tip = quick_bar.tooltip(quick, selected[0].locked, self.cropping())
                if self.toolTip() != tip:
                    self.setToolTip(tip)
                return
            bar = self._zoom_bar_at(event.position())
            if bar != getattr(self, "_zoom_hover", None):
                self._zoom_hover = bar
                self.update()
            if bar is not None:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                return
            self._update_cursor(event.position())
            return
        selected = self._selected_item()
        if selected is None:
            return
        item, size = selected
        mode, corner, start_pos, start_item = self._drag
        point = self.to_canvas(event.position())
        if mode == "move":
            scale = self._scale()
            delta = ((event.position().x() - start_pos.x()) / scale, (event.position().y() - start_pos.y()) / scale)
            prefs = getattr(self, "_drag_prefs", None) or snap_settings()
            off = not prefs["enabled"] or event.modifiers() & Qt.KeyboardModifier.ControlModifier
            snap = 0.0 if off else prefs["distance"] / scale
            if prefs["sources"] and getattr(self, "_drag_others", None) is None:
                self._drag_others = self._other_rects(item)  # the others stay put while this one moves
            others = (self._drag_others if prefs["sources"] else []) + (self._snap_rects() if prefs["edges"] else []) \
                + self._margin_rects(prefs)
            thirds = prefs.get("thirds", False)
            edit.move(item, start_item, size, delta, self._bounds(), snap,
                      edges=prefs["edges"], center=prefs["center"], others=others, thirds=thirds)
            self._guides = edit.snap_guides(item, size, self._bounds(), edges=prefs["edges"],
                                            center=prefs["center"], others=others, thirds=thirds) if snap else []
            self._even = edit.even_marks(item, size, self._drag_others or []) \
                if snap and prefs["sources"] else []
        elif mode == "scale":
            keep = self.keep_aspect != bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if self.reflows(item.source):
                keep = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)  # free; Shift keeps the shape
            prefs = getattr(self, "_drag_prefs", None) or snap_settings()
            off = not prefs["enabled"] or event.modifiers() & Qt.KeyboardModifier.ControlModifier
            snap = 0.0 if off else prefs["distance"] / self._scale()
            if prefs["sources"] and getattr(self, "_drag_others", None) is None:
                self._drag_others = self._other_rects(item)
            others = (self._drag_others if prefs["sources"] else []) + (self._snap_rects() if prefs["edges"] else []) \
                + self._margin_rects(prefs)
            edit.snap_resize(item, start_item, size, corner, point, self._bounds(), snap, keep_aspect=keep,
                             edges=prefs["edges"], center=prefs["center"], others=others)
            self._guides = edit.snap_guides(item, size, self._bounds(), edges=prefs["edges"],
                                            center=prefs["center"], others=others) if snap else []
        else:
            edit.crop_from_corner(item, start_item, size, corner, point)
        self.edited.emit(self.canvas_id, False)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._panning is not None:
            self._panning = None
            self.unsetCursor()
            return
        if self._drag is not None and event.button() == Qt.MouseButton.LeftButton:
            moved = event.position() != self._drag[2]
            mode = self._drag[0]
            self._drag = None
            if moved and mode == "scale":
                self._reflow_selected()
            if getattr(self, "_guides", None):
                self._guides = []
                self.update()
            if moved:
                self.edited.emit(self.canvas_id, True)
            elif mode == "move" and getattr(self, "_cycle_at", None) is not None:
                from PySide6.QtCore import QTimer
                from PySide6.QtWidgets import QApplication

                # after a double-click's wait, so a double-click still opens the sprig it's on
                at = self._cycle_at
                QTimer.singleShot(QApplication.doubleClickInterval(), self, lambda: self._pick_under(at))
            self.update()  # the quick bar comes back where the leaf was let go
        self._cycle_at = None if self._drag is None else getattr(self, "_cycle_at", None)

    def _pick_under(self, point) -> None:
        """(user 2026-12-16) The picked leaf clicked again: the leaf under it there is picked, round to the top
        again after the bottom one, so a big page can't hide a small leaf (design apps do this; OBS doesn't)."""
        if getattr(self, "_cycle_cancelled", False) or self.scene is None or self._drag is not None:
            self._cycle_cancelled = False
            return
        index = edit.next_under(self.scene.items, self.sizes, point, self.selected_index)
        if index is None or index == self.selected_index:
            return
        self.selected_index = index
        self.selected.emit(self.canvas_id, index)
        self.update()

    def _reflow_selected(self) -> None:
        """A leaf that lays itself out (Chat) let go after a handle drag: the size it was dragged to becomes its own
        Width and Height at 100%, so its lines lay out again, sharp, rather than the picture stretching."""
        selected = self._selected_item()
        if selected is None:
            return
        item, size = selected
        if not self.reflows(item.source) or item.bounded or any(item.crop) or not size[0] or not size[1]:
            return  # (a cropped one keeps stretching: what's cut off depends on its old size)
        w, h = (round(v) for v in item.drawn_size(size))
        if w < 8 or h < 8 or (abs(item.scale - 1) < 1e-6 and abs(item.sy - 1) < 1e-6):
            return
        item.scale, item.scale_y = 1.0, None
        self.sizes[item.source] = (w, h)  # the box stays where it was let go until the new picture comes
        self.reflowed.emit(self.canvas_id, item.source, w, h)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._quick_hover is not None:
            self._quick_hover = None
            self.update()
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self._cycle_cancelled = True  # a double-click opens; it doesn't pick the leaf underneath
        if event.button() != Qt.MouseButton.LeftButton or self.scene is None or not self.editable:
            return
        quick = self._quick_at(event.position())
        if quick is not None:  # a quick second click on the bar is another click, not "open"
            if quick not in ("align", "bar"):
                self._quick_click(quick)
            return
        index = edit.hit_test(self.scene.items, self.sizes, self.to_canvas(event.position()))
        if self.inner is not None and index is not None:
            return  # inside the part: an ordinary click
        self._drag = None
        self.opened.emit(self.canvas_id, -1 if index is None else index)

    def wheelEvent(self, event) -> None:  # noqa: N802
        """Build: Ctrl+wheel zooms at the mouse (in past fit and out below it); Shift+wheel moves sideways. The
        wheel alone does nothing (user, 2026-11-20: scrolling zoomed the canvas by accident). Middle-drag or
        Space+drag moves around. Locked, or in Live, nothing zooms."""
        if self.twin or not self.editable:
            super().wheelEvent(event)
            return
        delta = event.angleDelta()
        steps = delta.y() / 120 or delta.x() / 120
        if not steps:  # a touchpad may send only pixels
            pixels = event.pixelDelta()
            steps = (pixels.y() or pixels.x()) / 40
        # The event's own keys, plus the keys held right now: on the PC a Ctrl held while a wheel turn came in
        # did not always show in the event (PC check of #787), so Ctrl+wheel stayed at the same zoom.
        mods = event.modifiers() | QGuiApplication.queryKeyboardModifiers()
        if self.zoom_locked or not mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            event.ignore()
            return
        if mods & Qt.KeyboardModifier.ControlModifier:
            self.zoom_at(1.15 ** steps, event.position())
        else:
            self.pan += QPointF(steps * 80, 0)
            self.update()

    # A touchpad pinch zooms Build's view. Watched by a small filter only while this view can be edited: a Python
    # event() here ran for every event of every preview (each frame's paint, a pop-up's deactivation), and
    # comparing the event's type through Python's enum showed up as Settings' open on the PC (108 ms, sweep 13).
    @property
    def editable(self) -> bool:
        return self._editable

    @editable.setter
    def editable(self, on: bool) -> None:
        self._editable = bool(on)
        self._watch_pinch()

    @property
    def twin(self) -> bool:
        return self._twin

    @twin.setter
    def twin(self, on: bool) -> None:
        self._twin = bool(on)
        self._watch_pinch()

    def _watch_pinch(self) -> None:
        want = getattr(self, "_editable", False) and not getattr(self, "_twin", False)
        pinch = getattr(self, "_pinch", None)
        if want and pinch is None:
            self._pinch = _Pinch(self)
            self.installEventFilter(self._pinch)
        elif not want and pinch is not None:
            self.removeEventFilter(pinch)
            pinch.deleteLater()
            self._pinch = None

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down = False
        super().keyReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        ctrl = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        if event.key() == Qt.Key.Key_Space:
            self._space_down = True  # Space + drag pans, like design tools
            return
        if ctrl and event.key() == Qt.Key.Key_0:
            self.fit_view()
            return
        if ctrl and event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal) and self.editable:
            self.zoom_at(1.25)
            return
        if ctrl and event.key() == Qt.Key.Key_Minus and self.editable:
            self.zoom_at(1 / 1.25)
            return
        if event.key() == Qt.Key.Key_Escape and self.inner is not None:
            self.opened.emit(self.canvas_id, -1)
            return
        if event.key() == Qt.Key.Key_Escape and self.cropping():
            self._crop_index = None  # Esc ends the quick bar's Crop first
            self.update()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.back_requested.emit()
        selected = self._selected_item() if self.editable else None
        steps = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        if selected is None or event.key() not in steps:
            super().keyPressEvent(event)
            return
        dx, dy = steps[event.key()]
        factor = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        edit.nudge(selected[0], dx * factor, dy * factor)
        self.edited.emit(self.canvas_id, True)
        import time as _time
        from PySide6.QtCore import QTimer

        self._nudged_at = _time.monotonic()  # the X/Y pill shows a moment after each nudge
        QTimer.singleShot(int(NUDGE_PILL_S * 1000) + 50, self, self.update)
        self.update()

    def _update_cursor(self, pos: QPointF) -> None:
        if self.twin:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            return
        if self.scene is None or not self.editable:
            self.unsetCursor()
            return
        point = self.to_canvas(pos)
        selected = self._selected_item()
        if selected is not None:
            corner = None if selected[0].locked else edit.handle_at(selected[0], selected[1], point,
                                                                     HIT_PX / self._scale())
            if corner is not None:
                shapes = {0: Qt.CursorShape.SizeFDiagCursor, 3: Qt.CursorShape.SizeFDiagCursor,
                          1: Qt.CursorShape.SizeBDiagCursor, 2: Qt.CursorShape.SizeBDiagCursor,
                          4: Qt.CursorShape.SizeHorCursor, 5: Qt.CursorShape.SizeHorCursor,
                          6: Qt.CursorShape.SizeVerCursor, 7: Qt.CursorShape.SizeVerCursor}
                self.setCursor(shapes[corner])
                tip = "Drag to resize · hold Alt to crop · Shift flips aspect lock"
                if self.toolTip() != tip:
                    self.setToolTip(tr(tip))
                return
        index = edit.hit_test(self.scene.items, self.sizes, point)
        if index is not None:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.unsetCursor()
        name = self.part_names.get(self.scene.items[index].source) if index is not None else None
        hint = f"{name}: {a(PART)}. Double-click to edit it here." if name and self.inner is None else ""
        if hint != self.toolTip():
            self.setToolTip(tr(hint))
