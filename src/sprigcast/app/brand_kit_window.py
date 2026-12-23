"""Tools › Brand Kit (0.7, user OK 2026-12-22 via Petal, petal/pc-07 README §2 and bk-*.png): My Brand, Seeds and
Lights in one window with a rail, like Settings and Sound.

- My Brand: the brand's name and Pick Colors From My Logo, its colours as chips (a swatch, its code and its name)
  with "+ Add a Color" for the next free one, Fonts and Pictures side by side, and a big Preview with how many
  cards use the kit. It saves itself when the window closes (no Save), and every card using it follows.
- Seeds: the Seeds window's list, the picked Seed's settings and Lately (what they did), side by side.
- Lights: the Lights window's lights and Add Lights on the left, When and Viewers on the right.

The pages are the old pop-ups' own parts, lent to the window (card_style.BrandKitCard, seeds_window.SeedsWindow,
lights_window.LightsWindow), so everything they did still works the same. Only the page that opens is made."""

from __future__ import annotations

import logging
import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.rail_window import RULE, RailWindow
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

COLUMNS = 2  # colour chips across: room for each one's code and name
SIDE_BY_SIDE = 1200  # Lights: its two columns only on a window this wide


def brand_users(collection, kit: dict) -> int:
    """How many leaves' Style uses the kit: a brand-… name or one of its colours' names."""
    from sprigcast.core import style

    names = {n.lower() for n in (kit.get("colors") or {})}
    word = re.compile(r"[a-z0-9-]+")
    count = 0
    for source in getattr(collection, "sources", None) or []:
        settings = getattr(source, "settings", None) or {}
        for key, value in settings.items():
            if not style.is_style_key(key) or not isinstance(value, str):
                continue
            found = set(word.findall(value.lower()))
            if any(w.startswith("brand-") for w in found) or found & names:
                count += 1
                break
    return count


def _card(title: str) -> tuple[QGroupBox, QVBoxLayout]:
    card = QGroupBox(tt(title) if title else "")
    box = QVBoxLayout(card)
    box.setSpacing(12)
    return card, box


def _lent(frame: QWidget) -> QWidget:
    """A pop-up's card on a page: shown, with the page's own width."""
    frame.setParent(None)
    frame.show()
    return frame


