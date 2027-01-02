"""New Sprig (Petal's 0.7 Build pop-ups, user OK 2026-12-22): the name, the canvas and the folder on one line, what
to start from, and the blooms to put it in. Create makes the sprig, its first leaf and puts it in those blooms in
one go, then opens it.

    Name [Face Cam        ]   Canvas (Horizontal | Vertical | Both)   Folder [● Nested Sprigs ▾]
    Start From   [Blank] [Face Cam] [Game] [Chat Box] [Name Bar] [Plugin]
    Put It In    Gaming (on)   Just Chatting   Starting Soon ...                  [All Blooms]
    Face Cam uses Logitech C920. Opens inside the sprig next.                  Cancel  Create

`fill` is plain data in, data out, so it's tested without a screen. A device already in the garden is used again,
never opened twice; devices are listed on a worker once the sheet shows, so it opens at once. Plugin hands over to
the Plugin Sprig menu, which makes a plugin's own sprig in the Plugins folder."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import line_icon
from sprigcast.app.card import BAR_BUTTON, FIELD_STYLE, CardDialog, flat_bar_row, screen_room
from sprigcast.app.live_stage import Switch
from sprigcast.app.new_bloom import Found, Pick, _camera_of, _item, _shaded, find_devices, picks_for
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.sources.camera import is_capture_card

Box = tuple[float, float, float, float]  # x, y, width, height as shares of the canvas


@dataclass(frozen=True)
class Start:
    key: str
    name: str
    uses: str = ""  # the device row it needs: "camera", "game" or nothing


STARTS = (Start("blank", "Blank"), Start("face_cam", "Face Cam", "camera"), Start("game", "Game", "game"),
          Start("chat", "Chat Box"), Start("name_bar", "Name Bar"), Start("plugin", "Plugin"))
BY_KEY = {s.key: s for s in STARTS}
# where each start's leaf goes on a wide and on a tall canvas, and whether it fills its box
SPOTS: dict[str, tuple[Box, Box, bool]] = {
    "face_cam": ((0.736, 0.725, 0.25, 0.25), (0.0, 0.11, 1.0, 0.29), True),
    "game": ((0.0, 0.0, 1.0, 1.0), (0.0, 0.0, 1.0, 1.0), True),
    "chat": ((0.765, 0.24, 0.22, 0.46), (0.16, 0.5, 0.6, 0.24), False),
}


@dataclass
class SprigChoice:
    name: str
    canvases: list[str]
    start: str = "blank"
    pick: Pick | None = None  # the device Face Cam or Game uses
    blooms: list[str] = field(default_factory=list)  # bloom ids (each family's first): it goes in them and their twins
    folder: str | None = None  # a sprig folder's id, or None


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


# Making -------------------------------------------------------------------------------------------------------

def fill(collection: SceneCollection, part: Scene, choice: SprigChoice, camera_settings: Callable[[Any], dict],
         sizes: dict[str, tuple[int, int]] | None = None) -> list[SourceConfig]:
    """Put the start's leaf in each of the sprig's layouts. Returns the sources it had to make."""
    from sprigcast.app.names import short_name

    made: list[SourceConfig] = []
    sizes = sizes or {}
    if choice.start in ("blank", "plugin"):
        return made

    def add(kind: str, name: str, settings: dict, id_kind: str = "") -> SourceConfig:
        config = SourceConfig(id=collection.new_source_id(id_kind or kind), kind=kind,
                              name=collection.free_name(name, "leaf"), settings=settings)
        collection.sources.append(config)
        made.append(config)
        return config

    def device() -> SourceConfig:
        pick = choice.pick
        if pick is not None and pick.source:
            return collection.source(pick.source)
        if pick is not None and pick.device is not None:
            return _camera_of(collection, pick.device) or add(
                "camera", short_name(pick.name, "Capture Card" if is_capture_card(pick.name) else "Camera"),
                camera_settings(pick.device))
        kept = next((c for c in collection.sources if c.kind == "game_capture" and c.settings.get("mode") == "any"), None)
        return kept or add("game_capture", "Game", {"mode": "any", "cursor": False}, "game")

    layouts = [part, *(s for s in collection.shapes(part) if s is not part)]
    first = collection.canvas(part.canvas)
    if choice.start in ("face_cam", "game"):
        source = device()
    elif choice.start == "chat":
        from sprigcast.sources.chat import DEFAULTS

        source = next((c for c in collection.sources if c.kind == "chat"), None)
        if source is None:
            tall = first.height > first.width
            wide, high = (0.6, 0.24) if tall else (0.22, 0.46)
            source = add("chat", "Chat", {**DEFAULTS, "width": round(first.width * wide),
                                          "height": round(first.height * high),
                                          "size": round(first.width / 27 if tall else first.height / 40)})
    else:  # name_bar: your name on a soft box, bottom left
        size = max(28, min(first.width, first.height) // 22)
        source = add("text", "Name Bar", {"text": tr("Your Name"), "size": size, "bold": True, "box": True,
                                          "box_padding": max(12, size // 2)}, "text")
    for layout in layouts:
        canvas = collection.canvas(layout.canvas)
        tall = canvas.height > canvas.width
        if choice.start == "name_bar":
            edge = min(canvas.width, canvas.height) * 0.04
            low = 0.78 if tall else 0.86  # (a tall one keeps clear of a phone app's captions)
            layout.items.append(SceneItem(source=source.id, x=edge, y=canvas.height * low))
            continue
        wide_box, tall_box, fills = SPOTS[choice.start]
        size = sizes.get(source.id)
        if size is None and source.settings.get("width") and source.settings.get("height"):
            size = (int(source.settings["width"]), int(source.settings["height"]))
        layout.items.append(_item(source, tall_box if tall else wide_box, canvas,
                                  None if source.kind == "game_capture" else size, fills))
    return made


# The sheet ----------------------------------------------------------------------------------------------------

class StartTile(QAbstractButton):
    """One Start From choice: its little picture (painted) over its name, ringed when picked."""

    def __init__(self, start: Start):
        super().__init__()
        self.start = start
        self.setText(tt(start.name))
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
        # (Petal 01-02) in Light the picture's frame is dark green: the bulb in the light ink there, not the words'
        light = theme.mode_in_use == "light"
        self._bulb = line_icon("bulb", 26, theme.RAISED if light else None) if start.key == "plugin" else None

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(140, 118)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        picked, light = self.isChecked(), theme.mode_in_use == "light"
        p.setBrush(QColor(theme.RAISED_HOVER if self.underMouse() and not picked else theme.RAISED))
        p.setPen(QPen(QColor(theme.TEXT_BRIGHT if picked else theme.ACCENT if self.hasFocus() else theme.CARD_EDGE),
                      2 if picked else 1))
        p.drawRoundedRect(card, 14, 14)
        frame = QRectF(card.left() + 10, card.top() + 10, card.width() - 20, card.height() - 44)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.mix(theme.TEXT_BRIGHT, theme.RAISED, 0.12) if light else theme.FIELD))
        p.drawRoundedRect(frame, 8, 8)
        inside = frame.adjusted(6, 6, -6, -6)
        key = self.start.key
        box = colour = None
        if key == "face_cam":
            w, h = inside.width() * 0.34, inside.height() * 0.42
            box, colour = QRectF(inside.right() - w, inside.bottom() - h, w, h), "#2aa596"
        elif key == "game":
            box, colour = inside, "#3a5ba8"
        elif key == "chat":
            w = inside.width() * 0.22
            box, colour = QRectF(inside.right() - w, inside.top(), w, inside.height()), "#8a4fd8"
        elif key == "name_bar":
            box, colour = QRectF(inside.left(), inside.bottom() - 9, inside.width() * 0.6, 9), "#3b82e0"
        if box is not None:
            fill = QColor(colour).lighter(118) if light else QColor(colour)
            p.setPen(QPen(fill.darker(125), 1))
            p.setBrush(_shaded(box, fill))
            p.drawRoundedRect(box, 4, 4)
        if self._bulb is not None:
            self._bulb.paint(p, int(frame.center().x() - 14), int(frame.center().y() - 14), 28, 28)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        font = p.font()
        room = card.width() - 8
        while p.fontMetrics().horizontalAdvance(self.text()) > room and font.pixelSize() > 10:  # smaller, never cut
            font.setPixelSize(font.pixelSize() - 1)
            p.setFont(font)
        p.drawText(QRectF(card.left() + 4, frame.bottom(), room, card.bottom() - frame.bottom()),
                   Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class BloomRow(QFrame):
    """A bloom it can go in: its name and a switch. A click anywhere on the row turns it on or off."""

    def __init__(self, bloom_id: str, name: str, has: bool, right: bool = True, last: bool = True):
        super().__init__()
        self.bloom_id = bloom_id
        self.setObjectName("bloomRow")
        # (0.8 flat) a flat row on hairlines: a line under it (not the last row), one between the columns
        lines = ("" if last else f" border-bottom: 1px solid {theme.PANE_LINE};") + ("" if right else f" border-right: 1px solid {theme.PANE_LINE};")
        self.setStyleSheet(f"#bloomRow {{ background: transparent; border: none; border-radius: 0px;{lines} }}"
                           f"#bloomRow:hover {{ background: {theme.RAISED}; }}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(40)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(10)
        mark = QLabel()
        # (Petal 01-02, user 12-27) a plain line icon, not a green tile
        mark.setPixmap(icons.icon("button:bloom", theme.TEXT, 22).pixmap(22, 22))
        mark.setStyleSheet("background: transparent;")
        row.addWidget(mark)
        self.label = QLabel(name)
        self.label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        self.label.setMinimumWidth(40)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.label.setToolTip(name)
        row.addWidget(self.label, 1)
        self.switch = Switch()
        self.switch.setAccessibleName(name)
        row.addWidget(self.switch)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.switch.click()
        super().mouseReleaseEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        event.accept()  # a press here isn't the start of dragging the sheet


class NewSprigSheet(CardDialog):
    WIDE = 1040

    def __init__(self, parent, collection: SceneCollection, canvas_id: str, bloom: Scene | None = None, *,
                 folder: str | None = None, find: Callable[[], Found] = find_devices):
        """canvas_id: the canvas you're building on (where its shape starts, user 2026-12-09). bloom: the bloom open,
        switched on under Put It In. folder: the sprig folder picked in the Sprigs list."""
        from sprigcast.app.segmented import Segmented

        room = screen_room(parent)
        super().__init__("New Sprig", parent, width=min(self.WIDE, room.width() - 24 if room is not None else self.WIDE))
        self.collection, self.find = collection, find
        self.picks: list[Pick] = []
        self.pick: Pick | None = None
        self._named = False
        self._started = False
        # (0.8 flat, Petal newsprig) the head bar with the sprig tile, flat sections, the foot bar
        self.flat_shell(("sprig", "green"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)

        line = QHBoxLayout()
        line.setContentsMargins(24, 12, 20, 14)
        line.setSpacing(16)
        self.name = self.line_edit("Webcam frame, Alerts, Brand bar")
        self.name.setStyleSheet(FIELD_STYLE + f"QLineEdit:disabled {{ color: {theme.MUTED}; background: transparent;"
                                f" border-color: {theme.BUTTON_OFF_EDGE}; placeholder-text-color: {theme.MUTED}; }}")
        self.name.setFixedHeight(38)
        self.name.setMinimumWidth(180)
        self.name.setAccessibleName(tt("Name"))
        self.name.textEdited.connect(lambda text: setattr(self, "_named", bool(text.strip())))
        self.name.textChanged.connect(lambda _t: self._ready())
        line.addLayout(self._labelled("Name", self.name), 1)
        ids = [c.id for c in collection.canvases]
        self._here = canvas_id if canvas_id in ids else bloom.canvas if bloom is not None else ids[0]
        self.canvas = None
        if len(ids) > 1:
            names = [(c.id, c.id.capitalize()) for c in collection.canvases]
            self.canvas = Segmented([*names, ("both", "Both" if len(names) == 2 else "All")], self._here)
            self.canvas.picked.connect(lambda _v: self._say())
            # (Petal 2026-12-23) off for a plugin: the picked side goes quiet like Folder, not the live silver pick
            self.canvas.setStyleSheet(self.canvas.styleSheet()
                                      + f"QFrame#segmented:disabled {{ background: transparent;"
                                      f" border-color: {theme.BUTTON_OFF_EDGE}; }}"
                                      "QFrame#segmented QPushButton:checked:disabled {"
                                      f" background: transparent; color: {theme.MUTED};"
                                      f" border: 1px solid {theme.BUTTON_OFF_EDGE}; }}"
                                      f"QFrame#segmented QPushButton:disabled {{ color: {theme.MUTED}; }}")
            line.addLayout(self._labelled("Canvas", self.canvas))
        self.folder = self._folder_pick(folder)
        line.addLayout(self._labelled("Folder", self.folder))
        self.body.addLayout(line)

        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.tiles: dict[str, StartTile] = {}
        for start in STARTS:
            tile = self.tiles[start.key] = StartTile(start)
            tile.clicked.connect(lambda _=False, key=start.key: self.start_from(key))
            tiles.addWidget(tile, 1)
        starts = self.flat_section("Start From", margins=(16, 12, 16, 12))
        starts.addLayout(tiles)

        puts = self.flat_section("Put It In", spacing=0, margins=(0, 0, 0, 0))
        head = flat_bar_row(self.body.itemAt(self.body.count() - 1).widget())  # the note and All Blooms ride in the bar
        quiet = QLabel(tr("Edits show in every bloom it's in."))
        quiet.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
        head.addWidget(quiet)
        head.addStretch(1)
        self.all = QPushButton(tt("All Blooms"))
        self.all.setStyleSheet(theme.button_style(14, "0px 14px") + BAR_BUTTON)
        self.all.setFixedHeight(28)  # (Petal 412) air above and below it in the 40 px bar
        self.all.setAutoDefault(False)
        self.all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.all.clicked.connect(self._all)
        head.addWidget(self.all)
        grid = QGridLayout()
        grid.setSpacing(0)
        self.blooms: list[BloomRow] = []
        open_family = {b.id for b in collection.linked_with(bloom.id)} if bloom is not None else set()
        shows = [s for s in collection.scenes if s.kind == "show"]
        ids = {s.id for s in shows}
        families = [s for s in shows if s.linked_to not in ids]  # one row a family, as Add to Blooms…
        last = (len(families) - 1) // 3
        for i, show in enumerate(families):
            bloom_id, name = show.id, show.name
            row = BloomRow(bloom_id, name, False, right=i % 3 == 2 or i == len(families) - 1, last=i // 3 == last)
            row.switch.setChecked(bloom_id in open_family)
            grid.addWidget(row, i // 3, i % 3)
            self.blooms.append(row)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        if self.blooms:
            puts.addLayout(grid)
        else:
            none = QLabel(tr("No blooms yet: it waits in the Sprigs list until you put it in one."))
            none.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent; padding: 12px 20px;")
            puts.addWidget(none)
            self.all.hide()

        self.create = self.add_buttons("Create")
        self.sum = QLabel()
        self.sum.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 12px; background: transparent;")
        self.button_row.insertWidget(0, self.sum, 1)
        self.start_from("blank")
        self._ready()

    def _labelled(self, words: str, box):
        from PySide6.QtWidgets import QVBoxLayout

        from sprigcast.app.card import field_label

        column = QVBoxLayout()
        column.setSpacing(6)
        column.addWidget(field_label(words))
        column.addWidget(box)
        return column

    def _folder_pick(self, picked: str | None):
        """The sprig folders as a drop-down (its colour dot, its name, ✓ on the picked one), then No Folder."""
        from sprigcast.app.menu_look import TICKED, V1Menu
        from sprigcast.app.transitions_panel import MENU_STYLE, KindPick

        folders = self.collection.part_folders()
        self._folder = picked if any(f.id == picked for f in folders) else None
        button = KindPick()
        button.setStyleSheet(button.styleSheet() + f"QPushButton {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                             " border-radius: 10px; }" f"QPushButton:hover {{ border-color: {theme.ACCENT}; }}")  # (Petal 411) a pick: the field look
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(tt("Folder"))
        menu = V1Menu("", button)
        menu.setStyleSheet(menu.styleSheet() + MENU_STYLE)
        menu.anchor_right = button
        picks = {}
        by_id = {f.id: f for f in folders}

        def use(folder_id: str | None) -> None:
            self._folder = folder_id
            folder = by_id.get(folder_id) if folder_id else None
            button.setText(folder.name if folder is not None else tt("No Folder"))
            button.dot.setPixmap(_dot_pixmap(folder.colour) if folder is not None else _dot_pixmap("#00000000"))
            button.dot.setVisible(folder is not None)
            for key, action in picks.items():
                action.setProperty(TICKED, key == folder_id)
            words = button.name.fontMetrics().horizontalAdvance(button.text())
            button.setFixedWidth(16 + (20 if folder is not None else 0) + words + 8 + 16 + 14 + 4)

        for folder in folders:
            action = menu.addAction(_dot_icon(folder.colour), folder.name.replace("&", "&&"))
            action.triggered.connect(lambda _=False, f=folder.id: use(f))
            picks[folder.id] = action
        if folders:
            menu.addSeparator()
        picks[None] = menu.addAction(tt("No Folder"))
        picks[None].triggered.connect(lambda _=False: use(None))
        button.setMenu(menu)
        button.dot = QLabel(button)
        button.dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        button.dot.setStyleSheet("background: transparent;")
        button.layout().insertWidget(0, button.dot)
        button.layout().setContentsMargins(16, 0, 14, 0)
        button.layout().setSpacing(8)
        use(self._folder)
        return button

    # Choosing

    def start_from(self, key: str) -> None:
        self.start = key
        self.tiles[key].setChecked(True)
        if not self._named:
            self.name.setText(tt(BY_KEY[key].name) if key not in ("blank", "plugin") else "")
            self.name.selectAll()
        self._use_device()
        self._ready()

    def _all(self) -> None:
        on = not all(row.switch.isChecked() for row in self.blooms)
        for row in self.blooms:
            row.switch.setChecked(on)

    def _use_device(self) -> None:
        """Face Cam takes the likeliest camera, Game the likeliest capture card (else a game capture)."""
        uses = BY_KEY[self.start].uses
        self.pick = None
        if uses and self.picks_by:
            self.pick = next(iter(self.picks_by.get(uses) or []), None)
        self._say()

    @property
    def picks_by(self) -> dict[str, list[Pick]]:
        return getattr(self, "_picks", {})

    def _say(self) -> None:
        if not hasattr(self, "sum"):
            return
        start = BY_KEY[self.start]
        if self.start == "plugin":
            self.sum.setText(tr("Pick the plugin next. It gets a sprig of its own in Plugins."))
            return
        first = ""
        if start.uses == "camera":
            first = tr("{name} uses {device}.", name=self._title(), device=self.pick.name) if self.pick else \
                tr("No camera found.")
        elif start.uses == "game":
            first = tr("{name} uses {device}.", name=self._title(), device=self.pick.name) if self.pick else \
                tr("Shows the game in front.")
        words = [first] if first else []
        self.sum.setText(" ".join([*words, tr("Opens inside the sprig next.")]))

    def _title(self) -> str:
        return self.name.text().strip() or tt(BY_KEY[self.start].name)

    def _ready(self) -> None:
        if hasattr(self, "create"):
            plugin = self.start == "plugin"
            self.create.setText(tt("Pick a Plugin") if plugin else tt("Create"))
            self.create.setEnabled(plugin or bool(self.name.text().strip()))
            self.name.setEnabled(not plugin)
            # its own sprig goes in the Plugins folder with a layout on every canvas, in no bloom yet: nothing to set
            for picker in (self.canvas, self.folder, self.all, *self.blooms):
                if picker is not None:
                    picker.setEnabled(not plugin)
            # (Petal 2026-12-23) a plugin's sprig names itself: say so instead of the examples
            self.name.setPlaceholderText(tt("Named After the Plugin") if plugin else tr("Webcam frame, Alerts, Brand bar"))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._started:
            self._started = True
            self.name.setFocus()
            from sprigcast.app.new_bloom import _Finder

            self._finder = _Finder(self)
            self._finder.found.connect(self.found)
            self._finder.start(self.find)

    def found(self, devices: Found) -> None:
        self._picks = picks_for(self.collection, devices)
        self._use_device()

    def canvases(self) -> list[str]:
        value = self.canvas.value() if self.canvas is not None else self._here
        return [c.id for c in self.collection.canvases] if value == "both" else [value]

    def accept(self) -> None:
        if self.start != "plugin" and not self.name.text().strip():
            return
        if BY_KEY[self.start].uses and not self.picks_by:  # Create before the devices were in: list them now
            self.found(self.find())
        super().accept()

    def choice(self) -> SprigChoice:
        return SprigChoice(self.name.text().strip(), self.canvases(), self.start, self.pick,
                           [row.bloom_id for row in self.blooms if row.switch.isChecked()], self._folder)


def ask(window) -> SprigChoice | None:
    """The sheet over the main window; None when it's cancelled."""
    from sprigcast.app.modal import modal

    scene = window._scene()
    bloom = scene if scene is not None and scene.kind == "show" else None
    if bloom is None and getattr(window, "last_bloom_id", None):
        last = window.collection.scene(window.last_bloom_id)
        bloom = last if last is not None and last.kind == "show" else None
    sheet = NewSprigSheet(window, window.collection, window.sprig_canvas, bloom, folder=window.selected_folder_id)
    try:
        return sheet.choice() if modal(sheet) else None
    finally:
        sheet.deleteLater()
