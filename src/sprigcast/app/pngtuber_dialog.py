"""The PNGtuber's settings, as one rounded card with three parts (user 2026-11-25):

    ╭ PNGtuber ──────────────────────────────────────╮
    │ Pictures                                       │
    │  Folder [ Sloth (built in)          ] [Browse] │
    │  [Idle] [Talk] [Half] [Yell] [Blink] [Sleep]   │  pictures, click one to pick your own
    │  Outfits  (Sloth) (Cozy)  [+ Save as outfit]   │
    │ Voice                                          │
    │  Mic [ Auto (your mic)                 ⌄ ]     │
    │  ▕████████▏····|·········|···▕  live level     │  the two marks are Talks and Yells
    │  Talks above ───●──── -38 dB                   │
    │  Yells above ──────●─ -12 dB                   │
    │  Hold, Naps after                              │
    │ Motion                                         │
    │  Bounce (Hop) (Squash) (Off)   Strength ──●──  │
    │  Idle sway ○   Shake on yell ●   Blink ●       │
    │  Try  (Hop) (Sparkle) (Shake)                  │
    │                              Cancel   [Save]   │
    ╰────────────────────────────────────────────────╯

values() gives the settings, the same keys as store/pngtuber.py PngtuberSource.defaults.
The plugin's own module is used (tuber_module), so its rules for pictures are the ones the card shows.
"""

from __future__ import annotations

import threading

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, combo
from sprigcast.app.card import section as card_section
from sprigcast.app.live_stage import Switch
from sprigcast.core.lang import tr, tt

CHIP = theme.button_style(15, "7px 14px")
CHIP_ON = (f"QPushButton {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT}; border: 1.5px solid "
           f"{theme.ACCENT}; border-radius: 15px; padding: 7px 14px; font-weight: 700; }}")
LABEL_W = 118
PICTURE_FILTER = "Pictures (*.png *.gif *.webp *.apng)"
# The pictures you can give it, in the order they're shown. (state, label)
TILES = (("idle", "Idle"), ("talk", "Talk"), ("half", "Half open"), ("yell", "Yell"), ("blink", "Blink"),
         ("sleep", "Sleep"))
METER_LOW, METER_HIGH = -60.0, 0.0  # the meter's dB range
NAPS = (0, 30, 60, 120, 300, 600)  # Naps after: off, then seconds


def tuber_module():
    """The PNGtuber plugin as it runs (from the plugins folder), never a second copy of it."""
    import sys

    from sprigcast.core.source import source_class

    cls = source_class("pngtuber")
    if cls is None:
        from sprigcast.store import pngtuber  # not added (a test): the copy that ships with SprigCast

        return pngtuber
    return sys.modules[cls.__module__]


def _section(title: str) -> tuple[QFrame, QVBoxLayout]:
    return card_section(tr(title), 12)


def _label(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
    label.setFixedWidth(LABEL_W)
    return label


def _row(label: str, *widgets, stretch: bool = False) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addWidget(_label(tr(label)))
    for w in widgets:
        row.addWidget(w, 1 if isinstance(w, (QSlider, QLineEdit, QComboBox)) else 0)
    if stretch:
        row.addStretch(1)
    return row


class ValueSlider(QWidget):
    """A slider with its value written beside it (no number box to type in)."""

    changed = Signal()

    def __init__(self, low: float, high: float, value: float, step: float, show: Callable[[float], str],
                 boxed: bool = False):
        """boxed: (V1 mockup 52) the value in its own box, as wide as its widest value."""
        super().__init__()
        self.step, self.shown_as = step, show
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(low / step), round(high / step))
        self.slider.setValue(round(float(value) / step))
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.text = QLabel()
        self.text.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        self.text.setFixedWidth(64)
        self.text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if boxed:
            self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.text.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 700;"
                                    f" background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                                    " border-radius: 10px; padding: 0px 8px;")
            bold = QFont(self.text.font())
            bold.setPixelSize(15)
            bold.setWeight(QFont.Weight.Bold)
            from PySide6.QtGui import QFontMetrics

            self.text.setFixedSize(QFontMetrics(bold).horizontalAdvance(show(high)) + 8 * 2 + 2 + 6, 36)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.text)
        self.slider.valueChanged.connect(self._moved)
        self._moved()

    def _moved(self, *_) -> None:
        self.text.setText(self.shown_as(self.value()))
        self.changed.emit()

    def value(self) -> float:
        return round(self.slider.value() * self.step, 4)