class BrandKitWindow(RailWindow):
    TITLE = "Brand Kit"
    ICON = "palette"
    PAGES = (("brand", "My Brand", "palette"), RULE, ("seeds", "Seeds", "leaf"), ("lights", "Lights", "bulb"))
    SIZE = (1240, 800)

    def __init__(self, window, page: str = "", parent: QWidget | None = None):
        self.window_ = window
        self._kit_card = None
        self._seeds = None
        self._lights = None
        super().__init__(page, parent or window)
        self.share_button = QPushButton(tt("Share") + "  ▾")
        self.share_button.setObjectName("shareKit")
        self.share_button.setStyleSheet(theme.REMOVE_PILL + theme.APPLY_COLORS + self._sw.FOOT_STYLE)
        self.share_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.share_button.setAutoDefault(False)
        self.share_button.setToolTip(tr("Share your brand kit as a file, or load one"))
        self.share_button.clicked.connect(self._share_menu)
        self.share_button.hide()
        self.foot.insertWidget(0, self.share_button)

    def page_shown(self, key: str) -> None:
        self.share_button.setVisible(key == "brand")
        if self._lights is not None:
            if key == "lights":
                from sprigcast import key_lights

                key_lights.read_all()
                self._lights.look_timer.start()
            else:
                self._lights.look_timer.stop()

    # My Brand -------------------------------------------------------------------------------------------------

    def page_brand(self) -> QWidget:
        from sprigcast.app.card_style import BrandKitCard
        from sprigcast.app.settings_window import _page, _scrolled

        kit = self._kit_card = BrandKitCard(self)
        kit.hide()
        kit._timer.timeout.connect(self._show_users)

        top, box = _card("Your Brand")
        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(kit.name, 1)
        kit.from_logo.setStyleSheet(theme.button_style(15, "6px 14px") + "QPushButton { font-weight: 800; }"
                                    + theme.TEST_COLORS)
        line.addWidget(kit.from_logo)
        box.addLayout(line)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self._chips: list[QFrame] = []
        for i, (name, code) in enumerate(kit.colour_rows):
            chip = QFrame()
            chip.setObjectName("colourChip")
            chip.setStyleSheet(f"#colourChip {{ background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE};"
                               " border-radius: 14px; }")
            row = QHBoxLayout(chip)
            row.setContentsMargins(10, 6, 10, 6)
            row.setSpacing(10)
            pill = code.parentWidget()  # its swatch (click to pick) beside the name, the code under the name
            swatch = pill.layout().itemAt(0).widget()
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(swatch)
            words = QVBoxLayout()
            words.setSpacing(0)
            name.setFixedHeight(24)
            name.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {theme.TEXT_BRIGHT};"
                               " font-weight: 800; padding: 0; }")
            code.setFixedHeight(20)
            self._short_code(code)
            code.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {theme.MUTED};"
                               " font-weight: 600; padding: 0; }")
            words.addWidget(name)
            words.addWidget(code)
            row.addLayout(words, 1)
            pill.hide()
            grid.addWidget(chip, i // COLUMNS, i % COLUMNS)
            self._chips.append(chip)
            code.textChanged.connect(lambda _t: self._show_chips())
        self.add_colour = QPushButton("+  " + tt("Add a color"))
        self.add_colour.setObjectName("addColour")
        self.add_colour.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_colour.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {theme.LABEL}; border: 1px dashed {theme.SECTION_EDGE};"
            " border-radius: 14px; padding: 10px; font-weight: 700; }"
            f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; border-color: {theme.ACCENT}; }}")
        self.add_colour.clicked.connect(self._add_colour)
        self._colour_grid = grid
        for column in range(COLUMNS):
            grid.setColumnStretch(column, 1)
        box.addLayout(grid)
        box.addWidget(kit.note)

        fonts, fbox = _card("Fonts")
        for key, words in (("title_font", "Title"), ("body_font", "Body")):
            pick, chip = kit.fonts[key]
            row = QHBoxLayout()
            row.setSpacing(10)
            label = QLabel(tt(words))
            label.setObjectName("fieldLabel")
            label.setFixedWidth(70)
            row.addWidget(label)
            row.addWidget(pick, 1)
            row.addWidget(chip, 1)
            chip.add.setStyleSheet(theme.button_style(15, "6px 14px") + "QPushButton { font-weight: 800; }"
                                   + theme.SAVE_COLORS)  # (Petal) adding a file is an Add job: green
            self._font_follows(pick, chip, row)
            fbox.addLayout(row)
        pictures, pbox = _card("Pictures")
        for key, words in (("logo", "Logo"), ("frame", "Frame"), ("background", "Backdrop")):
            row = QHBoxLayout()
            row.setSpacing(10)
            label = QLabel(tt(words))
            label.setObjectName("fieldLabel")
            label.setFixedWidth(80)
            row.addWidget(label)
            chip = kit.pictures[key]
            keep = chip.clear.sizePolicy()
            keep.setRetainSizeWhenHidden(True)  # (Petal) every Choose lines up, with or without its ×
            chip.clear.setSizePolicy(keep)
            row.addWidget(chip, 1)
            pbox.addLayout(row)

        preview, vbox = _card("Preview")
        kit.preview.setMinimumHeight(200)
        vbox.addWidget(kit.preview, 1)
        self.users = QLabel()
        self.users.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.users.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        vbox.addWidget(self.users)

        left = QVBoxLayout()
        left.setSpacing(16)
        left.addWidget(top)
        left.addWidget(fonts)
        left.addWidget(pictures)
        left.addStretch(1)
        right = QVBoxLayout()
        right.addWidget(preview)
        right.addStretch(1)
        page = QWidget()
        columns = QHBoxLayout(page)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(16)
        columns.addLayout(left, 3)
        columns.addLayout(right, 2)
        self._show_chips()
        self._show_users()
        return _scrolled(_page(page, stretch=False))

    @staticmethod
    def _font_follows(pick, chip, row) -> None:
        """A font is a name (its box) or a file (its chip): only the one in use shows, so neither is squeezed."""
        set_path = chip.set_path

        def follow(path: str, picked_now: bool = False) -> None:
            set_path(path, picked_now)
            has = bool(chip.path)
            chip.name.setVisible(has)
            chip.clear.setVisible(has)
            chip.add.setText(tt("Change") if has else tt("Add Font File"))
            pick.setVisible(not has)
            row.setStretchFactor(chip, 1 if has else 0)  # no file: the button hugs its words

        chip.set_path = follow
        follow(chip.path)

    @staticmethod
    def _short_code(code) -> None:
        """(Petal) #2F6B4F, not #2f6b4fff: the see-through digits only when it is see-through."""

        def short(text: str) -> None:
            t = text.strip()
            if len(t) == 9 and t.startswith("#") and t[7:].lower() == "ff":
                code.setText(t[:7].upper())
            elif len(t) == 7 and t.startswith("#") and t != t.upper():
                code.setText(t.upper())

        code.textChanged.connect(short)
        short(code.text())

    def _show_chips(self) -> None:
        """Every colour with a code; the first free one waits behind "+ Add a Color" (none when all 6 are used)."""
        kit = self._kit_card
        grid = self._colour_grid
        free = None
        shown = 0
        for i, ((_name, code), chip) in enumerate(zip(kit.colour_rows, self._chips, strict=True)):
            used = bool(code.text().strip()) or chip.property("adding")
            chip.setVisible(bool(used))
            if used:
                grid.addWidget(chip, shown // COLUMNS, shown % COLUMNS)
                shown += 1
            elif free is None:
                free = i
        self.add_colour.setVisible(free is not None)
        if free is not None:
            grid.addWidget(self.add_colour, shown // COLUMNS, shown % COLUMNS)

    def _add_colour(self) -> None:
        from sprigcast.app.color_picker import hex_of, pick_color

        kit = self._kit_card
        for (_name, code), chip in zip(kit.colour_rows, self._chips, strict=True):
            if not code.text().strip():
                chosen = pick_color("#ffffff", self, tr("Color"))
                if chosen.isValid():
                    code.setText(hex_of(chosen))
                return

    def _show_users(self) -> None:
        if self._kit_card is None:
            return
        n = brand_users(getattr(self.window_, "collection", None), self._kit_card.kit())
        self.users.setText(tt("Used by no cards yet") if n == 0 else
                           tt("Used by 1 card · changes it") if n == 1 else
                           tt("Used by {n} cards · changes them all", n=n))

    def _share_menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        kit = self._kit_card
        menu = V1Menu("", self.share_button)
        theme.rounded_menus(menu)
        menu.addAction(tt("Share Brand Kit…")).triggered.connect(kit.share)
        menu.addAction(tt("Load Brand Kit…")).triggered.connect(self._load)
        menu.popup(self.share_button.mapToGlobal(self.share_button.rect().bottomLeft()))
        self._open_menu = menu

    def _load(self) -> None:
        self._kit_card.load()
        if self._kit_card.note.text() == tr("Loaded. Save to use it."):
            self._kit_card._say(tr("Loaded. It's used once you close Brand Kit."))
        self._show_chips()

    # Seeds ----------------------------------------------------------------------------------------------------

    def page_seeds(self) -> QWidget:
        from sprigcast.app.settings_window import _page, _scrolled

        host = getattr(self.window_, "seeds", None)
        if host is None:
            card, box = _card("Seeds")
            note = QLabel(tr("Seeds are off in safe mode."))
            note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
            box.addWidget(note)
            return _scrolled(_page(card))
        from sprigcast.app.seeds_window import SeedsWindow

        seeds = self._seeds = SeedsWindow(host, getattr(self.window_, "collection", None), self)
        seeds.hide()
        mine = seeds.list_box.parentWidget()
        while mine is not None and not isinstance(mine, QFrame):
            mine = mine.parentWidget()
        seeds.notes_card.findChild(QLabel)  # (made: Lately is its title on this page)
        for label in seeds.notes_card.findChildren(QLabel):
            if label.text() == tr("Notes"):
                label.setText(tt("Lately"))
        left = QVBoxLayout()
        left.addWidget(_lent(mine))
        left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(16)
        right.addWidget(_lent(seeds.fields_card))
        right.addWidget(_lent(seeds.notes_card))
        right.addStretch(1)
        seeds._show_notes()  # (after lending, which shows each card) hidden again when there's nothing in it
        seeds._fields_for = ()
        seeds._fill_fields()
        page = QWidget()
        columns = QHBoxLayout(page)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(16)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)  # half: a seed's Message box shows its words whole
        return _scrolled(_page(page, stretch=False))

    # Lights ---------------------------------------------------------------------------------------------------

    def page_lights(self) -> QWidget:
        from sprigcast.app.lights_window import LightsWindow
        from sprigcast.app.settings_window import _page, _scrolled

        lights = self._lights = LightsWindow(self)
        lights.hide()
        lights.tabs.hide()

        def every_card(_page: str = "") -> None:
            from sprigcast import key_lights

            on = key_lights.has_lights()
            lights.tabs.hide()
            for frame in (lights.lights_frame, lights.rules_frame, lights.viewers_frame):
                frame.setVisible(on)
            lights.add_frame.show()
            lights.page = "lights"

        lights.show_page = every_card
        lights._fit_width = lambda: None
        # (no clipping) Your Lights and Add Lights beside When on a wide window, one above the other on a narrow
        # one; Viewers, the widest, under them across the page
        left = QVBoxLayout()
        left.setSpacing(16)
        left.addWidget(_lent(lights.lights_frame))
        left.addWidget(_lent(lights.add_frame))
        left.addStretch(1)
        right = QVBoxLayout()
        right.addWidget(_lent(lights.rules_frame))
        right.addStretch(1)
        page = QWidget()
        rows = QVBoxLayout(page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(16)
        columns = self._light_columns = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        columns.setSpacing(16)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self._light_sides = (left, right)
        rows.addLayout(columns)
        rows.addWidget(_lent(lights.viewers_frame))
        every_card()  # after lending (lending shows a card): no lights = only Add Lights
        QTimer.singleShot(0, self, lambda: self.page_shown(self.current_page()))
        scroll = self._light_scroll = _scrolled(_page(page, stretch=False))
        QTimer.singleShot(0, self, self._fit_lights)
        return scroll

    def _fit_lights(self) -> None:
        """Side by side only when both columns fit whole in the page (no card cut at the right)."""
        columns = getattr(self, "_light_columns", None)
        if columns is None:
            return
        left, right = self._light_sides
        room = self._light_scroll.viewport().width() - 8
        need = left.minimumSize().width() + right.minimumSize().width() + columns.spacing()
        wide = self.width() >= SIDE_BY_SIDE and room >= need
        columns.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().resizeEvent(event)
        self._fit_lights()

    # Closing -----------------------------------------------------------------------------------------------

    def done(self, result: int) -> None:
        """The kit saves itself; Seeds and Lights stop listening."""
        if self._kit_card is not None:
            from sprigcast.core import style

            kept = style.set_brand(self._kit_card.kit())
            log.info("brand kit: saved (%d colors%s%s)", len(kept.get("colors", {})),
                     ", fonts" if kept.get("title_font") or kept.get("body_font") else "",
                     ", logo" if kept.get("logo") else "")
            self._kit_card._timer.stop()
        if self._seeds is not None:
            host = self._seeds.host
            for signal, slot in ((host.changed, self._seeds.fill), (host.noted, self._seeds._show_notes)):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        if self._lights is not None:
            self._lights.look_timer.stop()
        super().done(result)
        refresh = getattr(self.window_, "_refresh_all", None)
        if self._kit_card is not None and callable(refresh):
            refresh()  # cards using brand-… names follow the kit


def open_brand_kit(window, page: str = "") -> BrandKitWindow:
    """Tools › Brand Kit, on My Brand, Seeds or Lights: one window, left open beside the app as Lights was."""
    card = getattr(window, "_brand_kit_window", None)
    if card is None:
        card = window._brand_kit_window = BrandKitWindow(window, page)
        card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        card.destroyed.connect(lambda *_: setattr(window, "_brand_kit_window", None))
    elif page:
        card.open_page(page)
    card.show()
    card.raise_()
    card.activateWindow()
    return card
