"""Critter Faces' gallery (user 2026-12-24: "set it up like a store or similar that show how it looks the name tapping
enables and disables", "also a preview windows"), opened from its page in Tools > Plugins.

    ┌ Preview ──────────┐  [All] [Beauty] [Critters] [Face Paint] [Wear] [Holidays] [Fruit]
    │ your camera, live │  Critters
    └ Bunny + Fresh ────┘  [picture] [picture] [picture] [picture]
    ┌ Fine-Tune ────────┐   Sloth     Bunny ✓   Bear Cub   Fox
    │ Beauty, Size, ... │  Face Paint ...
    └───────────────────┘                                                     [Take All Off] [Done]

A tap puts a filter on right away, another tap takes it off; one filter and one beauty look can be on together. The
Preview is what's on air, cut close to the face (the whole camera for a fruit), a few times a second and only while the window is open; with
no camera to show (or Critter Faces not in the bloom on air) it's the plugin's own stand-in wearing the same.

The filters, their pictures and the settings are the plugin's (store/critter_faces.py): this window shows and changes
them. Tile pictures are drawn one at a time after the window is up, once a run.
"""

from __future__ import annotations

import logging
import sys
import time
from typing import Any

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import PRIMARY_PILL, CardDialog, screen_room, section
from sprigcast.app.media_dialog import Choice
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

KIND = "critter_faces"
WIDTH = 1100
LEFT_W = 340
TILE_W, TILE_H, NAME_H = 150, 150, 34  # the least width; a tile's height, and its name's part
GAP = 10
LOOK_MS = 200  # the Preview's pace: 5 pictures a second
SHOWN_FOR_S = 1.0  # the camera was drawn this lately: it's on, so its picture is the Preview
PICTURES: dict[str, QImage] = {}  # filter -> its tile picture, drawn once a run
BACKGROUNDS = (("black", "Black"), ("green", "Green"), ("blue", "Blue"), ("room", "My Room"))


def _value_box(fmt, value: int, widest: str) -> QLabel:
    from sprigcast.app.sound_pop import VALUE_BOX, _value_width

    box = QLabel(fmt(value))
    box.setStyleSheet(f"QLabel {{ {VALUE_BOX} }} QLabel:disabled {{ color: {theme.LABEL}; }}")
    box.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)  # (as the sound pop-up's)
    box.setFixedWidth(_value_width(widest))  # one width for all: the sliders line up
    return box


def _slider(low: int, high: int, value: float, fmt, name: str = "") -> tuple[QWidget, QSlider]:
    """fmt(value) is what its box says."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(14)
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(low, high)
    slider.setValue(int(round(value)))
    slider.setAccessibleName(name)
    label = _value_box(fmt, slider.value(), "3000 ms")
    slider.valueChanged.connect(lambda v: label.setText(fmt(v)))
    layout.addWidget(slider, 1)
    layout.addWidget(label)
    return row, slider


def plugin():
    """The Critter Faces plugin's module (added from the store, so never imported by name), or None."""
    from sprigcast.app.plugins_window import tool_class

    tool = tool_class(KIND)
    return sys.modules.get(tool.__module__) if tool is not None else None


def worn_on(camera_id: str) -> bool:
    """Critter Faces is added, on, and worn on this camera leaf: its "cameras" (none picked: every camera), read
    through the plugin's own settings, which also turn an older single "camera" into the list. (user 01-02: "need a
    way when i set it to a sprig that i can access easily") Camera sprigs show a way to the gallery while this is so."""
    from sprigcast.app.plugins_window import tool_class

    tool = tool_class(KIND)
    if tool is None:
        return False
    try:
        values = {**(getattr(tool, "defaults", None) or {}), **(tool.load_settings() or {})}
    except Exception:  # noqa: BLE001 (its settings unreadable: no way shown, nothing else changes)
        return False
    key = getattr(tool, "on_key", None)
    if key and not values.get(key):
        return False
    cameras = [str(c) for c in (values.get("cameras") or [])]
    return not cameras or str(camera_id) in cameras


