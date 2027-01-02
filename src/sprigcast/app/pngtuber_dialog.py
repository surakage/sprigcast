"""The PNGtuber's settings, in the one plugin pop-up: Quick Start, Moves (its six pictures), Voice and Motion.

values() gives the settings, the same keys as store/pngtuber.py PngtuberSource.defaults.
The plugin's own module is used (tuber_module), so its rules for pictures are the ones the card shows.
"""

from __future__ import annotations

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
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import step_controls, theme
from sprigcast.app.card import FIELD_STYLE, combo
from sprigcast.app.settings_dialog import SettingsDialog
from sprigcast.core.lang import tr, tt

CHIP = theme.button_style(15, "7px 14px")
CHIP_ON = (f"QPushButton {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT}; border: 1.5px solid "
           f"{theme.ACCENT}; border-radius: 15px; padding: 7px 14px; font-weight: 700; }}")
PICTURE_FILTER = "Pictures (*.png *.gif *.webp *.apng)"
# The pictures you can give it, in the order they're shown. (state, label)
TILES = (("idle", "Quiet"), ("talk", "Talking"), ("half", "Half Open"), ("yell", "Yell"), ("blink", "Blink"),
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


def _decode(path: str):
    """On a worker: the picture decoded at about tile size (a full decode of six pictures on the window's thread
    stalled it 346 ms opening the card on the PC, 2026-11-25)."""
    from PySide6.QtCore import QSize

    from sprigcast.sources import image as pictures

    data = pictures._bytes(Path(path))  # read by Python, which lets go of the lock while the disk waits
    if not data:
        return None
    with pictures.READER_LOCK:  # two tiles' readers made at once crashed SprigCast (test_pngtuber_upgrade, CI)
        reader = pictures._make_reader(data)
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
    picture (or a whole folder) on it. The one showing on stream now is lit, an empty one says Drop or Pick."""

    dropped = Signal(str)

    def __init__(self, state: str, label: str, needed: bool = False):
        super().__init__()
        self.state = state
        self.needed = needed  # Quiet and Talking: a borrowed picture there still says Drop or Pick
        self.path: Path | None = None  # picked here
        self.live = False  # the picture on stream now (Quiet or Talking)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(True)
        self.setMinimumSize(110, 138)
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
        if self.needed and self.borrowed and self.path is None:  # (mockup 51) Quiet or Talking still to give
            return True
        return self.picture is None and (self.want is None or self.want in _THUMBS)

    def paintEvent(self, event) -> None:  # noqa: N802
        from sprigcast.app import icons

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        label_h = 26
        box = QRectF(1, 1, self.width() - 2, self.height() - label_h - 2)
        radius = 12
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
            font.setPixelSize(12)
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
                side = min(box.width(), box.height()) - 16
                pic = self.picture.size()
                scale = min(side / max(1, pic.width()), side / max(1, pic.height()))
                w, h = pic.width() * scale, pic.height() * scale
                p.drawPixmap(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), self.picture,
                             QRectF(0, 0, pic.width(), pic.height()))
                p.setOpacity(1.0)
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))  # crisp, even for a borrowed picture (its picture is what's dimmed)
        p.drawText(QRectF(0, box.bottom() + 2, self.width(), label_h), Qt.AlignmentFlag.AlignCenter, tt(self.name))
        p.end()


class _Moves(QWidget):
    """The grid of six; while it shows, Quiet or Talking is lit as your voice crosses Talks Above."""

    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.timer = QTimer(self)
        self.timer.setInterval(66)
        self.timer.timeout.connect(self.tick)

    def tick(self) -> None:
        try:
            db = self.dialog.level_now()
        except Exception:  # noqa: BLE001 - nothing to hear
            db = None
        self.dialog._live(db)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)


def _discord_mark():
    """Discord people in Listens To: Discord's blurple, so they stand out from your mics."""
    from sprigcast.app import icons

    return icons.icon("pack:people", "#5865f2", 16)


def _add_tile(tip: str) -> QPushButton:
    """The app's green Add tile, icon only (user 2026-12-03)."""
    from PySide6.QtCore import QSize

    from sprigcast.app import icons

    add = QPushButton()
    add.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], 26))
    add.setIconSize(QSize(26, 26))
    add.setFixedSize(30, 30)
    add.setStyleSheet(theme.BARE_ICON_STYLE)
    add.setToolTip(tt(tip))
    add.setAccessibleName(tt(tip))
    add.setCursor(Qt.CursorShape.PointingHandCursor)
    add.setAutoDefault(False)
    return add


