"""New Bloom (Petal's 0.7 mockup, user OK 2026-12-22): one sheet with the name, the canvas, what to start from and what
goes in it, by its real device names. Create makes the bloom, its sprig and its leaves in one go.

    Name [Gameplay      ]   Canvas (Horizontal | Vertical | Both)
    Start From   [Blank] [Starting Soon] [Just Chatting] [Gameplay] [Be Right Back] [Ending]
    What Goes In It   Camera  Logitech C920 (on)     Game    Elgato HD60 X (on) ...

`make_leaves` is plain data in, data out, so it's tested without a screen. A device already in the garden is used again,
never opened twice. Devices are listed on a worker once the sheet shows, so it opens at once."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from sprigcast.app import icons, theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, field_label, screen_room
from sprigcast.app.live_stage import Switch
from sprigcast.app.segmented import Segmented
from sprigcast.core import systems
from sprigcast.core.edit import cover
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.sources.camera import is_capture_card, is_virtual

log = logging.getLogger(__name__)

Box = tuple[float, float, float, float]  # x, y, width, height as shares of the canvas


@dataclass(frozen=True)
class Template:
    key: str
    name: str
    colour: str  # its little picture's fill
    small: str  # what's drawn in the picture's corner: "camera", "chat", or nothing
    parts: tuple[str, ...]  # what's on when it's picked
    title: str = ""  # its words and sloth: the starter kit's own name for it


TEMPLATES = (
    Template("blank", "Blank", "", "", ()),
    Template("starting", "Starting Soon", "#2b5a43", "", ("alerts",), "Starting Soon"),
    Template("chatting", "Just Chatting", "#2aa596", "chat", ("camera", "chat", "alerts")),
    Template("gameplay", "Gameplay", "#20385c", "camera", ("camera", "game", "chat", "alerts")),
    Template("brb", "Be Right Back", "#48371a", "", ("alerts",), "Be Right Back"),
    Template("ending", "Ending", "#4a1e2d", "", (), "Ending"),
)
BY_KEY = {t.key: t for t in TEMPLATES}

# (key, name, tile, as its leaf's own): two a line, in this order
PARTS = (("camera", "Camera", ("camera", "teal")), ("game", "Game", ("gamepad", "violet")),
         ("chat", "Chat", ("chat", "violet")), ("alerts", "Alerts", ("bell", "amber")),
         ("screen", "Screen", ("monitor", "blue")), ("music", "Music", ("disc", "cocoa")))
PLUGINS = {"alerts": "alerts", "music": "now_playing"}  # a row's plugin: a sprig of its own in the Plugins folder


@dataclass(frozen=True)
class Pick:
    """One thing a row can use: a device by its name, or a source the garden already has."""
    name: str
    device: Any = None  # CameraDevice or MonitorInfo
    source: str = ""


@dataclass
class Found:
    cameras: list = field(default_factory=list)
    monitors: list = field(default_factory=list)


@dataclass
class Choice:
    name: str
    canvases: list[str]
    template: str = "blank"
    parts: dict[str, Pick | None] = field(default_factory=dict)  # what's on, and the device it uses
    # the bloom folder it goes in, by name (each canvas's of that name); None = no folder; ... = not picked (the one
    # selected in the Blooms list, as before)
    folder: object = ...


# Placing ------------------------------------------------------------------------------------------------------

WHOLE: Box = (0.0, 0.0, 1.0, 1.0)


def main_part(template: str, on: set[str]) -> str | None:
    """What fills the bloom: the camera for Just Chatting, the game (or the screen) for the rest."""
    if BY_KEY[template].title:
        return None
    first = ("camera", "game", "screen") if template == "chatting" else ("game", "screen", "camera")
    return next((part for part in first if part in on), None)


def boxes(template: str, on: set[str], tall: bool) -> list[tuple[str, Box]]:
    """Where each picture goes, back to front. Clear of the words and sloth, of the corner the Alerts card takes and,
    on a tall canvas, of where TikTok, Shorts and Reels draw their own buttons and captions (app/safe_zones.py)."""
    main = main_part(template, on)
    if BY_KEY[template].title:
        spots = {"screen": (0.02, 0.68, 0.28, 0.28), "game": (0.35, 0.04, 0.28, 0.28), "camera": (0.02, 0.04, 0.28, 0.28),
                 "chat": (0.4, 0.56, 0.24, 0.4)}
        if tall:
            spots = {"screen": (0.2, 0.13, 0.6, 0.2), "game": (0.2, 0.13, 0.6, 0.2), "camera": (0.2, 0.13, 0.6, 0.2),
                     "chat": (0.15, 0.44, 0.7, 0.11)}
    else:
        corner = (0.736, 0.725, 0.25, 0.25)
        spots = {"screen": (0.014, 0.03, 0.28, 0.28), "game": corner, "camera": corner, "chat": (0.765, 0.24, 0.22, 0.46)}
        if tall:  # the camera in a band over the game, as a phone show is laid out
            band = main in ("game", "screen") and "camera" in on
            other = (0.15, 0.24, 0.7, 0.24)
            spots = {"screen": other, "game": other, "camera": (0.0, 0.11, 1.0, 0.29), "chat": (0.16, 0.5, 0.6, 0.24)}
            if main:
                spots[main] = (0.0, 0.4, 1.0, 0.6) if band else WHOLE
    if main and not tall:
        spots[main] = WHOLE
    order = [part for part in ("screen", "game", "camera", "chat") if part in on]
    return [(part, spots[part]) for part in sorted(order, key=lambda part: part != main)]


def _item(source: SourceConfig, box: Box, canvas, size: tuple[int, int] | None, fill: bool) -> SceneItem:
    x, y, w, h = box[0] * canvas.width, box[1] * canvas.height, box[2] * canvas.width, box[3] * canvas.height
    if not size or not size[0] or not size[1]:  # a game's size isn't known until it's running: a box it fits in
        return SceneItem(source=source.id, x=x, y=y, bounds="fill" if fill else "fit", bounds_size=(w, h))
    if fill:
        crop, scale = cover(size, (round(w), round(h)))
        return SceneItem(source=source.id, x=x, y=y, crop=crop, scale=scale)
    scale = min(w / size[0], h / size[1])
    return SceneItem(source=source.id, x=x + (w - size[0] * scale) / 2, y=y + (h - size[1] * scale) / 2, scale=scale)


def make_leaves(collection: SceneCollection, bloom: Scene, choice: Choice,
                camera_settings: Callable[[Any], dict], sizes: dict[str, tuple[int, int]] | None = None) -> list[SourceConfig]:
    """Give a new bloom (and its twins) its sprig, with the picked leaves laid out on each canvas. Returns the sources
    it had to make; the plugins get sprigs of their own (MainWindow)."""
    made: list[SourceConfig] = []
    sizes = sizes or {}

    def add(kind: str, name: str, settings: dict, id_kind: str = "") -> SourceConfig:
        config = SourceConfig(id=collection.new_source_id(id_kind or kind), kind=kind,
                              name=collection.free_name(name, "leaf"), settings=settings)
        collection.sources.append(config)
        made.append(config)
        return config

    def camera(pick: Pick) -> SourceConfig:
        from sprigcast.app.names import short_name

        if pick.source:
            return collection.source(pick.source)
        return _camera_of(collection, pick.device) or add("camera", short_name(pick.name, "Capture Card"
                                                          if is_capture_card(pick.name) else "Camera"),
                                                          camera_settings(pick.device))

    def source_for(part: str) -> SourceConfig:
        pick = choice.parts[part]
        if part == "camera" or (part == "game" and pick is not None and (pick.device is not None or pick.source)):
            return camera(pick)
        if part == "game":
            settings = {"mode": "any", "cursor": False}
            kept = next((c for c in collection.sources if c.kind == "game_capture" and c.settings.get("mode") == "any"), None)
            return kept or add("game_capture", "Game", settings, "game")
        if part == "screen":
            index = pick.device.index
            kept = next((c for c in collection.sources if c.kind == "display_capture"
                         and c.settings.get("monitor") == index), None)
            return kept or add("display_capture", tr("Screen {n}", n=index), {"monitor": index, "cursor": True}, "display")
        kept = next((c for c in collection.sources if c.kind == "chat"), None)
        if kept is not None:
            return kept
        from sprigcast.sources.chat import DEFAULTS

        canvas = collection.canvas(bloom.canvas)
        tall = canvas.height > canvas.width
        wide, high = (0.6, 0.24) if tall else (0.22, 0.46)
        return add("chat", "Chat", {**DEFAULTS, "width": round(canvas.width * wide), "height": round(canvas.height * high),
                                    "size": round(canvas.width / 27 if tall else canvas.height / 40)})

    def size_of(part: str, source: SourceConfig) -> tuple[int, int] | None:
        if source.id in sizes:
            return sizes[source.id]
        if part == "screen":
            device = choice.parts[part].device
            return device.width, device.height
        if source.kind == "game_capture":
            return None
        width, height = source.settings.get("width"), source.settings.get("height")
        return (int(width), int(height)) if width and height else None

    template = BY_KEY[choice.template]
    on = set(choice.parts) - set(PLUGINS)
    main = main_part(choice.template, on)
    sources = {part: source_for(part) for part in ("camera", "game", "screen", "chat") if part in on}
    sprig = collection.give_sprig(bloom)
    pictures: dict[str, SourceConfig] = {}
    for layout in [sprig, *(s for s in collection.shapes(sprig) if s is not sprig)]:
        canvas = collection.canvas(layout.canvas)
        tall = canvas.height > canvas.width
        placed = boxes(choice.template, on, tall)
        if choice.template != "blank" and not any(box == WHOLE for _part, box in placed):
            from sprigcast.app.starter import BACKGROUND

            back = add("color", "Background", {"color": BACKGROUND, "width": canvas.width, "height": canvas.height}, "bg")
            layout.items.append(SceneItem(source=back.id))
        if template.title:
            _title(collection, layout, canvas, template.title, pictures)
        for part, box in placed:
            layout.items.append(_item(sources[part], box, canvas, size_of(part, sources[part]), part == main or
                                      (tall and part == "camera")))
    return made


def _title(collection, layout: Scene, canvas, name: str, pictures: dict) -> None:
    """The starter kit's words and sloth for this screen."""
    from sprigcast.app.starter import _sloth_item, title_item

    layout.items.append(title_item(collection, name, canvas))
    layout.items.append(_sloth_item(collection, pictures, name, canvas))