def close_up(face: dict, part: tuple[int, int, int, int], w: int, h: int, shape: float,
             gaps: float = 8.0) -> tuple[int, int, int, int]:
    """The camera's part cut closer round the face, `shape` wide for 1 high; gaps: how high it is, in gaps between the
    eyes (8 leaves room for ears and hats)."""
    x, y, pw, ph = part
    (ax, ay), (bx, by) = face["eyes"]
    gap = max(1.0, ((ax - bx) ** 2 * w * w + (ay - by) ** 2 * h * h) ** 0.5)
    high = min(ph, pw / shape, max(120.0, gap * gaps))
    wide = high * shape
    left = min(max(x, (ax + bx) / 2 * w - wide / 2), x + pw - wide)
    top = min(max(y, (ay + by) / 2 * h - high * 0.5), y + ph - high)
    return round(left), round(top), round(wide), round(high)


class _Got(QObject):
    """Carries a picture from the engine's thread to the window's."""

    picture = Signal(object)


class PreviewBox(QWidget):
    """The Preview's picture: whole, in the middle of a dark stage with round corners."""

    def __init__(self, high: int):
        super().__init__()
        self.setFixedHeight(high)
        self.setAccessibleName(tr("Preview"))
        self.image = QImage()

    def show_image(self, image: QImage) -> None:
        self.image = image
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 14, 14)
        p.setClipPath(clip)
        _stage(p, r)
        if not self.image.isNull():
            k = min(r.width() / self.image.width(), r.height() / self.image.height())
            w, h = self.image.width() * k, self.image.height() * k
            p.drawImage(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self.image)
        p.setClipping(False)
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 14, 14)
        p.end()


def _stage(p: QPainter, r: QRectF) -> None:
    """The dark leaf-green backdrop the look tiles have, in every theme: it's what viewers see behind it."""
    sky = QLinearGradient(r.topLeft(), r.bottomRight())
    sky.setColorAt(0, QColor("#35584a"))
    sky.setColorAt(1, QColor("#16261e"))
    p.fillRect(r, sky)


class FilterTile(QAbstractButton):
    """One filter: how it looks, its name, and a tick while it's on."""

    def __init__(self, key: str, name: str):
        super().__init__()
        self.key = key
        self.setText(tt(name))
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(TILE_W, TILE_H)
        self.setFixedHeight(TILE_H)
        self.setAccessibleName(tt(name))
        self.toggled.connect(self._tip)
        self._tip(False)

    def _tip(self, on: bool) -> None:
        self.setToolTip(tr("Tap to take it off") if on else tr("Tap to put it on"))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(TILE_W, TILE_H)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        outline = QPainterPath()
        outline.addRoundedRect(r, 14, 14)
        p.setClipPath(outline)
        shot = QRectF(r.left(), r.top(), r.width(), r.height() - NAME_H)
        _stage(p, shot)
        image = PICTURES.get(self.key)
        if image is not None and not image.isNull():
            k = max(shot.width() / image.width(), shot.height() / image.height())  # fills it; its middle shows
            w, h = image.width() * k, image.height() * k
            p.drawImage(QRectF(shot.center().x() - w / 2, shot.center().y() - h / 2, w, h), image)
        strip = QRectF(r.left(), shot.bottom(), r.width(), NAME_H)
        p.fillRect(strip, QColor(theme.SELECT_BG if on else theme.RAISED))
        font = QFont(self.font())
        font.setPixelSize(14)
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        words = p.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, int(strip.width() - 20))
        p.drawText(strip, Qt.AlignmentFlag.AlignCenter, words)
        p.setClipping(False)
        if on:
            edge, width = QColor(theme.ACCENT), 2.5
        elif self.underMouse():
            edge, width = QColor(theme.ACCENT).darker(140), 1.5
        else:
            edge, width = QColor(theme.BUTTON_RIM), 1.5
        p.setPen(QPen(edge, width))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 14, 14)
        if on:  # a tick on a round of the accent, so it isn't told by colour alone
            spot = QRectF(r.right() - 32, r.top() + 8, 24, 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(spot)
            pen = QPen(QColor(theme.ACCENT_TEXT), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin)
            tick = QPainterPath()
            tick.moveTo(spot.left() + 7, spot.top() + 12.5)
            tick.lineTo(spot.left() + 10.5, spot.top() + 16)
            tick.lineTo(spot.left() + 17, spot.top() + 8.5)
            p.strokePath(tick, pen)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 11, 11)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


def _words(text: str, size: int = 13, colour: str = "", weight: int = 700) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {colour or theme.LABEL}; font-size: {size}px; font-weight: {weight}; background: transparent;")
    return label