class PngtuberDialog(SettingsDialog):
    """New or change a PNGtuber, in the one plugin pop-up (Petal's plugins12, user "Looks good" 2026-12-27).
    level() (when set) is the followed sound's level in dB now, or None; react(name) (when set) plays a reaction on
    the one on screen; ask_name(title, label, suggested) asks for the name of a new outfit or expression.

    Quick Start is the pictures' folder and who it listens to; Moves is the six pictures (of the expression picked over
    them), click or drop to pick your own; Voice has the level (the talk and yell marks on it) and Guests; Motion has
    Outfits under it."""

    PERCENT = {"bounce_strength": 100, "hold": 1000}  # shown as % and ms, kept as they were (1.0, seconds)
    NUMBERS = {"talk_at": (-60, -5, 1, "dB"), "yell_at": (-40, 0, 1, "dB"), "hold": (0, 500, 10, "ms"),
               "bounce_strength": (25, 200, 5, "%")}

    def __init__(self, title: str, settings: dict[str, Any], parent: QWidget | None = None,
                 listen_choices: list[tuple[str, str]] | None = None, level: Callable[[], float | None] | None = None,
                 react: Callable[[str], None] | None = None, primary: str = "Save",
                 ask_name: Callable[[str, str, str], str | None] | None = None,
                 add_guest: Callable[[], tuple[bool, str]] | None = None,
                 set_discord: Callable[[str], bool] | None = None, collection=None, grab=None):
        pngtuber = tuber_module()
        cls = pngtuber.PngtuberSource
        self.s = {**cls.defaults, **settings}
        self.s["bounce_style"] = str(self.s.get("bounce_style") or ("hop" if self.s.get("bounce", True) else "off"))
        self._listen_choices = listen_choices or [("auto", "Your mic (Auto)")]
        self._ask_name = ask_name
        self.default = pngtuber.DEFAULT
        self.picks: dict[str, dict[str, Path]] = {self.default: pngtuber.picked_pictures(self.s)}
        self.picks.update(pngtuber.own_expressions(self.s))  # name -> state -> picture picked here
        self.editing = self.default
        self.outfits: list[dict[str, Any]] = [dict(o) for o in (self.s.get("outfits") or []) if isinstance(o, dict)]
        self.outfit = str(self.s.get("outfit") or "")
        self.tiles: dict[str, Tile] = {}
        self.ready = False
        super().__init__(title, dict(cls.defaults), dict(self.s), parent, cls=cls, collection=collection, grab=grab)
        self.folder = self.fields["folder"]
        self.folder.textChanged.connect(lambda _t: self._show_pictures())
        self.listen = self.fields["listen_to"]
        self.talk_at, self.yell_at = self.fields["talk_at"], self.fields["yell_at"]
        self.strength, self.nap, self.bounce = (self.fields[k] for k in ("bounce_strength", "sleep_after", "bounce_style"))
        self.level_now = level or (lambda: None)

        self.meter = Meter(self.level_now)
        level_row = QWidget()  # room over it, as a row of its own
        room = QVBoxLayout(level_row)
        room.setContentsMargins(2, 12, 2, 2)
        room.addWidget(self.meter)
        self._beside("talk_at", level_row, before=True)
        for number in (self.talk_at, self.yell_at):
            number.valueChanged.connect(lambda _v: self._marks())
        if react is not None:
            self._beside("blink", self._try_row(react))
        self.guest_tile = self._guest_tile(add_guest) if add_guest is not None else None
        self.discord = self._discord_rows(set_discord) if set_discord is not None else None
        if self.guest_tile is not None or self.discord is not None:
            from sprigcast.app import plugin_steps

            frame = self.step_cards["Voice"]
            rows = plugin_steps._next_panel(self, frame.parentWidget().layout(), frame, "Guests")
            self.guests = self.step_panels[frame][-1]
            plugin_steps.panel_card(self.guests.panel)
            for widget in (self.guest_tile, self.discord):
                if widget is not None:
                    rows.addWidget(widget)
        if self.guest_tile is not None:
            self.listen.currentIndexChanged.connect(self._show_guest_tile)
            self._show_guest_tile()
        self.ready = True
        from sprigcast.app import plugin_steps as steps

        steps.panel_rows(self.step_page)  # the lines between the rows and their height, with the ones added here
        steps._even_rows(self.step_page)
        self._marks()
        self._show_pictures()
        self._show_outfits()
        self._shown_values = self.values()  # what the form shows as it opens (Save writes only what was changed)

    # The rows ---------------------------------------------------------------------------------------

    def _field(self, key: str, default: Any, value: Any) -> QWidget:
        if key == "listen_to":
            return self._listen_box(str(value or "auto"))
        if key == "idle_picture":  # the six pictures, one grid
            return self._moves()
        if key in ("expression_pictures", "outfits"):
            from sprigcast.app.sap_page import Flow

            holder = QWidget()
            holder.own_row = True
            room = QVBoxLayout(holder)
            room.setContentsMargins(0, 10, 0, 6)
            row = Flow()  # many names go onto another line
            room.addWidget(row)
            if key == "outfits":
                self.outfit_row = row
            else:
                self.face_row = row
            return holder
        if key.endswith("_picture") or key in ("outfit", "bounce"):  # in the grid, or kept by what's picked here
            holder = QWidget()
            holder.hide()
            return holder
        if key in self.NUMBERS:
            self.ranges[key] = self.NUMBERS[key]
            times = self.PERCENT.get(key, 1)
            return super()._field(key, round(float(default) * times), round(float(value) * times))
        widget = super()._field(key, default, value)
        if key == "sleep_after" and value not in NAPS:  # a time of your own, kept
            widget.setItemText(widget.currentIndex(), tr(_nap_text(int(value or 0))))
        return widget

    def _beside(self, key: str, widget: QWidget, before: bool = False) -> None:
        """A row that isn't a setting, over or under a setting's own row."""
        row = self.rows[key]
        lay = row.parentWidget().layout()
        lay.insertWidget(lay.indexOf(row) + (0 if before else 1), widget)

    def _listen_box(self, value: str) -> QComboBox:
        from sprigcast.app import icons

        pngtuber = tuber_module()
        box = combo()
        for choice, label in self._listen_choices:
            # the guest link's guest has the link mark, so it stands out from your own mics
            mark = (icons.icon("link", "#4aa8e8", 16) if choice == pngtuber.GUEST else _discord_mark()
                    if choice.startswith(pngtuber.DISCORD) else icons.icon("mic", theme.ACCENT, 16))
            box.addItem(mark, tr(label), choice)
        at = box.findData(value)
        if at < 0 and value.startswith(pngtuber.DISCORD):  # someone on Discord not in the call now: kept, never Auto
            box.addItem(_discord_mark(), tr("Your Discord pick (not in the call now)"), value)
            at = box.count() - 1
        box.setCurrentIndex(max(0, at))
        box.setAccessibleName(tt("Listen To"))
        self.fields["listen_to"] = box
        return box

    def _moves(self) -> QWidget:
        """The six pictures, three across; the one on stream now is lit while you talk."""
        holder = _Moves(self)
        holder.own_row = True
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 8, 0, 4)
        grid.setSpacing(12)
        for i, (state, label) in enumerate(TILES):
            tile = Tile(state, label, needed=state in ("idle", "talk"))
            tile.clicked.connect(lambda _=False, t=tile: self._pick_picture(t))
            tile.dropped.connect(lambda path, t=tile: self._dropped(t, path))
            tile.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tile.customContextMenuRequested.connect(lambda _p, t=tile: self._clear_picture(t))
            self.tiles[state] = tile
            grid.addWidget(tile, i // 3, i % 3)
        return holder

    def _try_row(self, react: Callable[[str], None]) -> QWidget:
        from sprigcast.app import settings_parts

        holder = QWidget()
        tries = QHBoxLayout(holder)
        tries.setContentsMargins(0, 0, 0, 0)
        tries.setSpacing(8)
        for key, label in (("hop", "Hop"), ("sparkle", "Sparkle"), ("shake", "Shake")):
            b = QPushButton(tt(label))
            b.setStyleSheet(CHIP)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setAutoDefault(False)
            b.setToolTip(tr("Plays it on the one on screen now"))
            b.clicked.connect(lambda _=False, k=key: react(k))
            tries.addWidget(b)
        row = settings_parts.SetRow(QLabel(tt("Try")), holder)
        row.setStyleSheet(row.styleSheet() + " QFrame#setRow { border: none; background: transparent; }")
        return row

    # Pictures ---------------------------------------------------------------------------------------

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

    # Expressions ------------------------------------------------------------------------------------

    def _show_faces(self, found: dict) -> None:
        """Default, then each expression (the folder's and those made here), then + Add expression."""
        pngtuber = tuber_module()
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
            self.face_chips[name] = chip
        add = step_controls.add_button("Add Expression")
        add.clicked.connect(self._add_face)
        self.face_row.set_items([*self.face_chips.values(), add])
        for chip in self.face_chips.values():
            chip.ensurePolished()
        tall = max((chip.sizeHint().height() for chip in self.face_chips.values()), default=28)
        add.setMaximumHeight(tall)  # as tall as the chips beside it, so their middles line up (its own padding is 8;
        add.setStyleSheet(add.styleSheet() + f"#plusButton {{ min-height: {tall - 8}px; }}")  # a style's height wins)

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
        chips = []
        for outfit in self.outfits:
            name = str(outfit.get("name", ""))
            chip = QPushButton(name)
            chip.setStyleSheet(CHIP_ON if name == self.outfit else CHIP)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(tr("Wear this outfit · right-click to remove it"))
            chip.clicked.connect(lambda _=False, o=outfit: self._wear(o))
            chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            chip.customContextMenuRequested.connect(lambda _p, o=outfit: self._forget(o))
            chips.append(chip)
        save = step_controls.raised_button("Save as Outfit")
        save.clicked.connect(self._save_outfit)
        self.outfit_row.set_items([*chips, save])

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
        from sprigcast.app import icons
        from sprigcast.app.step_controls import add_button

        tile = QFrame()
        tile.setObjectName("guestTile")
        tile.setStyleSheet("#guestTile { background: transparent; border: none; }")
        line = QHBoxLayout(tile)
        line.setContentsMargins(2, 12, 2, 6)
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
        self.guest_add = add_button("Add")  # (Petal 01-02) the plain green one, as every list's
        self.guest_add.setToolTip(tr("Add a PNGtuber for your guest, beside yours"))
        self.guest_add.setAccessibleName(self.guest_add.toolTip())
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
    def _discord_rows(self, set_discord: Callable[[str], bool]) -> QWidget:
        """(user 2026-12-16 guest PNGtubers, step 2) Discord Call: paste Discord's own Voice Widget address once, and
        everyone in that voice call shows in Listens To as "Name (Discord)". Discord says who talks, so people are
        never mixed up. set_discord(url) saves it ("" turns it off; False: not a voice widget address)."""
        from sprigcast.app import pop_look
        from sprigcast.core import discord_voice

        held = QWidget()
        box = QVBoxLayout(held)
        box.setContentsMargins(2, 10, 2, 4)
        box.setSpacing(10)
        name = QLabel(tt("Discord Call"))
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        box.addWidget(name)
        box.addWidget(pop_look.text(
            "On streamkit.discord.com/overlay, pick Voice Widget, then your server and voice channel, and copy the "
            "address it gives. Discord desktop must be open on this PC.", pop_look.NOTE))
        self.discord_url = QLineEdit(discord_voice.widget() or "")
        self.discord_url.setPlaceholderText("https://streamkit.discord.com/overlay/voice/…")
        self.discord_url.setAccessibleName(tt("Discord Voice Widget"))
        self.discord_url.setStyleSheet(FIELD_STYLE)
        self.discord_url.setMinimumHeight(34)
        self.discord_url.setCursorPosition(0)  # the start of the address shows (streamkit.discord.com…)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.discord_url, 1)
        self.discord_use = pop_look.button("Use This", theme.button_style(14, "6px 14px") + theme.APPLY_COLORS)
        self.discord_use.clicked.connect(lambda: self._use_discord(set_discord, self.discord_url.text()))
        self.discord_off = pop_look.button("Turn Off", pop_look.REMOVE_PILL)
        self.discord_off.clicked.connect(lambda: self._use_discord(set_discord, ""))
        row.addWidget(self.discord_use)
        row.addWidget(self.discord_off)
        box.addLayout(row)
        self.discord_note = pop_look.text("", pop_look.NOTE)
        box.addWidget(self.discord_note)
        self._discord_timer = QTimer(self)
        self._discord_timer.setInterval(1000)  # while the card is open: who's in the call, for Listens To
        self._discord_timer.timeout.connect(self._fill_discord)
        self._show_discord()
        return held

    def _use_discord(self, set_discord: Callable[[str], bool], url: str) -> None:
        if not set_discord(url.strip()):
            self.discord_note.setText(tr("That isn't a Voice Widget address. It starts with "
                                         "https://streamkit.discord.com/overlay/voice/"))
            self.discord_note.show()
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
        self.discord_note.setVisible(on)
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
        self.bounce.set_value(key)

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

    def values(self) -> dict[str, Any]:
        out = {**self.s, **super().values()}
        if not self.ready:
            return out
        for key, times in self.PERCENT.items():
            out[key] = round(self.fields[key].value() / times, 3)
        out.update({"talk_at": float(self.talk_at.value()), "yell_at": float(self.yell_at.value()),
                    "sleep_after": int(self.nap.currentData() or 0), "bounce": out["bounce_style"] != "off",
                    **self._pictures_now(), "outfits": self.outfits, "outfit": self.outfit})
        return out


def _nap_text(seconds: int) -> str:
    if not seconds:
        return "Never"
    return f"{seconds} s" if seconds % 60 else f"{seconds // 60} min"