def _camera_of(collection: SceneCollection, device) -> SourceConfig | None:
    """The garden's own source for this camera, if it has one."""
    return next((c for c in collection.sources if c.kind == "camera"
                 and ((device.path and c.settings.get("path") == device.path) or c.settings.get("name") == device.name)), None)


# What a row can use -------------------------------------------------------------------------------------------

def find_devices() -> Found:
    from sprigcast.sources.camera import list_cameras
    from sprigcast.sources.win32_enum import list_monitors

    return Found(list_cameras(), list_monitors() if systems.has("screen_capture") else [])


def picks_for(collection: SceneCollection, found: Found) -> dict[str, list[Pick]]:
    """Each device row's choices, the likeliest first: a real camera before another app's virtual one, and one the
    garden already uses before the rest."""
    def cameras(cards: bool) -> list[Pick]:
        listed = [c for c in found.cameras if is_capture_card(c.name) == cards]
        listed.sort(key=lambda c: (is_virtual(c.name), _camera_of(collection, c) is None))
        return [Pick(c.name, c) for c in listed]

    game = cameras(True)
    if systems.has("game_capture"):
        game.append(Pick(tr("Any Full-Screen Game")))
    screens = sorted(found.monitors, key=lambda m: not m.primary)
    return {"camera": cameras(False), "game": game, "screen": [Pick(tr("Screen {n}", n=m.index), m) for m in screens]}