class FaceFiltersWindow(CardDialog):
    """The gallery."""

    def __init__(self, parent: QWidget | None = None, host=None, cf=None):
        host = host if host is not None else parent
        room = screen_room(parent) if parent is not None else None
        free = room.width() - 16 if room is not None and not room.isEmpty() else WIDTH
        wide = max(760, min(WIDTH, free))
        super().__init__("Filter Gallery", parent, width=wide)
        self.add_close()
        self._cross.hide()  # Done is the way out: one, not two
        self.cf = cf if cf is not None else plugin()
        self.host = host
        self.engine = getattr(host, "engine", None)
        high = room.height() if room is not None and not room.isEmpty() else 1000
        self.short = high < 860
        self._waiting = False
        self._live_at = float("-inf")
        self._example: tuple | None = None
        self._cut: tuple[int, int, int, int] | None = None  # the close-up last shown: it stays until the face has moved
        self.got = _Got()
        self.got.picture.connect(self._take)

        left_w = LEFT_W if wide >= 1000 else 280
        # the card's sides, the gap between the columns, the scroll bar
        inside = wide - 40 - 48 - 16 - left_w - 14
        self.across = max(2, (inside + GAP) // (TILE_W + GAP))
        cols = QHBoxLayout()
        cols.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(self._preview_card(left_w))
        left.addWidget(self._tune_card(left_w))
        left.addStretch(1)
        cols.addLayout(left)
        cols.addLayout(self._gallery(max(330, min(620, high - 250))), 1)
        self.body.addLayout(cols)

        done = self.add_buttons("Done", cancel=None, close=True)
        done.setAutoDefault(False)
        self.off = QPushButton(tt("Take All Off"))
        self.off.setStyleSheet(PRIMARY_PILL + theme.CANCEL_COLORS)
        self.off.setToolTip(tr("No filter and no beauty look (a viewer's pick goes too)"))
        self.off.setAutoDefault(False)
        self.off.setCursor(Qt.CursorShape.PointingHandCursor)
        self.off.clicked.connect(self.all_off)
        self.button_row.insertWidget(self.button_row.count() - 1, self.off)
        self.note = _words("", 13, theme.MUTED)
        self.button_row.insertWidget(0, self.note, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_MS)
        self._timer.timeout.connect(self.look)
        self._timer.start()
        self._to_draw = [key for key in self.tiles if key not in PICTURES]
        self._draw = QTimer(self)  # a tile a turn, so the window is up at once and never held
        self._draw.setInterval(0)
        self._draw.timeout.connect(self._draw_one)
        if self._to_draw:
            self._draw.start()
        self.refresh()
        self.look()

    # Its parts -------------------------------------------------------------------------------------------------

    def _preview_card(self, wide: int) -> QFrame:
        frame, box = section(tt("Preview"), 8)
        frame.setFixedWidth(wide)
        self.preview = PreviewBox(150 if self.short else 210)
        box.addWidget(self.preview)
        self.on_words = _words("", 15, theme.TEXT_BRIGHT, 900)
        self.on_words.setWordWrap(True)
        box.addWidget(self.on_words)
        self.where = _words("")
        self.where.setWordWrap(True)
        box.addWidget(self.where)
        return frame

    def _tune_card(self, wide: int) -> QFrame:
        frame, box = section(tt("Fine-Tune"), 8)
        frame.setFixedWidth(wide)
        s = self.settings()
        self.sliders: dict[str, Any] = {}
        self.tuning: dict[str, tuple[QWidget, QWidget]] = {}  # shown only while they change something
        for key, name, low, high in (("size", "Filter Size", 60, 160), ("beauty_amount", "Beauty Strength", 0, 100)):
            words = _words(tt(name))
            box.addWidget(words)
            row, slider = _slider(low, high, float(s.get(key, 100)), lambda v: f"{v}%", tt(name))
            slider.valueChanged.connect(lambda v, key=key: self.change(key, v))
            self.sliders[key] = slider
            box.addWidget(row)
            self.tuning[key] = (words, row)
        words = _words(tt("Behind the Fruit"))
        box.addWidget(words)
        self.behind = Choice(BACKGROUNDS, s.get("background", "black"), pill=True)
        self.behind.group.idClicked.connect(lambda i: self.change("background", BACKGROUNDS[i][0]))
        box.addWidget(self.behind)
        self.tuning["background"] = (words, self.behind)
        self.tune = frame
        return frame

    def _gallery(self, high: int) -> QVBoxLayout:
        side = QVBoxLayout()
        side.setSpacing(12)
        groups = [("Beauty", self.cf.BEAUTY), *self.cf.GALLERY]
        self.kinds = Choice([("", "All")] + [(title, title) for title, _ in groups], "", pill=True, stretch=False)
        self.kinds.group.idClicked.connect(lambda _i: self.show_kind(self.kinds.value()))
        side.addWidget(self.kinds)
        page = QWidget()
        page.setObjectName("facePage")
        page.setStyleSheet("#facePage { background: transparent; }")
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 8, 0)
        column.setSpacing(10)
        self.tiles: dict[str, FilterTile] = {}
        self.shelves: dict[str, QWidget] = {}
        for title, pairs in groups:
            shelf = QWidget()
            inner = QVBoxLayout(shelf)
            inner.setContentsMargins(0, 0, 0, 6)
            inner.setSpacing(8)
            words = _words(tt(title), 16, theme.TEXT_BRIGHT, 900)
            head = QHBoxLayout()
            head.setSpacing(10)
            head.addWidget(words)
            if title == "Beauty":
                head.addWidget(_words(tr("Goes with any filter but the fruit"), 13, theme.MUTED))
            head.addStretch(1)
            inner.addLayout(head)
            grid = QGridLayout()
            grid.setSpacing(GAP)
            for i, (key, name) in enumerate(pairs):
                tile = self.tiles[key] = FilterTile(key, name)
                tile.clicked.connect(lambda _on=False, key=key: self.tap(key))
                grid.addWidget(tile, i // self.across, i % self.across)
            for c in range(self.across):
                grid.setColumnStretch(c, 1)
            inner.addLayout(grid)
            self.shelves[title] = shelf
            column.addWidget(shelf)
        column.addStretch(1)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setStyleSheet("QScrollArea { background: transparent; }")
        self.area.viewport().setStyleSheet("background: transparent;")
        self.area.setWidget(page)
        self.area.setFixedHeight(high)
        side.addWidget(self.area)
        return side

    def show_kind(self, title: str) -> None:
        for name, shelf in self.shelves.items():
            shelf.setVisible(not title or name == title)
        self.area.verticalScrollBar().setValue(0)

    def _draw_one(self) -> None:
        if not self._to_draw:
            self._draw.stop()
            return
        key = self._to_draw.pop(0)
        try:
            PICTURES[key] = self.cf.tile(key)
        except Exception:  # noqa: BLE001 (a tile without its picture still has its name)
            log.exception("filter gallery: %s couldn't be pictured", key)
            PICTURES[key] = QImage()
        self.tiles[key].update()

    # The tool's settings (the plugin keeps them: Tools > Plugins shows the same ones) ----------------------------

    def settings(self) -> dict:
        return self.cf.settings()

    def change(self, key: str, value: Any) -> None:
        if self.settings().get(key) == value:
            return
        self.cf.change(key, value)  # saved, and on the camera right away
        self.refresh()

    def tap(self, key: str) -> None:
        """On, or off when it's the one on."""
        setting = "beauty" if key in dict(self.cf.BEAUTY) else "filter"
        self.change(setting, "" if self.settings().get(setting) == key else key)
        self.refresh()

    def all_off(self) -> None:
        with self.cf._LOCK:
            self.cf.PICK.clear()
        self.change("filter", "")
        self.change("beauty", "")
        self.refresh()

    def refresh(self) -> None:
        s = self.settings()
        name, beauty = str(s.get("filter") or ""), str(s.get("beauty") or "")
        for key, tile in self.tiles.items():
            tile.setChecked(key in (name, beauty))
        on = [n for n in (dict(self.cf.FILTERS).get(name), dict(self.cf.BEAUTY).get(beauty)) if n]
        self.on_words.setText(" + ".join(tt(n) for n in on) if on else tt("Nothing On"))
        fruit = name in self.cf.FRUIT
        shown = {"size": bool(name), "beauty_amount": bool(beauty) and not fruit, "background": fruit}
        for key, parts in self.tuning.items():
            for part in parts:
                part.setVisible(shown[key])
        self.tune.setVisible(any(shown.values()))
        self.off.setEnabled(bool(on))
        words = ""
        if beauty and fruit:
            words = tr("The beauty look comes back when the fruit is off.")
        elif beauty and self.engine is not None and not self.cf.beauty_can():
            words = tr("Beauty looks need a newer SprigCast engine on this computer.")
        self.note.setText(words)

    # The Preview -----------------------------------------------------------------------------------------------

    def look(self) -> None:
        """What's on air, cut to the camera, while Critter Faces is on it; else the stand-in."""
        now = time.monotonic()
        with self.cf._LOCK:
            pick = dict(self.cf.PICK) if self.cf.PICK and now < self.cf.PICK["until"] else {}
        camera, face = self.cf.camera_shown()
        if camera and self.engine is not None and hasattr(self.engine, "grab_source") \
                and now - self.cf.SEEN["at"] < SHOWN_FOR_S and not self._waiting:
            self._grab(camera, face)
        live = now - self._live_at < 1.5
        if not live:
            self._show_example()
        words = tr("Your camera, as viewers see it") if live else \
            tr("An example. Your camera shows here while it is on.")
        if pick:
            words = tr("{name}'s pick is on: {filter}. Yours comes back in {n} s.", name=pick.get("by") or tr("A viewer"),
                       filter=tt(self.cf.NAMES.get(pick["name"], "")), n=max(1, round(pick["until"] - now)))
        if self.where.text() != words:
            self.where.setText(words)
        if not self.off.isEnabled() and pick:
            self.off.setEnabled(True)

    def _grab(self, camera: str, face: dict | None) -> None:
        """The camera's own picture with the filter on it (the engine draws both together), cut close round the face."""
        got = self.got
        whole = face is None or self.settings().get("filter") in self.cf.FRUIT or bool(self.cf.PICK)
        gaps = 8.0 if self.settings().get("filter") else 5.0  # a beauty look alone: closer still
        shape = self.preview.width() / max(1, self.preview.height())

        def back(picture) -> None:  # the engine's thread: only the face's part is copied
            image = None
            if picture is not None and getattr(picture, "ndim", 0) == 3 and picture.shape[0] and picture.shape[1]:
                part = (0, 0, picture.shape[1], picture.shape[0])  # (a face's points are parts of the camera's picture)
                if not whole:
                    part = self._steady(close_up(face, part, picture.shape[1], picture.shape[0], shape, gaps))
                x, y, w, h = part
                cut = picture[y:y + h, x:x + w, :4].copy()
                image = QImage(cut.tobytes(), cut.shape[1], cut.shape[0], cut.shape[1] * 4,
                               QImage.Format.Format_RGBX8888).copy()
            got.picture.emit(image)

        self._waiting = True
        try:
            self.engine.grab_source(camera, back, limit=1280)
        except Exception:  # noqa: BLE001 (a preview never gets in the way)
            self._waiting = False
            log.debug("filter gallery: no picture of the camera", exc_info=True)

    def _steady(self, cut: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """The last close-up while the face is still well inside it, so the Preview doesn't follow every nod."""
        was = self._cut
        if was is not None and max(abs(cut[0] - was[0]), abs(cut[1] - was[1])) < was[3] * 0.12 \
                and abs(cut[3] - was[3]) < was[3] * 0.2:
            return was
        self._cut = cut
        return cut

    def _take(self, image) -> None:
        self._waiting = False
        if image is not None:
            self._live_at = time.monotonic()
            self._example = None
            self.preview.show_image(image)

    def _show_example(self) -> None:
        s = self.settings()
        key = tuple(s.get(k) for k in ("filter", "beauty", "size", "background"))
        if key == self._example:
            return
        self._example = key if self.cf.ARTWORK.info() else None  # (its pictures still coming: drawn again)
        try:
            image = self.cf.CritterFaces.sample(s, 0.5)
            k = image.width() / self.cf.W
            self.preview.show_image(image.copy(*(round(v * k) for v in (330, 80, 1260, 880))))  # the stand-in, close
        except Exception:  # noqa: BLE001
            log.exception("filter gallery: the example couldn't be drawn")

    def done(self, result: int) -> None:  # noqa: D401 (Qt naming)
        self._timer.stop()
        self._draw.stop()
        super().done(result)


def open_face_filters(window) -> FaceFiltersWindow | None:
    """The gallery, beside the main window (and Voices, open with it: user 12-27 "voice and filter ... go hand in
    hand"). None when the plugin isn't added."""
    from sprigcast.app.modal import alongside

    if plugin() is None:
        return None
    return alongside("filter gallery", lambda: FaceFiltersWindow(window, host=window))