class Meter(QWidget):
    """The voice's level now, with Talks above and Yells above marked on it: green past Talks, gold past Yells."""

    def __init__(self, level: Callable[[], float | None], on_level: Callable[[float | None], None] | None = None):
        super().__init__()
        self.level_now = level
        self.on_level = on_level
        self.talk_at, self.yell_at = -38.0, -12.0
        self.db: float | None = None
        self.setFixedHeight(18)
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        try:
            db = self.level_now()
        except Exception:  # noqa: BLE001 - the meter just rests
            db = None
        if db is not None and self.db is not None and db < self.db:
            db = max(db, self.db - 1.5)  # falls back gently, like a meter, instead of flickering
        if db != self.db:
            self.db = db
            self.update()
            if self.on_level is not None:
                self.on_level(db)

    def _x(self, db: float, width: float) -> float:
        return width * (min(METER_HIGH, max(METER_LOW, db)) - METER_LOW) / (METER_HIGH - METER_LOW)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 5, self.width(), 8)  # (mockup 51) a thin bar under the mic
        path = QPainterPath()
        path.addRoundedRect(r, 4, 4)
        p.fillPath(path, QColor(theme.BG))
        if self.db is not None:
            w = self._x(self.db, r.width())
            colour = theme.WARN if self.db >= self.yell_at else theme.ACCENT if self.db >= self.talk_at \
                else theme.MUTED
            p.save()
            p.setClipPath(path)
            p.fillRect(QRectF(0, r.top(), w, r.height()), QColor(colour))
            p.restore()
        for db, colour in ((self.talk_at, theme.ACCENT), (self.yell_at, theme.WARN)):
            x = self._x(db, r.width())
            p.fillRect(QRectF(x - 1, 1, 2, self.height() - 2), QColor(colour))
        p.end()


THUMB = 112  # (mockup 51) Quiet and Talking show big
_THUMBS: dict[tuple[str, int, int], QPixmap | None] = {}


