"""Add a Leaf (Petal's 0.7 Build pop-ups, user OK 2026-12-22): the + beside Leaves opens this sheet while a sprig is open.

    Add a Leaf  To Gameplay Sprig                                  [Find Anything]
    Show Me    [Camera] [Capture Card] [Game] [Screen] [Window] [Phone]    Co-Stream Bloom…
    Decorate   [Text] [Picture] [Video] [Web Page] [Chat] [Color]
    Plugins  (the plugin sprigs)  Get More     Use Again  (leaves and sprigs)  Same Leaf, Shared
    Camera: Your Webcam or Any Camera Plugged In · Opens Its Settings Next          Cancel  [Add Camera]

A tile is a kind (it goes in the way + Add's New… does: the leaf, then its picker). A chip goes in at once: a plugin's
sprig or another sprig nested here, or a leaf from another bloom shared (the same leaf, nothing new running). The sheet
only says what to do; MainWindow does it once the sheet has closed. Plugins stay sprigs (user 2026-12-06): Get More is
the Plugin Sprig list from + beside Sprigs."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QSizePolicy,
    QWidget,
)

from sprigcast.app import a11y
from sprigcast.app import icons, theme
from sprigcast.app.card import (BAR_BUTTON, FIELD_STYLE, PRIMARY_PILL, CardDialog, flat_bar_row, flat_section, keep_on_screen,
                                screen_room)
from sprigcast.app.segmented import Segmented
from sprigcast.app.menu_look import line_icon
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Kind:
    key: str  # + Add's kind (main_window.BLANK_KINDS)
    name: str  # the tile's name
    small: str  # what it is, on the line beside Cancel
    label: str  # the new leaf's name: (Petal row 38) the tile's own word where the old name differed
    icon: str  # the Leaves list's chip for it
    picks: bool = True  # opens its settings (picker) next


SHOW_ME = (
    Kind("camera:camera", "Camera", "Your webcam or any camera plugged in", "Camera", "camera"),
    Kind("camera:card", "Capture Card", "A console or second PC through a capture card", "Capture Card", "capture_card"),
    Kind("game_capture", "Game", "The game in front, with its own sound", "Game", "game_capture"),
    Kind("display_capture", "Screen", "A whole screen", "Display Capture", "display_capture"),
    Kind("window_capture", "Window", "One app's window", "Window Capture", "window_capture"),
    Kind("browser:phone", "Phone", "Your phone's camera or screen", "Phone Camera", "phone"),
)
DECORATE = (
    Kind("text", "Text", "Words on screen: titles, names, notes", "Text", "text"),
    Kind("image", "Picture", "A logo, a frame or any picture", "Picture", "image"),
    Kind("media:video", "Video", "A video file, with its own sound", "Video", "media"),
    Kind("browser", "Web Page", "Alerts, widgets and overlays", "Web Pages", "browser"),
    Kind("chat", "Chat", "Your Twitch, YouTube and Kick chat", "Chat", "chat", picks=False),
    Kind("color", "Color", "A solid color or a gradient", "Color", "color"),
)
# Phone's three ways in (all three were + Add entries): its camera, its screen over Wi-Fi, its screen over USB
PHONES = (("browser:phone", "Camera", "Phone Camera"), ("browser:phone_screen", "Screen Over Wi-Fi", "Phone Screen (Wi-Fi)"),
          ("android_screen", "Screen Over USB", "Phone Screen (USB)"))


@dataclass(frozen=True)
class Chip:
    """Something that goes in at once: what it is ("sprig" nests a sprig, "leaf" shares a leaf) and its id."""
    what: str
    id: str
    name: str
    icon: str  # a kind for the Leaves list chip, or "sprig"


@dataclass
class Picked:
    """What the sheet was left with: a kind to add (key, the leaf's name), or a chip, or Get More / Co-Stream."""
    kind: Kind | None = None
    phone: str = ""
    chip: Chip | None = None
    then: str = ""  # "plugins" (Get More) or "co_stream"


def _kind_pixmap(kind: str, size: int):
    from PySide6.QtGui import QPixmap

    from sprigcast.app.build_stage import paint_kind_icon

    from sprigcast.app.build_stage import kind_tile
    from sprigcast.app.menu_look import line_icon

    pix = QPixmap(size * 2, size * 2)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    tile = kind_tile(kind)
    if tile is not None and tile[0] is not None:  # (user 12-26) the picker's kinds as plain line icons
        inner = round(size * 0.72)
        line_icon(tile[0], inner).paint(p, (size - inner) // 2, (size - inner) // 2, inner, inner)
    else:
        paint_kind_icon(p, QRectF(0, 0, size, size), kind)
    p.end()
    return pix


class LeafTile(QAbstractButton):
    """A kind: its Leaves list chip over its name, ringed when picked. Too narrow for the name (a small screen), the
    chip alone, with the name as its tooltip."""

    TALL = 96
    MARK = 40

    def __init__(self, kind: Kind):
        super().__init__()
        self.kind = kind
        self.setText(tt(kind.name))
        self.setAccessibleName(self.text())
        self.setAccessibleDescription(tr(kind.small))
        self.setCheckable(True)  # one pick across both cards: the sheet's tile_group (auto-exclusive only spans
        # one parent, so a Camera picked in Capture stayed picked beside Text in Decorate, Lichen 0.7-3)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.TALL)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(self.MARK + 28)
        self._mark = None  # drawn once, at the first paint

    def _font(self):
        font = self.font()
        font.setPixelSize(15)
        font.setWeight(font.Weight.ExtraBold)
        return font

    def tight(self) -> bool:
        return self.width() < QFontMetrics(self._font()).horizontalAdvance(self.text()) + 24

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(QFontMetrics(self._font()).horizontalAdvance(self.text()) + 40, self.TALL)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.setToolTip(self.text() if self.tight() else "")

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.setChecked(True)
        self.clicked.emit()
        top = self.window()
        if hasattr(top, "add_picked"):
            top.add_picked()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        picked, on = self.isChecked(), self.isEnabled()
        edge = theme.TEXT_BRIGHT if picked else theme.ACCENT if self.hasFocus() else theme.CARD_EDGE
        p.setOpacity(1.0 if on else 0.4)  # (Find Anything) one that doesn't match stays put, faded
        p.setBrush(QColor(theme.RAISED_HOVER if self.underMouse() and not picked and on else theme.RAISED))
        p.setPen(QPen(QColor(edge), 2 if picked else 1))
        p.drawRoundedRect(self.rect().toRectF().adjusted(1.5, 1.5, -1.5, -1.5), 14, 14)
        if self._mark is None:
            self._mark = _kind_pixmap(self.kind.icon, self.MARK)
        tight = self.tight()
        top = (self.height() - self.MARK) // 2 if tight else 16
        p.drawPixmap((self.width() - self.MARK) // 2, top, self._mark)
        if not tight:
            p.setFont(self._font())
            p.setPen(QColor(theme.TEXT_BRIGHT))
            p.drawText(QRectF(6, top + self.MARK + 6, self.width() - 12, 24), Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


# (0.8 flat, Petal 413) a chip is a thin-edged pill on the pane, not a raised button: the same in Dark and Light
CHIP_STYLE = (f"QPushButton {{ background: transparent; color: {theme.TEXT_BRIGHT}; border: 1px solid {theme.EDGE_STRONG};"
              " border-radius: 17px; padding: 0px 14px 0px 8px; font-size: 14px; font-weight: 800; min-height: 32px;"
              f" max-height: 32px; }} QPushButton:hover {{ background: {theme.RAISED}; border-color: {theme.ACCENT}; }}"
              f"QPushButton:focus {{ border-color: {theme.ACCENT}; }}")


def chip_button(chip: Chip) -> QPushButton:
    """A chip: its icon and name, a thin-edged pill."""
    button = QPushButton(chip.name.replace("&", "&&"))
    button.setIcon(line_icon("sprig", 16) if chip.icon == "sprig" else QIcon(_kind_pixmap(chip.icon, 22)))  # (user 12-26)
    button.setIconSize(QSize(22, 22))
    button.setStyleSheet(CHIP_STYLE)
    button.setFixedHeight(34)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setToolTip(tr("Shares {name}: the same sprig, change one and both change", name=chip.name)
                      if chip.what == "leaf" else tr("Puts the sprig {name} in here", name=chip.name))
    return button


class ChipLine(QWidget):
    """One line of chips: as many as fit, and "+N More" listing the rest (so Plugins and Use Again stay level, with no
    empty patch under the shorter one and nothing scrolling on a short screen)."""

    def __init__(self, chips: list[Chip], none: str, take: Callable[[Chip], None],
                 manage: Callable[[Chip, str], object] | None = None,
                 pick: Callable[[Chip, QPushButton], None] | None = None):
        super().__init__()
        self.manage = manage  # right-click Rename / Delete (Not in a Bloom): manage(chip, "rename" | "delete")
        self.setObjectName("leafChips")
        self.setStyleSheet("#leafChips { background: transparent; }")
        self.setFixedHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.take = take
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.buttons: list[tuple[QPushButton, Chip]] = []
        for chip in chips:
            button = chip_button(chip)
            if manage is not None and pick is not None:
                # (Dew G22: a near miss put the wrong one in at once) a sprig in no bloom is picked first, ringed, and
                # Add (or Enter) puts it in
                button.setCheckable(True)
                button.clicked.connect(lambda _=False, b=button: pick(self._chip_of(b), b))
            else:
                button.clicked.connect(lambda _=False, b=button: take(self._chip_of(b)))
            if manage is not None:  # (Petal) a bin on the chip; Rename on right-click
                button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                button.customContextMenuRequested.connect(lambda _pos, b=button: self._chip_menu(b))
                button.setStyleSheet(CHIP_STYLE.replace("padding: 0px 14px 0px 8px", "padding: 0px 34px 0px 8px")
                                     + f"QPushButton:checked {{ border: 2px solid {theme.TEXT_BRIGHT};"
                                       f" background: {theme.RAISED}; }}")
                inside = QHBoxLayout(button)
                inside.setContentsMargins(0, 0, 8, 0)
                inside.addStretch(1)
                bin_ = QToolButton(button)
                bin_.setObjectName("chipBin")
                bin_.setIcon(icons.icon("trash", theme.BAD, 15))
                bin_.setIconSize(QSize(15, 15))
                bin_.setFixedSize(22, 22)
                bin_.setCursor(Qt.CursorShape.PointingHandCursor)
                bin_.setToolTip(tr("Delete {name}", name=chip.name))
                bin_.setStyleSheet(f"#chipBin {{ background: transparent; border: none; border-radius: 11px; padding: 0px;"
                                   f" min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }}"
                                   f"#chipBin:hover {{ background: {theme.RAISED}; }}")
                bin_.clicked.connect(lambda _=False, b=button: self._delete_chip(b))
                inside.addWidget(bin_)
            row.addWidget(button)
            self.buttons.append((button, chip))
        self.more = QPushButton()
        self.more.setStyleSheet(CHIP_STYLE.replace("padding: 0px 14px 0px 8px", "padding: 0px 14px"))
        self.more.setFixedHeight(34)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setAutoDefault(False)
        self.more.clicked.connect(self._more_menu)
        row.addWidget(self.more)
        self._none = none
        self.none = QLabel(tt(none))
        self.none.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 14px; background: transparent;")
        row.addWidget(self.none)
        row.addStretch(1)
        self.matching = [c for _b, c in self.buttons]
        self.rest: list[Chip] = []
        self._fit()

    def _chip_of(self, button: QPushButton) -> Chip:
        return next(c for b, c in self.buttons if b is button)

    def _chip_menu(self, button: QPushButton) -> None:
        """Right-click on a chip: Rename or Delete it (a sprig in no bloom can only be found here and by search)."""
        from dataclasses import replace

        from sprigcast.app.menu_look import V1Menu

        chip = self._chip_of(button)
        menu = V1Menu("", self)
        rename = menu.addAction(icons.icon("pencil", theme.TEXT, 16), tt("Rename"))
        delete = menu.addAction(icons.icon("trash", theme.BAD, 16), tt("Delete"))
        picked = menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()
        if picked is rename:
            name = self.manage(chip, "rename")
            if isinstance(name, str) and name:
                new = replace(chip, name=name)
                self.buttons = [(b, new if b is button else c) for b, c in self.buttons]
                self.matching = [new if c is chip else c for c in self.matching]
                button.setText(name.replace("&", "&&"))
                self._fit()
        elif picked is delete:
            self._delete_chip(button)

    def _delete_chip(self, button: QPushButton) -> None:
        chip = self._chip_of(button)
        if not self.manage(chip, "delete"):
            return
        self.buttons = [(b, c) for b, c in self.buttons if b is not button]
        self.matching = [c for c in self.matching if c is not chip]
        button.hide()
        button.deleteLater()
        self._fit()

    def show_only(self, chips: list[Chip]) -> None:
        self.matching = chips
        self._fit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        room = self.width()
        wanted = {id(c) for c in self.matching}
        mine = [(b, c) for b, c in self.buttons if id(c) in wanted]
        self.more.setText(tt("+{n} More", n=99))
        reserve = self.more.sizeHint().width() + 8
        used, shown, self.rest = 0, set(), []
        for index, (button, chip) in enumerate(mine):
            need = button.sizeHint().width() + (8 if used else 0)
            last = index == len(mine) - 1
            if not self.rest and used + need <= room - (0 if last else reserve):
                used += need
                shown.add(id(chip))
            else:
                self.rest.append(chip)
        for button, chip in self.buttons:
            button.setVisible(id(chip) in shown)
        self.more.setText(tt("+{n} More", n=len(self.rest)))
        self.more.setVisible(bool(self.rest))
        self.none.setText(tt(self._none) if not self.buttons else tt("Nothing Here Matches"))
        self.none.setVisible(not mine)

    def _more_menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        for chip in self.rest:
            icon = line_icon("sprig", 18) if chip.icon == "sprig" else QIcon(_kind_pixmap(chip.icon, 24))
            menu.addAction(icon, chip.name.replace("&", "&&")).triggered.connect(lambda _=False, c=chip: self.take(c))
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))
        menu.deleteLater()


class AddLeafSheet(CardDialog):
    WIDE = 1100

    def __init__(self, window, sprig_name: str, *, plugins: list[Chip], again: list[Chip],
                 shown: Callable[[str], bool] = lambda key: True, loose: list[Chip] | None = None,
                 manage: Callable[[Chip, str], object] | None = None, had_plugins: bool = False):
        """had_plugins: the garden has plugin sprigs, so none to offer means they are all here (or in no bloom)."""
        room = screen_room(window)
        super().__init__("Add a Sprig", window,  # (user 12-27: no "leaf" on screen, Root's Option A)
                         width=min(self.WIDE, room.width() - 24 if room is not None else self.WIDE))
        self.picked = Picked()
        self.tiles: dict[str, LeafTile] = {}
        self.tile_group = QButtonGroup(self)
        self.tile_group.setExclusive(True)
        self.chips: list[tuple[QPushButton, Chip]] = []
        self.lines: list[ChipLine] = []  # Plugins' and Use Again's chips

        # (0.8 flat, Petal addleaf) the head bar: tile, title, "To …" and Find Anything; flat sections; the foot bar
        self.flat_shell(("sprig", "orange"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        top = self._head.layout()
        top.setStretchFactor(self.heading, 0)
        top.setContentsMargins(24, 12, 20, 12)
        self.to = QLabel(tt("To {name}", name=sprig_name) if sprig_name else "")
        self.to.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 15px; background: transparent;")
        top.addWidget(self.to)
        top.addStretch(1)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tt("Find Anything"))
        self.find.setClearButtonEnabled(True)
        # (Petal 2026-12-23) the magnifier on the left, like the app's other search boxes
        self.find.addAction(icons.icon("search", theme.LABEL, 16), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.find)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.find.setStyleSheet(FIELD_STYLE)
        self.find.setFixedHeight(38)
        self.find.setMinimumWidth(180)
        self.find.setMaximumWidth(340)
        self.find.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.find.textChanged.connect(self._filter)
        self.find.returnPressed.connect(self.add_picked)
        top.addWidget(self.find, 1)

        co = QPushButton(tt("Co-Stream Bloom…"))
        co.setStyleSheet(theme.button_style(14, "0px 14px") + BAR_BUTTON)
        co.setFixedHeight(28)
        co.setIcon(line_icon("people", 16))  # (user 12-26) a plain line icon, as the chips
        co.setToolTip(tr("One bloom with both screens on top and both cameras below"))
        co.setAutoDefault(False)
        co.setCursor(Qt.CursorShape.PointingHandCursor)
        co.clicked.connect(lambda: self._leave("co_stream"))
        show_me = self._tile_card("Show Me", [k for k in SHOW_ME if shown(k.key)], co)
        self.body.addWidget(show_me)
        self.body.addWidget(self._tile_card("Decorate", [k for k in DECORATE if shown(k.key)]))

        lower = self.lower = QHBoxLayout()
        lower.setSpacing(0)
        more = QPushButton(tt("Get More"))
        more.setStyleSheet(PRIMARY_PILL + BAR_BUTTON + theme.SAVE_COLORS)  # (Petal) Get More green, the pop-ups' green
        more.setIcon(icons.icon("plus", theme.ACCENT_TEXT, 16))  # (the same + as before, in the green's dark ink)
        more.setFixedHeight(28)
        more.setToolTip(tr("Every plugin: one picked gets a sprig of its own in Plugins"))
        more.setAutoDefault(False)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(lambda: self._leave("plugins"))
        more.setMinimumWidth(more.sizeHint().width())  # never cut ("Get Mor") when Plugins has no chips
        self.more = more
        # each its share of the width by how much it holds, so neither wraps to a second line while the other has room
        plug_card = self._chip_card("Plugins", "", plugins, "No Others to Add" if had_plugins else "No Plugin Sprigs Yet", more)
        # (Petal) never narrower than its title and Get More (Spanish and French are longer): the bar row rides on
        # the card, so its layout doesn't hold the card open by itself
        title = max((label.fontMetrics().horizontalAdvance(label.text()) for label in plug_card.findChildren(QLabel)
                     if label.text() == tt("Plugins")), default=80)
        plug_card.setMinimumWidth(20 + title + 24 + more.minimumWidth() + 20)
        lower.addWidget(plug_card, 2 + min(len(plugins), 4))
        right = self._chip_card("Use Again", "Same Sprig, Shared", again, "Nothing to Use Again Yet")
        right.setStyleSheet(f"#flatSection {{ background: transparent; border: none; border-left: 1px solid {theme.PANE_LINE}; }}")
        lower.addWidget(right, 2 + min(len(again), 8))
        self.body.addLayout(lower)
        # (Petal, user 12-27) sprigs in no bloom live here now that the All Sprigs list is gone: put one back in,
        # or right-click it to rename or delete it. Search in the left column finds them too.
        if loose is not None:
            self.body.addWidget(self._chip_card("Not in a Bloom", "", loose,
                                                "Every Sprig Is in a Bloom", manage=manage))

        self.add = self.add_buttons("Add")
        self.add.clicked.disconnect()
        self.add.clicked.connect(self.add_picked)
        from sprigcast.app.live_stage import Elided

        self.sum = Elided()  # ends in "…" with the whole line as its tooltip when Phone's picks take the room
        self.sum.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 13px; background: transparent;")
        stretch = self.button_row.itemAt(0)  # (add_buttons' own: the line takes that room instead)
        if stretch is not None and stretch.spacerItem() is not None:
            self.button_row.removeItem(stretch)
        self.button_row.insertWidget(0, self.sum, 1)
        # (Petal 2026-12-23) Phone's three ways in, a row under the tiles while Phone is picked: the line by the buttons
        # keeps its whole hint
        self.phone_row = QWidget()
        self.phone_row.setObjectName("phoneSends")
        self.phone_row.setStyleSheet("#phoneSends { background: transparent; }")
        sends = QHBoxLayout(self.phone_row)
        sends.setContentsMargins(0, 2, 0, 0)
        sends.setSpacing(12)
        words = QLabel(tt("Phone Sends"))
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        sends.addWidget(words)
        self.phone = Segmented([(key, name) for key, name, _label in PHONES], PHONES[0][0])
        self.phone.picked.connect(lambda _v: self._say())
        sends.addWidget(self.phone)
        sends.addStretch(1)
        self.phone_row.hide()
        show_me.box.addWidget(self.phone_row)
        # (Dew, build 18, G3) nothing picked at first: Camera came picked, so Enter added one and opened a camera
        self._say()

    # Parts

    def _tile_card(self, title: str, kinds: list[Kind], extra: QWidget | None = None):
        card, col = flat_section(title, spacing=10, margins=(20, 12, 20, 12))  # (Petal 413) the bar words' edges
        card.box = col  # (Phone Sends goes under the tiles, inside the margins)
        if extra is not None:
            head = flat_bar_row(card)
            head.addStretch(1)
            head.addWidget(extra)
        row = QHBoxLayout()
        row.setSpacing(10)
        for kind in kinds:
            tile = self.tiles[kind.key] = LeafTile(kind)
            self.tile_group.addButton(tile)
            tile.clicked.connect(self._say)
            row.addWidget(tile, 1)
        for _ in range(6 - len(kinds)):  # a kind this computer can't add leaves its spot, so both rows line up
            row.addStretch(1)
        col.addLayout(row)
        return card

    def _chip_card(self, title: str, small: str, chips: list[Chip], none: str, extra: QWidget | None = None,
                   manage: Callable[[Chip, str], object] | None = None):
        card, col = flat_section(title, spacing=10, margins=(20, 10, 20, 10))
        head = flat_bar_row(card)
        if small:
            note = QLabel(tt(small))
            note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
            head.addWidget(note)
        head.addStretch(1)
        if extra is not None:
            head.addWidget(extra)
        line = ChipLine(chips, none, self._take, manage, self._pick_chip if manage is not None else None)
        self.lines.append(line)
        self.chips.extend((button, chip) for button, chip in line.buttons)
        col.addWidget(line)
        return card

    # Picking

    def current(self) -> LeafTile | None:
        return next((t for t in self.tiles.values() if t.isChecked() and t.isEnabled()), None)

    _chip_picked: Chip | None = None

    def _pick_chip(self, chip: Chip, button: QPushButton) -> None:
        """(Dew G22) a sprig in no bloom, picked: ringed, the tiles let go, Add says its name."""
        for other, _c in self.chips:
            if other is not button and other.isCheckable():
                other.setChecked(False)
        if not button.isChecked():  # clicked again: let go
            self._chip_picked = None
            self._say()
            return
        self.tile_group.setExclusive(False)
        for tile in self.tiles.values():
            tile.setChecked(False)
        self.tile_group.setExclusive(True)
        self._chip_picked = chip
        log.info("add a sprig: %s picked from Not in a Bloom; Add puts it in", chip.name)
        self._say()

    def _say(self) -> None:
        tile = self.current()
        if tile is not None and self._chip_picked is not None:  # a tile picked since: the chip lets go
            self._chip_picked = None
            for button, _c in self.chips:
                if button.isCheckable():
                    button.setChecked(False)
        if tile is None and self._chip_picked is not None:
            # (Petal) a long name cut at 22 letters on the button, whole in its tip; the ring and the button say it,
            # so no line beside it
            name = self._chip_picked.name
            self.add.setEnabled(True)
            self.add.setText(f"{tt('Add')} {name if len(name) <= 22 else name[:21].rstrip() + '…'}".replace("&", "&&"))
            self.add.setToolTip(f"{tt('Add')} {name}")
            self.sum.setText("")
            return
        self.add.setToolTip("")
        phone = tile is not None and tile.kind.key == "browser:phone"
        if self.phone_row.isHidden() == phone:
            self.phone_row.setVisible(phone)
            if self.isVisible():  # the sheet grows by the row, its top staying put
                top = self.y()
                self.adjustSize()
                self.move(self.x(), top)
                keep_on_screen(self)
        self.add.setEnabled(tile is not None)
        if tile is None:
            self.add.setText(tt("Add"))
            searching = bool(self.find.text().strip()) if hasattr(self, "find") else False
            self.sum.setText(tr("Nothing here matches.") if searching else tr("Pick what to add."))
            return
        self.add.setText(f"{tt('Add')} {tile.text()}")
        then = tr("Opens its settings next.") if tile.kind.picks else tr("Shows here right away.")
        small = tr(tile.kind.small)
        self.sum.setText(f"{tile.text()}: {small[:1].lower() + small[1:]}. {then}")  # (Petal 408) a hint is sentences

    def _filter(self, text: str) -> None:
        """Find Anything: the kinds that don't match fade where they are; chips that don't match step aside."""
        words = text.strip().lower()

        def hit(*names: str) -> bool:
            return not words or any(words in tr(n).lower() or words in n.lower() for n in names)

        for tile in self.tiles.values():
            tile.setEnabled(hit(tile.kind.name, tile.kind.small, tile.kind.label))
        for line in self.lines:
            line.show_only([c for _b, c in line.buttons if hit(c.name)])
        if self.current() is None and words:  # a search picks its first match; nothing typed picks nothing
            first = next((t for t in self.tiles.values() if t.isEnabled()), None)
            if first is not None:
                first.setChecked(True)
        self._say()

    def add_picked(self) -> None:
        tile = self.current()
        if tile is None and self._chip_picked is not None:
            self._take(self._chip_picked)
            return
        if tile is None:
            shown = [c for line in self.lines for c in line.matching]
            if len(shown) == 1:  # Enter on a search that found one chip only
                self._take(shown[0])
            return
        self.picked = Picked(kind=tile.kind, phone=self.phone.value() if tile.kind.key == "browser:phone" else "")
        self.accept()

    def _take(self, chip: Chip) -> None:
        self.picked = Picked(chip=chip)
        self.accept()

    def _leave(self, then: str) -> None:
        self.picked = Picked(then=then)
        self.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self, lambda: (self.adjustSize(), keep_on_screen(self)))
        self.find.setFocus()


# What's offered ---------------------------------------------------------------------------------------------

def _plugins_folder(collection) -> str | None:
    """The sprig folder plugins' own sprigs are filed in: "Plugins", or (Dew, build 6: a garden's "T Plugins") the one
    whose name ends in Plugins and holds plugin sprigs."""
    folders = collection.part_folders()
    exact = next((f.id for f in folders if f.name.strip().lower() == "plugins"), None)
    return exact or next((f.id for f in folders if f.name.strip().lower().endswith("plugins")), None)


def loose_sprigs(window) -> list[Chip]:
    """Sprigs used in no bloom, for this shape (never the one open). A plugin's too: here it has its bin (Dew, build 11:
    one taken off every bloom could never be deleted)."""
    collection = window.collection
    scene = window._scene()
    if scene is None:
        return []
    out = []
    for part in sorted(collection.parts(), key=lambda p: p.name.lower()):
        if part.id == scene.id or collection.contains(part, scene.id):
            continue
        if not any(s.canvas == scene.canvas for s in collection.shapes(part)):
            continue
        if collection.part_uses(part.id):
            continue
        layout = next((s for s in collection.shapes(part) if s.canvas == scene.canvas), part)
        by_id = {c.id: c for c in collection.sources}
        kinds = [by_id[i.source].kind for i in layout.items if i.source in by_id]
        # (Petal) its own kind's icon, as search shows it; a group keeps the sprig's
        out.append(Chip("sprig", part.id, part.name, kinds[0] if len(kinds) == 1 else "sprig"))
    return out


def offers(window) -> tuple[list[Chip], list[Chip]]:
    """The plugin sprigs and what can be used again here: other sprigs made for this shape, then leaves placed in other
    blooms or sprigs (+ Add's Mirror and its per-kind lists), A to Z. Never the sprig itself, one holding it, or a
    leaf already here."""
    from sprigcast.core.scene import PART_KIND

    collection = window.collection
    scene = window._scene()
    if scene is None:
        return [], []
    plugins_folder = _plugins_folder(collection)
    by_id = {c.id: c for c in collection.sources}
    here_parts = set()
    for item in scene.items:
        owner = collection.part_of(by_id[item.source]) if item.source in by_id else None
        if owner is not None:
            here_parts.add(owner.id)
    plugins, sprigs = [], []
    for part in sorted(collection.parts(), key=lambda p: p.name.lower()):
        if part.id == scene.id or part.id in here_parts or collection.contains(part, scene.id):
            continue
        if not any(s.canvas == scene.canvas for s in collection.shapes(part)):
            continue  # (user 2026-11-20) only the sprigs made for the shape you're editing
        if plugins_folder is not None and part.folder == plugins_folder:
            kinds = [by_id[i.source].kind for i in part.items if i.source in by_id]
            plugins.append(Chip("sprig", part.id, part.name, kinds[0] if kinds else "sprig"))
        else:
            sprigs.append(Chip("sprig", part.id, part.name, "sprig"))
    here = {i.source for i in scene.items}
    placed = {i.source for s in collection.scenes for i in s.items}
    in_plugins = {i.source for p in collection.parts() if plugins_folder is not None and p.folder == plugins_folder
                  for i in p.items}  # a plugin's leaves come with its sprig (user 2026-12-06: plugins are sprigs)
    leaves = [c for c in collection.sources if c.id in placed and c.id not in here and c.id not in in_plugins
              and c.kind != PART_KIND
              and c.kind not in window.AUDIO_KINDS and window._shows_on_canvas(c)]
    shared = [Chip("leaf", c.id, c.name, c.kind) for c in sorted(leaves, key=lambda c: c.name.lower())]
    return plugins, sprigs + shared


def ask(window) -> Picked | None:
    """The sheet over the main window; what was picked, or None for Cancel."""
    from sprigcast.app.main_window import kind_here
    from sprigcast.app.modal import modal

    scene = window._scene()
    plugins, again = offers(window)
    loose = loose_sprigs(window)
    gone = {c.id for c in loose}
    again = [c for c in again if c.id not in gone]  # (each sprig in one place on the sheet)
    plugins = [c for c in plugins if c.id not in gone]
    folder = _plugins_folder(window.collection)
    had = folder is not None and any(p.folder == folder for p in window.collection.parts())
    manage = getattr(window, "_manage_loose_sprig", None)
    sheet = AddLeafSheet(window, scene.name if scene is not None else "", plugins=plugins, again=again,
                         had_plugins=had, shown=kind_here, loose=loose, manage=lambda c, what: manage(c.id, what, sheet) if manage else None)
    if not modal(sheet):
        return None
    return sheet.picked


def label_of(picked: Picked) -> tuple[str, str]:
    """(+ Add's kind, the new leaf's name) for a picked kind."""
    if picked.kind is None:
        return "", ""
    if picked.kind.key == "browser:phone":
        key, _name, label = next((p for p in PHONES if p[0] == picked.phone), PHONES[0])
        return key, label
    return picked.kind.key, picked.kind.label