# The sheet ----------------------------------------------------------------------------------------------------

class _Finder(QObject):
    found = Signal(object)

    def start(self, find: Callable[[], Found]) -> None:
        def work() -> None:
            try:
                got = find()
            except Exception as exc:  # noqa: BLE001 (the rows say nothing was found)
                log.warning("new bloom: devices couldn't be listed: %s", exc)
                got = Found()
            try:
                self.found.emit(got)
            except RuntimeError:  # the sheet closed meanwhile
                pass
        threading.Thread(target=work, name="new-bloom-devices", daemon=True).start()


def _shaded(box: QRectF, colour: QColor) -> QRadialGradient:
    """The app's raised fill (theme.raised) for a painted shape: its colour, a little darker just inside the edges."""
    fill = QRadialGradient(box.center(), max(box.width(), box.height()) * 0.6)
    fill.setColorAt(0.0, colour)
    fill.setColorAt(0.6, colour)
    fill.setColorAt(1.0, QColor(theme.shade(colour.name(), -0.1)))
    return fill


class TemplateTile(QAbstractButton):
    """One Start From choice: its little picture (painted, no image) over its name, ringed when picked."""

    def __init__(self, template: Template):
        super().__init__()
        self.template = template
        self.setText(tt(template.name))
        self.setAccessibleName(self.text())
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(118)
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.ExtraBold)
        self.setFont(font)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(140, 118)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        picked, light = self.isChecked(), theme.mode_in_use == "light"
        p.setBrush(QColor(theme.RAISED_HOVER if self.underMouse() and not picked else theme.RAISED))
        p.setPen(QPen(QColor(theme.TEXT_BRIGHT if picked else theme.ACCENT if self.hasFocus() else theme.CARD_EDGE), 2 if picked else 1))
        p.drawRoundedRect(card, 14, 14)
        frame = QRectF(card.left() + 10, card.top() + 10, card.width() - 20, card.height() - 44)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.mix(theme.TEXT_BRIGHT, theme.RAISED, 0.12) if light else theme.FIELD))
        p.drawRoundedRect(frame, 8, 8)
        if self.template.colour:
            inside = frame.adjusted(6, 6, -6, -6)
            colour = QColor(self.template.colour)
            colour = colour if self.template.small == "chat" else colour.lighter(175) if light else colour.lighter(112)
            p.setPen(QPen(colour.darker(125), 1))
            p.setBrush(_shaded(inside, colour))
            p.drawRoundedRect(inside, 5, 5)
            if self.template.small:
                chat = self.template.small == "chat"  # each where the bloom has it
                w, h = inside.width() * (0.22 if chat else 0.25), inside.height() * (0.56 if chat else 0.4)
                y = inside.top() + inside.height() * 0.2 if chat else inside.bottom() - h - 4
                small, colour = QRectF(inside.right() - w - 4, y, w, h), QColor("#a6cf3f" if chat else "#2aa596")
                p.setPen(QPen(colour.darker(135), 1))
                p.setBrush(_shaded(small, colour))
                p.drawRoundedRect(small, 3, 3)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        font = p.font()
        room = card.width() - 8
        while p.fontMetrics().horizontalAdvance(self.text()) > room and font.pixelSize() > 10:  # smaller, never cut
            font.setPixelSize(font.pixelSize() - 1)
            p.setFont(font)
        p.drawText(QRectF(card.left() + 4, frame.bottom(), room, card.bottom() - frame.bottom()),
                   Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class PartRow(QFrame):
    """A thing that can go in the bloom: its tile, its name, the device it uses (a list when there's more than one) and
    a switch. A click anywhere on the row turns it on or off."""

    turned = Signal()

    def __init__(self, key: str, name: str, tile: tuple[str, str], left: bool = False, last: bool = False):
        super().__init__()
        self.key, self.name = key, tt(name)
        self.picks: list[Pick] = []
        self.pick: Pick | None = None
        self.touched = False  # turned by hand: a template picked later leaves it as it is
        self.ready = False
        self._detail = ""
        self.setObjectName("partRow")
        # (0.8 flat) a flat row on hairlines: a line under it (not the last), and one between the two columns
        lines = ("" if last else f" border-bottom: 1px solid {theme.PANE_LINE};") + (f" border-right: 1px solid {theme.PANE_LINE};" if left else "")
        self.setStyleSheet(f"#partRow {{ background: transparent; border: none; border-radius: 0px;{lines} }}"
                           f"#partRow:hover {{ background: {theme.RAISED}; }}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(40)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(10)
        mark = QLabel()
        # (Petal 01-02, user 12-27 "simple line icons": no coloured tiles in lists either) the plain drawing in
        # the words' ink
        mark.setPixmap(icons.icon("button:" + tile[0], theme.TEXT, 22).pixmap(22, 22))
        mark.setStyleSheet("background: transparent;")
        row.addWidget(mark)
        label = QLabel(self.name)
        label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        row.addWidget(label)
        self.detail = QPushButton()
        self.detail.setAutoDefault(False)
        self.detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.detail.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {theme.LABEL}; font-weight: 600; padding: 4px 0px;"
            f" text-align: left; min-width: 0px; }} QPushButton:enabled:hover {{ color: {theme.TEXT_BRIGHT}; }}"
            f"QPushButton:focus {{ color: {theme.TEXT_BRIGHT}; text-decoration: underline; }}")
        self.detail.clicked.connect(self._choose)
        self._chevron = QLabel(self.detail)  # (Petal 411) the same chevron as every drop-down, not a solid ▾
        self._chevron.setPixmap(icons.pixmap("chevron-down", theme.LABEL, 14))
        self._chevron.setFixedSize(14, 14)
        self._chevron.setStyleSheet("background: transparent;")
        self._chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._chevron.hide()
        self._choosing = False
        row.addWidget(self.detail, 1)
        self.switch = Switch()
        self.switch.setAccessibleName(self.name)
        self.switch.clicked.connect(self._by_hand)
        row.addWidget(self.switch)
        self.say(tr("Looking…"))

    def _by_hand(self) -> None:
        self.touched = True
        self.turned.emit()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.switch.isEnabled() and self.rect().contains(event.position().toPoint()):
            self.switch.click()
        super().mouseReleaseEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        event.accept()  # a press here isn't the start of dragging the sheet

    def say(self, words: str, tip: str = "", choose: bool = False) -> None:
        """The grey words after the name; choose: they open the list of devices."""
        self._detail, self._choosing = words, choose
        self.detail.setEnabled(choose)
        self.detail.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not choose)
        self.detail.setCursor(Qt.CursorShape.PointingHandCursor)
        self.detail.setToolTip(tip or words)
        self.detail.setAccessibleName(f"{self.name}: {words}")
        self._fit()

    def offer(self, picks: list[Pick], none: str) -> None:
        """The devices found, the first one picked; none: what's said when there are none (its switch stays off)."""
        self.picks, self.ready = picks, True
        self.pick = picks[0] if picks else None
        self.switch.setEnabled(bool(picks))
        if not picks:
            self.switch.setChecked(False)
        self.say(picks[0].name if picks else none, choose=len(picks) > 1)

    def _choose(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        for pick in self.picks:
            action = menu.addAction(pick.name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(pick is self.pick)
            action.triggered.connect(lambda _=False, chosen=pick: self._use(chosen))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.detail.mapToGlobal(self.detail.rect().bottomLeft()))

    def _use(self, pick: Pick) -> None:
        self.pick = pick
        self.say(pick.name, choose=True)
        if not self.switch.isChecked():  # picking a device means you want it
            self.switch.click()

    def _fit(self) -> None:
        """The device's name, cut short when it must, then (when it opens a list) the drop-downs' own chevron."""
        words = self._detail
        metrics = self.detail.fontMetrics()
        tail = 22 if self._choosing else 0
        if metrics.horizontalAdvance(words) + tail > self.detail.width() > 20:
            words = metrics.elidedText(self._detail, Qt.TextElideMode.ElideRight, self.detail.width() - tail)
        self.detail.setText(words.replace("&", "&&"))
        chevron = self._chevron
        chevron.setVisible(self._choosing)
        chevron.move(metrics.horizontalAdvance(words) + 6, (self.detail.height() - chevron.height()) // 2)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.layout().activate()
        self._fit()


class NewBloomSheet(CardDialog):
    WIDE = 1040

    def __init__(self, parent, collection: SceneCollection, canvas_id: str, *, can_turn_on: bool = True,
                 plugins_dir=None, find: Callable[[], Found] = find_devices, folder: str | None = None):
        """canvas_id: the canvas you're building on. can_turn_on: a canvas that's off may be picked (not while live).
        folder: the folder picked in the Blooms list, where it starts."""
        room = screen_room(parent)
        super().__init__("New Bloom", parent, width=min(self.WIDE, room.width() - 24 if room is not None else self.WIDE))
        self.collection, self.plugins_dir, self.find = collection, plugins_dir, find
        self._named = False  # the name is yours once you type; until then it follows Start From
        self._started = False
        # (0.8 flat, Petal newbloom.js) the head bar with the bloom tile, flat sections, the foot bar
        self.flat_shell(("bloom", "green"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)

        line = QHBoxLayout()
        line.setContentsMargins(24, 12, 20, 14)
        line.setSpacing(16)
        self.name = self.line_edit("Name")
        self.name.setStyleSheet(FIELD_STYLE)
        self.name.setFixedHeight(38)
        self.name.setMinimumWidth(180)
        self.name.setAccessibleName(tt("Name"))
        self.name.textEdited.connect(self._typed)
        self.name.textChanged.connect(lambda _t: self._ready())
        line.addLayout(self._labelled("Name", self.name), 1)
        self.canvas = self._canvas_pick(canvas_id, can_turn_on)
        if self.canvas is not None:
            line.addLayout(self._labelled("Canvas", self.canvas))
        # (Petal's Build pop-ups, user OK 2026-12-22) Name | Canvas | Folder on one line; the folder starts as the
        # one picked in the Blooms list
        # (Petal ONE-PANEL-SPEC, user 12-28 "we dont need bloom folder") no Folder pick: blooms are one plain list
        self.folder = self._folder_pick(canvas_id, None)
        self.folder.hide()
        self.body.addLayout(line)

        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.tiles: dict[str, TemplateTile] = {}
        for template in TEMPLATES:
            tile = TemplateTile(template)
            tile.clicked.connect(lambda _=False, key=template.key: self.start_from(key))
            tiles.addWidget(tile, 1)
            self.tiles[template.key] = tile
        starts = self.flat_section("Start From", margins=(16, 12, 16, 12))
        starts.addLayout(tiles)

        holds = self.flat_section("What Goes in It", spacing=0, margins=(0, 0, 0, 0))
        grid = QGridLayout()
        grid.setSpacing(0)
        self.rows: dict[str, PartRow] = {}
        last = (len(PARTS) - 1) // 2
        for i, (key, name, tile) in enumerate(PARTS):
            row = PartRow(key, name, tile, left=i % 2 == 0, last=i // 2 == last)
            grid.addWidget(row, i // 2, i % 2)
            grid.setColumnStretch(i % 2, 1)
            self.rows[key] = row
        holds.addLayout(grid)
        self.create = self.add_buttons("Create")
        self.sum = QLabel()
        self.sum.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 12px; background: transparent;")
        self.button_row.insertWidget(0, self.sum, 1)
        if self.canvas is not None:
            self.canvas.picked.connect(lambda _v: self._say_where())
        self._say_where()
        self._say_plain_rows()
        self.start_from("gameplay")

    def _labelled(self, words: str, box) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(6)
        column.addWidget(field_label(words))
        column.addWidget(box)
        return column

    def _canvas_pick(self, here: str, can_turn_on: bool) -> Segmented | None:
        """Horizontal | Vertical | Both, from the canvases this garden has; None with only one to use."""
        self._canvases = [c for c in self.collection.canvases if c.enabled or can_turn_on]
        on = [c.id for c in self.collection.canvases if c.enabled]
        self._here = here
        if len(self._canvases) < 2:
            return None
        names = [(c.id, c.id.capitalize()) for c in self._canvases]
        # (user 2026-12-16 "get live faster") with both canvases on, a bloom starts on both, already linked
        pick = Segmented([*names, ("both", "Both" if len(names) == 2 else "All")], "both" if len(on) > 1 and here in on else here)
        for canvas in self._canvases:
            if not canvas.enabled:
                pick.buttons[canvas.id].setToolTip(tr("Turns the {name} canvas on", name=tt(canvas.id.capitalize())))
        return pick

    def _folder_pick(self, here: str, picked: str | None):
        """The bloom folders on this canvas as a drop-down (its colour dot, its name, ✓ on the picked one), No Folder,
        and New Folder… to make one without leaving the sheet (Petal 2026-12-23)."""
        from sprigcast.app.menu_look import TICKED, V1Menu, line_icon
        from sprigcast.app.transitions_panel import MENU_STYLE, KindPick

        folders = self.collection.folders_for(here)
        self._folder = next((f.name for f in folders if f.id == picked), None)
        button = KindPick()
        button.setStyleSheet(button.styleSheet() + f"QPushButton {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                             " border-radius: 10px; }" f"QPushButton:hover {{ border-color: {theme.ACCENT}; }}")  # (Petal 411) a pick: the field look
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(tt("Folder"))
        menu = V1Menu("", button)
        menu.setProperty("menuPlain", True)  # a list of names: no job tiles
        menu.setStyleSheet(menu.styleSheet() + MENU_STYLE)
        menu.anchor_right = button  # under it, right edges lined up: it never runs off the sheet
        colours = {f.name: f.colour for f in folders}
        picks: dict = {}

        def use(name: str | None) -> None:
            self._folder = name
            button.setText(name if name is not None else tt("No Folder"))
            colour = colours.get(name) if name is not None else None
            button.dot.setPixmap(_dot_pixmap(colour) if colour else QPixmap())
            button.dot.setVisible(colour is not None)
            for key, action in picks.items():
                action.setProperty(TICKED, key == name)
            # as wide as its name (the label inside doesn't widen the button by itself)
            words = button.name.fontMetrics().horizontalAdvance(button.text())
            button.setFixedWidth(16 + (20 if colour else 0) + words + 8 + 16 + 14 + 4)

        def new_folder() -> None:
            from sprigcast.app import card as popups

            name, ok = popups.ask_text(self, tr("New folder"), tr("Folder name"), primary="Add",
                                       placeholder=tr("Main Blooms"))
            name = name.strip() if ok else ""
            if not name:
                return
            if name not in colours:  # made by Create, on each canvas the bloom goes on
                from sprigcast.core.scene import FOLDER_COLOURS

                colours[name] = FOLDER_COLOURS[len(folders) % len(FOLDER_COLOURS)]
                action = menu.addAction(_dot_icon(colours[name]), name.replace("&", "&&"))
                action.triggered.connect(lambda _=False, n=name: use(n))
                menu.insertAction(self._none_pick, action)
                picks[name] = action
            use(name)

        for folder in folders:
            action = menu.addAction(_dot_icon(folder.colour), folder.name.replace("&", "&&"))
            action.triggered.connect(lambda _=False, n=folder.name: use(n))
            picks.setdefault(folder.name, action)
        menu.addSeparator()
        self._none_pick = menu.addAction(tt("No Folder"))
        self._none_pick.triggered.connect(lambda _=False: use(None))
        picks[None] = self._none_pick
        menu.addAction(line_icon("plus"), tt("New Folder…")).triggered.connect(lambda _=False: new_folder())
        button.setMenu(menu)
        button.dot = QLabel(button)
        button.dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        button.dot.setStyleSheet("background: transparent;")
        button.layout().insertWidget(0, button.dot)
        button.layout().setContentsMargins(16, 0, 14, 0)
        button.layout().setSpacing(8)
        button.use = use
        use(self._folder)
        return button

    def _say_where(self) -> None:
        shapes = self.canvases()
        if len(shapes) > 1:
            where = tr("Shows Horizontal and Vertical") if len(shapes) == 2 else tr("Shows on every canvas")
        else:
            where = tr("Shows {shape} only", shape=tt(shapes[0].capitalize()))
        self.sum.setText(tr("{where}. You can change all of this later.", where=where))  # (Petal 408) a hint is a sentence

    def canvases(self) -> list[str]:
        value = self.canvas.value() if self.canvas is not None else self._here
        return [c.id for c in self._canvases] if value == "both" else [value]

    def _say_plain_rows(self) -> None:
        """The rows that need no device: chat, and the plugins (added from the Plugin Store by Create when needed)."""
        chat = self.rows["chat"]
        chat.say(tt("All Places"))
        chat.ready = True
        for key, kind in PLUGINS.items():
            words, tip, can = plugin_line(kind, self.plugins_dir)
            row = self.rows[key]
            row.ready = True
            row.switch.setEnabled(can)
            row.say(words, tip)

    # Choosing

    def _typed(self, text: str) -> None:
        self._named = bool(text.strip())

    def start_from(self, key: str) -> None:
        self.template = key
        self.tiles[key].setChecked(True)
        if not self._named:
            self.name.setText(tt(BY_KEY[key].name) if key != "blank" else "")
            self.name.selectAll()
        self._set_rows()

    def _set_rows(self) -> None:
        for key, row in self.rows.items():
            if not row.touched:
                row.switch.setChecked(row.switch.isEnabled() and key in BY_KEY[self.template].parts)

    def _ready(self) -> None:
        if hasattr(self, "create"):
            self.create.setEnabled(bool(self.name.text().strip()))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._started:
            self._started = True
            self.name.setFocus()
            self.name.selectAll()
            self._finder = _Finder(self)
            self._finder.found.connect(self.fill)
            self._finder.start(self.find)

    def fill(self, found: Found) -> None:
        """The devices are listed: each row names its own."""
        if self.rows["camera"].ready:
            return
        picks = picks_for(self.collection, found)
        self.rows["camera"].offer(picks["camera"], tr("No Camera Found"))
        self.rows["game"].offer(picks["game"], tr("No Capture Card Found"))
        self.rows["screen"].offer(picks["screen"], tr("No Screen Found"))
        self._set_rows()

    def accept(self) -> None:
        if not self.name.text().strip():
            return
        if not self.rows["camera"].ready:  # Create pressed before the devices were in: list them now
            self.fill(self.find())
        super().accept()

    def choice(self) -> Choice:
        parts = {key: row.pick for key, row in self.rows.items() if row.switch.isChecked()}
        return Choice(self.name.text().strip(), self.canvases(), self.template, parts, self._folder)


def _dot_pixmap(colour: str, size: int = 12) -> QPixmap:
    """A folder's colour tag."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(colour))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return pix


def _dot_icon(colour: str) -> QIcon:
    return QIcon(_dot_pixmap(colour))


def plugin_line(kind: str, plugins_dir) -> tuple[str, str, bool]:
    """A plugin row's words, its tooltip and whether it can be turned on: what it shows, or the sign-in it needs."""
    from sprigcast import plugin_store
    from sprigcast.core.source import source_class

    shows = {"alerts": tr("Follows · Subs · Raids"), "now_playing": tr("The Song That's Playing")}[kind]
    plugin = next((p for p in plugin_store.catalog() if p.id == kind), None)
    here = source_class(kind) is not None
    if not here and (plugin is None or plugins_dir is None):
        return tr("Not on This Computer"), "", False
    needs = plugin_store.needs_sign_in(plugin.platforms) if plugin is not None else ""
    if needs:
        return tt("Sign In First"), tr(needs), False
    return shows, "" if here else tr("Adds the plugin from the Plugin Store too"), True


def ask(window) -> Choice | None:
    """The sheet over the main window; None when it's cancelled."""
    from sprigcast.app.modal import modal

    sheet = NewBloomSheet(window, window.collection, window.build_canvas, plugins_dir=window.plugins_dir,
                          can_turn_on=window.streaming is None and window.recording is None,
                          folder=window.selected_folder_id)
    try:
        return sheet.choice() if modal(sheet) else None
    finally:
        sheet.deleteLater()