def _thumb_key(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return str(path), stat.st_mtime_ns, stat.st_size


_DECODING = threading.Lock()


def _decode(path: str):
    """On a worker: the picture decoded at about tile size (a full decode of six pictures on the window's thread
    stalled it 346 ms opening the card on the PC, 2026-11-25). One at a time: two workers making their first
    QImageReader together load Qt's image plugins together, and that crashed (Linux CI exit 139, Fir 2026-12-19)."""
    with _DECODING:
        return _decode_one(path)


def _decode_one(path: str):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImageReader

    reader = QImageReader(path)
    size = reader.size()
    if size.isValid() and size.width() > 0 and size.height() > 0:
        reader.setScaledSize(size.scaled(QSize(THUMB * 2, THUMB * 2), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return None
    return image.scaled(THUMB, THUMB, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


class _Thumbs(QObject):
    """Tile pictures made on a worker and handed back to the window's thread."""

    done = Signal(object, object)  # key, QImage or None

    def __init__(self):
        super().__init__()
        self.waiting: dict[tuple, list] = {}
        self.done.connect(self._arrived)

    def get(self, path: Path, tile) -> QPixmap | None:
        key = _thumb_key(path)
        if key is None:
            return None
        if key in _THUMBS:
            return _THUMBS[key]
        if key not in self.waiting:
            self.waiting[key] = []
            from sprigcast.core import workers

            workers.run(lambda: self.done.emit(key, _decode(key[0])), name="pngtuber tile")
        self.waiting[key].append(tile)
        return None

    def _arrived(self, key, image) -> None:
        if len(_THUMBS) > 96:
            _THUMBS.clear()
        _THUMBS[key] = QPixmap.fromImage(image) if image is not None else None
        for tile in self.waiting.pop(key, []):
            try:
                if tile.want == key:
                    tile.picture = _THUMBS[key]
                    tile.update()
            except RuntimeError:  # the card closed first
                pass


_LOADER: _Thumbs | None = None


def _loader() -> _Thumbs:
    global _LOADER
    if _LOADER is None:
        _LOADER = _Thumbs()
    return _LOADER


class Tile(QAbstractButton):
    """One picture of the model: what it shows now (yours or the folder's), click to pick another, or drop a
    picture (or a whole folder) on it. (V1 mockups 51, 52) big ones for Quiet and Talking, small ones for the rest;
    the one showing on stream now is lit, an empty one says Drop or Pick."""

    dropped = Signal(str)

    def __init__(self, state: str, label: str, big: bool = False):
        super().__init__()
        self.state = state
        self.big = big
        self.path: Path | None = None  # picked here
        self.live = False  # the picture on stream now (Quiet or Talking)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(True)
        if big:
            self.setMinimumSize(140, 182)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.setMinimumSize(66, 102)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(tr("{label}: click to pick a picture, or drop one here", label=tt(label)))
        self.setAccessibleName(tr("{label} picture", label=tt(label)))
        self.name = label
        self.picture: QPixmap | None = None
        self.want: tuple | None = None  # the picture asked for (it's made on a worker)
        self.borrowed = False

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def show_picture(self, path: Path | None, borrowed: bool) -> None:
        self.want = _thumb_key(path) if path is not None else None
        self.picture = _loader().get(path, self) if path is not None else None
        self.borrowed = borrowed
        self.update()

    def set_live(self, live: bool) -> None:
        if live != self.live:
            self.live = live
            self.update()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        urls = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if urls:
            event.acceptProposedAction()
            self.dropped.emit(urls[0])

    def _empty(self) -> bool:
        if self.big and self.borrowed and self.path is None:  # (mockup 51) Quiet or Talking still to give
            return True
        return self.picture is None and (self.want is None or self.want in _THUMBS)

    def paintEvent(self, event) -> None:  # noqa: N802
        from sprigcast.app import icons

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        label_h = 30 if self.big else 26
        box = QRectF(1, 1, self.width() - 2, self.height() - label_h - 2)
        radius = 14 if self.big else 12
        path = QPainterPath()
        path.addRoundedRect(box, radius, radius)
        empty = self._empty()
        hover = self.underMouse()
        from sprigcast.app.leaf_pops import lit_fill

        lit = lit_fill()  # a soft green in Light (the dark pick colour is heavy on cream)
        if empty:
            p.fillPath(path, lit)
            pen = QPen(QColor(theme.ACCENT), 1.6, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawPath(path)
            mid = box.center()
            icons.paint_icon(p, QRectF(mid.x() - 11, mid.y() - 22, 22, 22), "upload-arrow", theme.ACCENT, 2.2)
            font = QFont(self.font())
            font.setPixelSize(13 if self.big else 11)
            font.setWeight(QFont.Weight.Bold)
            p.setFont(font)
            p.setPen(QColor(theme.ACCENT))
            p.drawText(QRectF(box.left(), mid.y() + 4, box.width(), 20), Qt.AlignmentFlag.AlignCenter,
                       tt("Drop or Pick"))
        else:
            p.fillPath(path, lit if self.live else QColor(theme.RAISED))
            p.setPen(QPen(QColor(theme.ACCENT if self.live else theme.MUTED if hover else theme.EDGE),
                          1.6 if self.live else 1))
            p.drawPath(path)
            if self.picture is not None:
                if self.borrowed:
                    p.setOpacity(0.35)
                side = min(box.width(), box.height()) - (36 if self.big else 16)
                pic = self.picture.size()
                scale = min(side / max(1, pic.width()), side / max(1, pic.height()))
                w, h = pic.width() * scale, pic.height() * scale
                p.drawPixmap(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), self.picture,
                             QRectF(0, 0, pic.width(), pic.height()))
                p.setOpacity(1.0)
        font = QFont(self.font())
        font.setPixelSize(14 if self.big else 12)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))  # crisp, even for a borrowed picture (its picture is what's dimmed)
        p.drawText(QRectF(0, box.bottom() + 2, self.width(), label_h), Qt.AlignmentFlag.AlignCenter, tt(self.name))
        p.end()


class Fold(QFrame):
    """(V1 mockups 51, 52) A card that opens and closes from its title: the title, what's inside in a few quiet
    words (while it's closed), and a chevron."""

    def __init__(self, title: str, hint: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.card import SECTION_NAME, SECTION_STYLE, section_title

        self.setObjectName(SECTION_NAME)
        self.setStyleSheet(SECTION_STYLE)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 12, 14)
        outer.setSpacing(10)
        self.head = QPushButton()
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setAutoDefault(False)
        self.head.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; }")
        self.head.setAccessibleName(tt(title))
        row = QHBoxLayout(self.head)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(section_title(tt(title)))
        self.hint = QLabel(tr(hint))
        self.hint.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 12px; font-weight: 700; background: transparent;")
        row.addWidget(self.hint)
        row.addStretch(1)
        self.chevron = QLabel()
        self.chevron.setStyleSheet("background: transparent;")
        row.addWidget(self.chevron)
        self.head.setMinimumHeight(30)
        outer.addWidget(self.head)
        self.content = QWidget()
        self.content.setStyleSheet("background: transparent;")
        self.box = QVBoxLayout(self.content)
        self.box.setContentsMargins(0, 0, 6, 0)
        self.box.setSpacing(10)
        outer.addWidget(self.content)
        self.head.clicked.connect(lambda: self.set_open(not self.content.isVisibleTo(self)))
        self.set_open(False)

    def is_open(self) -> bool:
        return not self.content.isHidden()

    def set_open(self, shown: bool) -> None:
        from sprigcast.app import icons

        self.content.setVisible(shown)
        self.hint.setVisible(not shown and bool(self.hint.text()))
        self.chevron.setPixmap(icons.icon("chevron-up" if shown else "chevron-down", theme.TEXT_BRIGHT, 16)
                               .pixmap(16, 16))
        window = self.window()
        if window is not None and window.isVisible():
            QTimer.singleShot(0, window, window.adjustSize)


def _discord_mark():
    """Discord people in Listens To: Discord's blurple, so they stand out from your mics."""
    from sprigcast.app import icons

    return icons.icon("pack:people", "#5865f2", 16)


def _add_tile(tip: str) -> QPushButton:
    """The app's green Add tile, icon only (user 2026-12-03)."""
    from PySide6.QtCore import QSize

    from sprigcast.app import icons

    add = QPushButton()
    add.setIcon(icons.tile_icon("add", theme.TOOL_TILES["add"], 26))
    add.setIconSize(QSize(26, 26))
    add.setFixedSize(30, 30)
    add.setStyleSheet(theme.BARE_ICON_STYLE)
    add.setToolTip(tt(tip))
    add.setAccessibleName(tt(tip))
    add.setCursor(Qt.CursorShape.PointingHandCursor)
    add.setAutoDefault(False)
    return add


def _small_label(text: str) -> QLabel:
    from sprigcast.app.leaf_pops import field_label

    return field_label(text)


class PngtuberDialog(CardDialog):
    """New or change a PNGtuber. level() (when set) is the followed sound's level in dB now, or None;
    react(name) (when set) plays a reaction on the one on screen; ask_name(title, label, suggested) asks for the
    name of a new outfit or expression.

    (V1 mockups 51, 52) Your Avatar (Quiet and Talking, drop or pick), Listens to (the mic and its level), then
    three folds: More Faces (the other four and the folder they come from), Expressions and Outfits, Fine Tuning
    (talk levels, hold, naps, bounce, the moves and Try)."""

    def __init__(self, title: str, settings: dict[str, Any], parent: QWidget | None = None,
                 listen_choices: list[tuple[str, str]] | None = None, level: Callable[[], float | None] | None = None,
                 react: Callable[[str], None] | None = None, primary: str = "Save",
                 ask_name: Callable[[str, str, str], str | None] | None = None,
                 add_guest: Callable[[], tuple[bool, str]] | None = None,
                 set_discord: Callable[[str], bool] | None = None):
        from sprigcast.app.by_bloom import title_icon
        from sprigcast.app.leaf_pops import _number
        from sprigcast.app.media_dialog import Choice

        pngtuber = tuber_module()

        super().__init__(title, parent, width=440)
        self.add_close(*title_icon("pngtuber"))
        self.s = {**pngtuber.PngtuberSource.defaults, **settings}
        self._ask_name = ask_name
        self.default = pngtuber.DEFAULT
        self.picks: dict[str, dict[str, Path]] = {self.default: pngtuber.picked_pictures(self.s)}
        self.picks.update(pngtuber.own_expressions(self.s))  # name -> state -> picture picked here
        self.editing = self.default
        self.outfits: list[dict[str, Any]] = [dict(o) for o in (self.s.get("outfits") or []) if isinstance(o, dict)]
        self.outfit = str(self.s.get("outfit") or "")
        self.folder = QLineEdit(str(self.s.get("folder") or ""))  # the model: shown in More Faces' folder row
        self.folder.editingFinished.connect(self._show_pictures)
        self.folder.textChanged.connect(lambda _t: self._show_folder())

        self.tiles: dict[str, Tile] = {}

        def make_tile(state: str, label: str, big: bool) -> Tile:
            tile = Tile(state, label, big)
            tile.clicked.connect(lambda _=False, t=tile: self._pick_picture(t))
            tile.dropped.connect(lambda path, t=tile: self._dropped(t, path))
            tile.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tile.customContextMenuRequested.connect(lambda _p, t=tile: self._clear_picture(t))
            self.tiles[state] = tile
            return tile

        # Your Avatar --------------------------------------------------------------------------------
        avatar, box = _section(tt("Your Avatar"))
        row = QHBoxLayout()
        row.setSpacing(14)
        for state, label in (("idle", "Quiet"), ("talk", "Talking")):
            row.addWidget(make_tile(state, label, True), 1)
        box.addLayout(row)
        self.body.addWidget(avatar)

        # Listens to ---------------------------------------------------------------------------------
        voice, box = _section(tt("Listens to"))
        self.listen = combo()
        from sprigcast.app import icons

        for value, label in listen_choices or [("auto", "Your mic (Auto)")]:
            # the guest link's guest has the link mark, so it stands out from your own mics
            mark = (icons.icon("link", "#4aa8e8", 16) if value == pngtuber.GUEST else _discord_mark()
                    if value.startswith(pngtuber.DISCORD) else icons.icon("mic", theme.ACCENT, 16))
            self.listen.addItem(mark, tr(label), value)
        at = self.listen.findData(self.s.get("listen_to", "auto"))
        saved = str(self.s.get("listen_to") or "")
        if at < 0 and saved.startswith(pngtuber.DISCORD):  # someone on Discord not in the call now: kept, never Auto
            self.listen.addItem(_discord_mark(), tr("Your Discord pick (not in the call now)"), saved)
            at = self.listen.count() - 1
        self.listen.setCurrentIndex(max(0, at))
        self.listen.setAccessibleName(tt("Listens to"))
        box.addWidget(self.listen)
        self.meter = Meter(level or (lambda: None), on_level=self._live)
        box.addWidget(self.meter)
        self.guest_tile = self._guest_tile(add_guest) if add_guest is not None else None
        if self.guest_tile is not None:
            box.addWidget(self.guest_tile)
            self.listen.currentIndexChanged.connect(self._show_guest_tile)
            self._show_guest_tile()
        self.body.addWidget(voice)
        self.discord = self._discord_fold(set_discord) if set_discord is not None else None
        if self.discord is not None:
            self.body.addWidget(self.discord)

        # More Faces ---------------------------------------------------------------------------------
        self.faces = Fold("More Faces", "Half open, Yell, Blink, Sleep")
        folder_row = QFrame()
        folder_row.setObjectName("folderTile")
        folder_row.setStyleSheet(f"#folderTile {{ background: {theme.RAISED}; border-radius: 12px; }}")
        line = QHBoxLayout(folder_row)
        line.setContentsMargins(12, 8, 8, 8)
        line.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.icon("folder", "#e8b84a", 20).pixmap(20, 20))
        mark.setStyleSheet("background: transparent;")
        line.addWidget(mark)
        words = QVBoxLayout()
        words.setSpacing(0)
        self.folder_name = QLabel()
        self.folder_name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        self.folder_detail = QLabel()
        self.folder_detail.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 12px; font-weight: 700;"
                                         " background: transparent;")
        words.addWidget(self.folder_name)
        words.addWidget(self.folder_detail)
        line.addLayout(words, 1)
        change = QPushButton(tt("Change"))
        change.setStyleSheet(theme.button_style(12, "5px 12px"))
        change.setCursor(Qt.CursorShape.PointingHandCursor)
        change.setAutoDefault(False)
        change.setToolTip(tr("Pick a folder of pictures: each is used by its name (idle, talk, yell…)"))
        change.clicked.connect(self._browse_folder)
        line.addWidget(change)
        self.faces.box.addWidget(folder_row)
        grid = QHBoxLayout()
        grid.setSpacing(8)
        for state, label in (("half", "Half open"), ("yell", "Yell"), ("blink", "Blink"), ("sleep", "Sleep")):
            grid.addWidget(make_tile(state, label, False), 1)
        self.faces.box.addLayout(grid)
        self.body.addWidget(self.faces)

        # Expressions and Outfits -----------------------------------------------------------------------
        self.looks = Fold("Expressions and Outfits")
        self.looks.box.addWidget(_small_label("Expressions"))
        self.face_row = QHBoxLayout()
        self.face_row.setSpacing(8)
        self.looks.box.addLayout(self.face_row)
        self.looks.box.addWidget(_small_label("Outfits"))
        self.outfit_row = QHBoxLayout()
        self.outfit_row.setSpacing(8)
        self.looks.box.addLayout(self.outfit_row)
        self.body.addWidget(self.looks)

        # Fine Tuning --------------------------------------------------------------------------------
        self.tuning = Fold("Fine Tuning", "Talk levels, bounce, blink")
        box = self.tuning.box
        numbers = QGridLayout()
        numbers.setHorizontalSpacing(16)
        numbers.setVerticalSpacing(6)
        self.talk_at = _number(round(float(self.s.get("talk_at", -38.0))), -60, -5, " dB")
        self.yell_at = _number(round(float(self.s.get("yell_at", -12.0))), -40, 0, " dB")
        self.hold = _number(round(float(self.s.get("hold", 0.08)) * 1000), 0, 500, " ms")
        self.hold.setSingleStep(10)
        self.nap = combo()
        nap = int(self.s.get("sleep_after", 120) or 0)
        for seconds in NAPS:
            self.nap.addItem(tr(_nap_text(seconds)), seconds)
        self.nap.setCurrentIndex(min(range(len(NAPS)), key=lambda i: abs(NAPS[i] - nap)))
        from sprigcast.app.card import snug_combo

        snug_combo(self.nap, 96)
        for i, (name, widget, tip) in enumerate((
                ("Talks Above", self.talk_at, "The mouth opens when your voice is louder than this."),
                ("Yells Above", self.yell_at, "Louder than this is a yell."),
                ("Hold", self.hold, "How long the mouth stays open after you stop."),
                ("Naps After", self.nap, "Quiet this long and it falls asleep."))):
            widget.setAccessibleName(tt(name))
            widget.setToolTip(tr(tip))
            numbers.addWidget(_small_label(name), (i // 2) * 2, i % 2)
            numbers.addWidget(widget, (i // 2) * 2 + 1, i % 2, Qt.AlignmentFlag.AlignLeft)
        numbers.setColumnStretch(0, 1)
        numbers.setColumnStretch(1, 1)
        box.addLayout(numbers)
        for number in (self.talk_at, self.yell_at):
            number.valueChanged.connect(lambda _v: self._marks())
        style = str(self.s.get("bounce_style") or ("hop" if self.s.get("bounce", True) else "off"))
        box.addWidget(_small_label("Bounce"))
        self.bounce = Choice((("hop", "Hop"), ("squash", "Squash"), ("off", "Off")), "hop", pill=True)
        from sprigcast.app.leaf_pops import crisp_pill, lit_fill

        crisp_pill(self.bounce)
        for chip in self.bounce.group.buttons():
            chip.setMinimumHeight(30)
        self.style_buttons: dict[str, QPushButton] = {k: self.bounce.chip(k) for k in ("hop", "squash", "off")}
        self.bounce.group.idClicked.connect(lambda i: self._pick_style(self.bounce.values[i]))
        box.addWidget(self.bounce)
        box.addWidget(_small_label("Strength"))
        self.strength = ValueSlider(25, 200, round(float(self.s.get("bounce_strength", 1.0)) * 100), 5,
                                    lambda v: f"{v:.0f}%", boxed=True)
        box.addWidget(self.strength)
        self._pick_style(style if style in self.style_buttons else "hop")
        from sprigcast.app.leaf_pops import _switch_row

        self.sway = _switch_row(box, "Idle sway", bool(self.s.get("sway", False)), "A slow sway while you're quiet.")
        self.shake = _switch_row(box, "Shake on yell", bool(self.s.get("shake", True)))
        self.blink = _switch_row(box, "Blink", bool(self.s.get("blink", True)))
        if react is not None:
            box.addWidget(_small_label("Try"))
            tries = QHBoxLayout()
            tries.setSpacing(8)
            for key, label in (("hop", "Hop"), ("sparkle", "Sparkle"), ("shake", "Shake")):
                b = QPushButton(tt(label))
                b.setStyleSheet(CHIP)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setAutoDefault(False)
                b.setToolTip(tr("Plays it on the one on screen now"))
                b.clicked.connect(lambda _=False, k=key: react(k))
                tries.addWidget(b, 1)
            box.addLayout(tries)
        self.body.addWidget(self.tuning)

        self.ok = self.add_buttons(tr(primary))
        self._marks()
        self._show_pictures()
        self._show_outfits()

    # Pictures ---------------------------------------------------------------------------------------

    def _browse_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Your PNGtuber's folder"), self.folder.text())
        if path:
            self.folder.setText(path)
            self._show_pictures()

    def _pick_picture(self, tile: Tile) -> None:
        start = str(tile.path.parent) if tile.path else self.folder.text()
        name = tile.name if self.editing == self.default else f"{self.editing.title()} {tile.name.lower()}"
        path, _ = QFileDialog.getOpenFileName(self, tr("{name} picture", name=name), start, tr(PICTURE_FILTER))
        if path:
            self.picks.setdefault(self.editing, {})[tile.state] = Path(path)
            self._show_pictures()

    def _clear_picture(self, tile: Tile) -> None:
        if self.picks.get(self.editing, {}).pop(tile.state, None) is not None:
            self._show_pictures()

    def _found(self) -> dict:
        pngtuber = tuber_module()
        v = self._pictures_now()
        return pngtuber.scan(pngtuber.model_folder(v), pngtuber.picked_pictures(v), pngtuber.own_expressions(v))

    def _show_pictures(self) -> None:
        """The expression being edited: each tile shows the picture picked here, else the folder's, else the one it
        borrows (dimmed)."""
        pngtuber = tuber_module()
        found = self._found()
        picked = self.picks.get(self.editing, {})
        states = {**found.get(self.editing, {}), **{k: v for k, v in picked.items() if v.is_file()}}
        if self.editing == self.default and not states and found:
            states = next(iter(found.values()))
        for state, tile in self.tiles.items():
            tile.path = picked.get(state)
            if tile.path is not None:
                tile.show_picture(tile.path, False)
                continue
            use = pngtuber.pick_state(states, state)
            tile.show_picture(states.get(use) if use else None, use != state)
        self._show_faces(found)
        self._show_folder()

    # Expressions ------------------------------------------------------------------------------------

    def _show_faces(self, found: dict) -> None:
        """Default, then each expression (the folder's and those made here), then + Add expression."""
        pngtuber = tuber_module()
        _clear(self.face_row)
        names = pngtuber.expression_order(set(found) | {n for n in self.picks if n != self.default} | {self.default})
        self.face_chips: dict[str, QPushButton] = {}
        for name in names:
            chip = QPushButton(name.title())
            chip.setStyleSheet(CHIP_ON if name == self.editing else CHIP)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            mine = name != self.default and name in self.picks
            chip.setToolTip((tr("Its pictures · right-click to remove") if mine else tr("Its pictures")))
            chip.clicked.connect(lambda _=False, n=name: self._edit(n))
            if mine:
                chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                chip.customContextMenuRequested.connect(lambda _p, n=name: self._remove_face(n))
            self.face_row.addWidget(chip)
            self.face_chips[name] = chip
        add = _add_tile("Add expression")
        add.clicked.connect(self._add_face)
        self.face_row.addWidget(add)
        self.face_row.addStretch(1)

    def _edit(self, name: str) -> None:
        self.editing = name
        self._show_pictures()

    def _add_face(self) -> None:
        name = self._ask_name(tr("Add expression"), "Expression name", "") if self._ask_name else None
        name = (name or "").strip().lower()
        if not name:
            return
        self.picks.setdefault(name, {})
        self.editing = name
        self._show_pictures()

    def _remove_face(self, name: str) -> None:
        self.picks.pop(name, None)
        if self.editing == name:
            self.editing = self.default
        self._show_pictures()

    # Outfits ----------------------------------------------------------------------------------------

    def _show_outfits(self) -> None:
        _clear(self.outfit_row)
        for outfit in self.outfits:
            name = str(outfit.get("name", ""))
            chip = QPushButton(name)
            chip.setStyleSheet(CHIP_ON if name == self.outfit else CHIP)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(tr("Wear this outfit · right-click to remove it"))
            chip.clicked.connect(lambda _=False, o=outfit: self._wear(o))
            chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            chip.customContextMenuRequested.connect(lambda _p, o=outfit: self._forget(o))
            self.outfit_row.addWidget(chip)
        save = _add_tile("Save as outfit")
        save.clicked.connect(self._save_outfit)
        self.outfit_row.addWidget(save)
        self.outfit_row.addStretch(1)

    def _pictures_now(self) -> dict[str, Any]:
        """The folder and every picture picked here: the default's at the top, each expression's in
        expression_pictures (an expression with none picked yet isn't kept)."""
        out: dict[str, Any] = {"folder": self.folder.text().strip()}
        mine = self.picks.get(self.default, {})
        for state, _label in TILES:
            out[f"{state}_picture"] = str(mine[state]) if state in mine else ""
        out["expression_pictures"] = {
            name: {f"{state}_picture": str(path) for state, path in states.items()}
            for name, states in sorted(self.picks.items()) if name != self.default and states}
        return out

    def _save_outfit(self) -> None:
        pngtuber = tuber_module()

        name = self._ask_name(tr("Save as outfit"), "Outfit name", pngtuber.outfit_name_for(self._pictures_now())) \
            if self._ask_name else None
        if not name:
            return
        self.outfits = [o for o in self.outfits if str(o.get("name", "")).lower() != name.lower()]
        self.outfits.append({"name": name, **self._pictures_now()})
        self.outfits.sort(key=lambda o: str(o.get("name", "")).lower())
        self.outfit = name
        self._show_outfits()

    def _wear(self, outfit: dict[str, Any]) -> None:
        pngtuber = tuber_module()
        self.folder.setText(str(outfit.get("folder", "")))
        self.picks = {self.default: pngtuber.picked_pictures(outfit), **pngtuber.own_expressions(outfit)}
        self.editing = self.default
        self.outfit = str(outfit.get("name", ""))
        self._show_pictures()
        self._show_outfits()

    def _forget(self, outfit: dict[str, Any]) -> None:
        self.outfits = [o for o in self.outfits if o is not outfit]
        if self.outfit == outfit.get("name"):
            self.outfit = ""
        self._show_outfits()

    # A guest's PNGtuber ---------------------------------------------------------------------------------
    def _guest_tile(self, add_guest: Callable[[], tuple[bool, str]]) -> QFrame:
        """(user 2026-12-16 "add this to the png tuber plugin") A tile under the meter: your guest link guest can have
        a PNGtuber of their own, which moves only when they talk. add_guest() makes it and gives (added, the words to show)
        (its own card opens when this one closes)."""
        from sprigcast.app import icons, pop_look

        tile = QFrame()
        tile.setObjectName("guestTile")
        tile.setStyleSheet(f"#guestTile {{ background: {theme.RAISED}; border-radius: 12px; }}")
        line = QHBoxLayout(tile)
        line.setContentsMargins(12, 10, 10, 10)
        line.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.icon("link", "#4aa8e8", 20).pixmap(20, 20))
        mark.setStyleSheet("background: transparent;")
        line.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        head = QLabel(tt("A Guest on Your Guest Link?"))
        head.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        self.guest_words = QLabel(tr("Give them a PNGtuber that moves only when they talk."))
        self.guest_words.setWordWrap(True)
        self.guest_words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 12px; font-weight: 600;"
                                       " background: transparent;")
        words.addWidget(head)
        words.addWidget(self.guest_words)
        line.addLayout(words, 1)
        self.guest_add = pop_look.button("Add", pop_look.GO_PILL)
        self.guest_add.setToolTip(tr("Add a PNGtuber for your guest, beside yours"))
        self.guest_add.clicked.connect(lambda: self._add_guest(add_guest))
        line.addWidget(self.guest_add, 0, Qt.AlignmentFlag.AlignVCenter)
        return tile

    def _show_guest_tile(self, *_) -> None:
        """Hidden while this PNGtuber is the guest's own (its Mic is Your guest)."""
        if self.guest_tile is not None:
            self.guest_tile.setVisible(self.listen.currentData() != tuber_module().GUEST)

    def _add_guest(self, add_guest: Callable[[], tuple[bool, str]]) -> None:
        added, said = add_guest()
        self.guest_words.setText(said)
        self.guest_add.setVisible(not added)

    # Someone on Discord ------------------------------------------------------------------------------------
    def _discord_fold(self, set_discord: Callable[[str], bool]) -> Fold:
        """(user 2026-12-16 guest PNGtubers, step 2) Discord Call: paste Discord's own Voice Widget address once, and
        everyone in that voice call shows in Listens To as "Name (Discord)". Discord says who talks, so people are
        never mixed up. set_discord(url) saves it ("" turns it off; False: not a voice widget address)."""
        from sprigcast.app import pop_look
        from sprigcast.core import discord_voice

        fold = Fold("Discord Call", "PNGtubers for people in your call")
        fold.box.addWidget(pop_look.text(
            "On streamkit.discord.com/overlay, pick Voice Widget, then your server and voice channel, and copy the "
            "address it gives. Discord desktop must be open on this PC.", pop_look.NOTE))
        self.discord_url = QLineEdit(discord_voice.widget() or "")
        self.discord_url.setPlaceholderText("https://streamkit.discord.com/overlay/voice/…")
        self.discord_url.setAccessibleName(tt("Discord Voice Widget"))
        self.discord_url.setStyleSheet(FIELD_STYLE)
        self.discord_url.setMinimumHeight(34)
        self.discord_url.setCursorPosition(0)  # the start of the address shows (streamkit.discord.com…)
        fold.box.addWidget(self.discord_url)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.discord_use = pop_look.button("Use This", pop_look._PILL + theme.APPLY_COLORS)
        self.discord_use.clicked.connect(lambda: self._use_discord(set_discord, self.discord_url.text()))
        self.discord_off = pop_look.button("Turn Off", pop_look.REMOVE_PILL)
        self.discord_off.clicked.connect(lambda: self._use_discord(set_discord, ""))
        row.addWidget(self.discord_use)
        row.addWidget(self.discord_off)
        row.addStretch(1)
        fold.box.addLayout(row)
        self.discord_note = pop_look.text("", pop_look.NOTE)
        fold.box.addWidget(self.discord_note)
        self._discord_timer = QTimer(self)
        self._discord_timer.setInterval(1000)  # while the card is open: who's in the call, for Listens To
        self._discord_timer.timeout.connect(self._fill_discord)
        self._show_discord()
        if discord_voice.widget() and str(self.s.get("listen_to") or "").startswith(tuber_module().DISCORD):
            fold.set_open(True)
        return fold

    def _use_discord(self, set_discord: Callable[[str], bool], url: str) -> None:
        if not set_discord(url.strip()):
            self.discord_note.setText(tr("That isn't a Voice Widget address. It starts with "
                                         "https://streamkit.discord.com/overlay/voice/"))
            return
        if not url.strip():
            self.discord_url.clear()
        self._show_discord()

    def _show_discord(self) -> None:
        from sprigcast.core import discord_voice

        on = bool(discord_voice.widget())
        self.discord_off.setVisible(on)
        self.discord_note.setText(tr("Everyone in that call shows in Listens To as Name (Discord). Pick one for "
                                     "this PNGtuber.") if on else "")
        if on:
            self._discord_timer.start()
            self._fill_discord()
        else:
            self._discord_timer.stop()
            self._fill_discord()

    def _fill_discord(self) -> None:
        """Listens To keeps its own choices and the pick; the Discord people in it follow the call."""
        from sprigcast.core import discord_voice

        prefix = tuber_module().DISCORD
        picked = self.listen.currentData()
        try:
            people = discord_voice.people() if discord_voice.widget() else []
        except Exception:  # noqa: BLE001 (the page helper isn't up: none listed)
            people = []
        want = [(prefix + key, f"{name} (Discord)") for key, name, _talking in people]
        have = [(self.listen.itemData(i), self.listen.itemText(i)) for i in range(self.listen.count())
                if str(self.listen.itemData(i) or "").startswith(prefix)]
        if [v for v, _ in have] == [v for v, _ in want] and picked in [v for v, _ in want] + [None]:
            return
        self.listen.blockSignals(True)
        for i in reversed(range(self.listen.count())):
            if str(self.listen.itemData(i) or "").startswith(prefix):
                self.listen.removeItem(i)
        at = self.listen.findData(tuber_module().GUEST)
        at = at + 1 if at >= 0 else self.listen.count()
        for value, label in want:
            self.listen.insertItem(at, _discord_mark(), tr(label), value)
            at += 1
        if str(picked or "").startswith(prefix) and self.listen.findData(picked) < 0:
            self.listen.addItem(_discord_mark(), tr("Your Discord pick (not in the call now)"), picked)
        self.listen.setCurrentIndex(max(0, self.listen.findData(picked)))
        self.listen.blockSignals(False)

    def done(self, result: int) -> None:  # noqa: D401 (the reading page may close once nothing asks)
        timer = getattr(self, "_discord_timer", None)
        if timer is not None:
            timer.stop()
        super().done(result)

    # Voice and motion -------------------------------------------------------------------------------

    def _marks(self) -> None:
        self.meter.talk_at, self.meter.yell_at = self.talk_at.value(), self.yell_at.value()
        self.meter.update()

    def _pick_style(self, key: str) -> None:
        self.style = key
        self.bounce.set_value(key)
        self.strength.setEnabled(key != "off")

    def _live(self, db: float | None) -> None:
        """(mockup 51) Quiet or Talking is lit as your voice crosses Talks Above: only when it changes."""
        talking = db is not None and db >= self.talk_at.value()
        self.tiles["idle"].set_live(not talking)
        self.tiles["talk"].set_live(talking)

    def _dropped(self, tile: Tile, path: str) -> None:
        """A picture dropped on a tile is that tile's; a folder dropped anywhere is the model's folder (its
        pictures are used by their names)."""
        if Path(path).is_dir():
            self.folder.setText(path)
            self._show_pictures()
        elif Path(path).is_file():
            self.picks.setdefault(self.editing, {})[tile.state] = Path(path)
            self._show_pictures()

    def _show_folder(self) -> None:
        if not hasattr(self, "folder_name"):
            return
        text = self.folder.text().strip()
        found = sum(1 for t in self.tiles.values() if t.want is not None) if self.tiles else 0
        if text:
            self.folder_name.setText(Path(text).name or text)
            self.folder_detail.setText(tr("{count} pictures", count=found) if found else tr("No pictures found"))
            self.folder_name.setToolTip(text)
        else:
            self.folder_name.setText(tr("Sloth"))
            self.folder_detail.setText(tr("Built in · {count} pictures", count=len(TILES)))
            self.folder_name.setToolTip("")

    def values(self) -> dict[str, Any]:
        out = {**self.s, **self._pictures_now()} if hasattr(self, "tiles") else {**self.s}
        if not hasattr(self, "style"):
            return out
        out.update({
            "listen_to": self.listen.currentData() or "auto",
            "talk_at": float(self.talk_at.value()), "yell_at": float(self.yell_at.value()),
            "hold": round(self.hold.value() / 1000, 3),
            "sleep_after": int(self.nap.currentData() or 0),
            "bounce_style": self.style, "bounce": self.style != "off",
            "bounce_strength": round(self.strength.value() / 100, 2),
            "sway": self.sway.isChecked(), "shake": self.shake.isChecked(), "blink": self.blink.isChecked(),
            "outfits": self.outfits, "outfit": self.outfit,
        })
        return out


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


def _nap_text(seconds: int) -> str:
    if not seconds:
        return "Never"
    return f"{seconds} s" if seconds < 60 else f"{seconds // 60} min"
