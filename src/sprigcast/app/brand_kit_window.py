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

from sprigcast.app import icons, theme
from sprigcast.app.rail_window import RULE, RailWindow
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

COLUMNS = 2  # colour chips across: room for each one's code and name
COLOUR_ROW = 40  # (0.8 flat) a colour's flat row
FORM_ROW = 46  # a Fonts or Pictures row: a 36 px box with air
BRAND_WIDE = 1180  # (Petal set 4) narrower: "Colors From My Logo"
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
    """A pop-up's card on a page: shown, with the page's own width. It stays the pop-up's until the page takes it: in
    nothing, showing it made it a window of its own for a moment."""
    frame.show()
    return frame


class BrandKitWindow(RailWindow):
    TITLE = "Brand Kit"
    ICON = "palette"
    PAGES = (("brand", "My Brand", "palette"), RULE, ("seeds", "Seeds", "leaf"), ("lights", "Lights", "bulb"))
    EDGE_PAGES = frozenset({"brand", "seeds", "lights"})
    SIZE = (1240, 800)
    LEAST = (760, 620)  # (user 12-27 size limits) My Brand's sections stay whole: shorter squeezed their rows

    def __init__(self, window, page: str = "", parent: QWidget | None = None):
        self.window_ = window
        self._kit_card = None
        self._seeds = None
        self._lights_made = None
        self._light_steps: list = []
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
        if self._lights_made is not None:
            if key == "lights":
                from sprigcast import key_lights

                key_lights.read_all()
                self._lights_made.look_timer.start()
            else:
                self._lights_made.look_timer.stop()

    # My Brand -------------------------------------------------------------------------------------------------

    def page_brand(self) -> QWidget:
        """(0.8 flat, Petal set 4) the middle column's tinted bars Your Brand, Fonts and Pictures over flat rows, the
        colours a 2-wide flat grid (dot, name, code at the right on one line), and the Preview pane on the well
        shade beside it, split by one line. The whole page fits at 1280x800 and 1024x768 with no scrolling."""
        from sprigcast.app import card as card_parts
        from sprigcast.app.card_style import BrandKitCard

        kit = self._kit_card = BrandKitCard(self)
        kit.hide()
        kit._timer.timeout.connect(self._show_users)

        top, box = card_parts.flat_section("Your Brand", spacing=0, margins=(0, 0, 0, 0))
        top.bar.setStyleSheet(top.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        line = QHBoxLayout()
        line.setContentsMargins(24, 10, 20, 10)
        line.setSpacing(10)
        line.addWidget(kit.name, 1)
        kit.from_logo.setStyleSheet(theme.button_style(15, "6px 14px") + "QPushButton { font-weight: 800; }"
                                    + theme.TEST_COLORS)
        line.addWidget(kit.from_logo)
        box.addLayout(line)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)
        self._chips: list[QFrame] = []
        for i, (name, code) in enumerate(kit.colour_rows):
            chip = QFrame()
            chip.setObjectName("colourChip")
            chip.setFixedHeight(COLOUR_ROW)
            row = QHBoxLayout(chip)
            row.setSpacing(10)
            pill = code.parentWidget()  # its swatch (click to pick), the name, the code at the right
            swatch = pill.layout().itemAt(0).widget()
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(swatch)
            name.setFixedHeight(24)
            name.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {theme.TEXT_BRIGHT};"
                               " font-weight: 800; padding: 0; }")
            code.setFixedHeight(24)
            code.setFixedWidth(code.fontMetrics().horizontalAdvance("#DDDDDDDD") + 6)
            code.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._short_code(code)
            code.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {theme.MUTED};"
                               " font-weight: 600; padding: 0; }")
            row.addWidget(name, 1)
            row.addWidget(code)
            pill.hide()
            grid.addWidget(chip, i // COLUMNS, i % COLUMNS)
            self._chips.append(chip)
            code.textChanged.connect(lambda _t: self._show_chips())
        self.add_colour = QPushButton("  " + tt("Add a color"), self)
        self.add_colour.setObjectName("addColour")
        self.add_colour.setIcon(icons.icon("plus", theme.LABEL, 16))
        self.add_colour.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_colour.setFixedHeight(COLOUR_ROW)
        self.add_colour.clicked.connect(self._add_colour)
        self._colour_grid = grid
        for column in range(COLUMNS):
            grid.setColumnStretch(column, 1)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        box.addWidget(rule)
        box.addLayout(grid)
        note = QHBoxLayout()
        note.setContentsMargins(24, 0, 20, 0)
        note.addWidget(kit.note)
        box.addLayout(note)

        fonts, fbox = card_parts.flat_section("Fonts", spacing=0, margins=(0, 0, 0, 0))
        fonts.bar.setStyleSheet(fonts.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))  # (the rows above draw it)
        for key, words in (("title_font", "Title"), ("body_font", "Body")):
            pick, chip = kit.fonts[key]
            row = self._form_row(fbox, words)
            row.addWidget(pick, 1)
            row.addWidget(chip, 1)
            chip.add.setStyleSheet(theme.button_style(15, "6px 14px") + "QPushButton { font-weight: 800; }"
                                   + theme.SAVE_COLORS)  # (Petal) adding a file is an Add job: green
            self._font_follows(pick, chip, row)
        pictures, pbox = card_parts.flat_section("Pictures", spacing=0, margins=(0, 0, 0, 0))
        pictures.bar.setStyleSheet(pictures.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))  # (the rows above draw it)
        for key, words in (("logo", "Logo"), ("frame", "Frame"), ("background", "Backdrop")):
            row = self._form_row(pbox, words)
            chip = kit.pictures[key]
            keep = chip.clear.sizePolicy()
            keep.setRetainSizeWhenHidden(True)  # (Petal) every Choose lines up, with or without its ×
            chip.clear.setSizePolicy(keep)
            self._plain_x(chip.clear)
            row.addWidget(chip, 1)

        middle = QWidget()
        left = QVBoxLayout(middle)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        left.addWidget(top)
        left.addWidget(fonts)
        left.addWidget(pictures)
        left.addStretch(1)

        preview, vbox = card_parts.flat_section("Preview", spacing=10, margins=(20, 16, 20, 16))
        preview.bar.setStyleSheet(preview.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        preview.setObjectName("brandWell")  # (Petal) a Preview is one well shade, no box inside
        preview.setStyleSheet(f"#brandWell {{ background: {theme.BG}; border: none; }}")
        kit.preview.setStyleSheet("#styleShot { background: transparent; border: none; padding: 10px; }")
        kit.preview.setMinimumHeight(200)
        vbox.addStretch(1)
        vbox.addWidget(kit.preview)
        self.users = QLabel()
        self.users.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.users.setWordWrap(True)
        self.users.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        vbox.addWidget(self.users)
        vbox.addStretch(1)

        page = QWidget()
        columns = QHBoxLayout(page)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        columns.addWidget(middle, 3)
        split = QFrame()
        split.setFixedWidth(1)
        split.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        columns.addWidget(split)
        columns.addWidget(preview, 2)
        self._show_chips()
        self._show_users()
        self._fit_brand()
        return page

    @staticmethod
    def _form_row(box: QVBoxLayout, words: str) -> QHBoxLayout:
        """A flat row under a bar: its name at the left edge, a hairline under it."""
        frame = QFrame()
        frame.setObjectName("brandRow")
        frame.setFixedHeight(FORM_ROW)
        frame.setStyleSheet(f"#brandRow {{ background: transparent; border: none;"
                            f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        row = QHBoxLayout(frame)
        row.setContentsMargins(24, 0, 20, 0)
        row.setSpacing(10)
        label = QLabel(tt(words))
        label.setObjectName("fieldLabel")
        label.setFixedWidth(80)
        row.addWidget(label)
        box.addWidget(frame)
        return row

    @staticmethod
    def _plain_x(button: QPushButton) -> None:
        """(Petal set 4) Clear is a plain ×, no disc: the red × is only for closing."""
        from PySide6.QtCore import QSize

        button.setIcon(theme.cross_icon(theme.MUTED, 10, 1.8))
        button.setIconSize(QSize(10, 10))
        button.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 13px; }}"
                             f"QPushButton:hover {{ background: {theme.SELECT_BG}; }}")

    def _cell_look(self, widget: QWidget, column: int, dashed: bool = False) -> None:
        """A colour cell: a hairline under it, and one between the two columns."""
        side = f" border-right: 1px solid {theme.PANE_LINE};" if column == 0 else ""
        pad = (24, 16) if column == 0 else (16, 20)
        name = widget.objectName()
        if dashed:
            widget.setStyleSheet(
                f"QPushButton#{name} {{ background: transparent; color: {theme.LABEL}; border: none;"
                f" border-bottom: 1px solid {theme.PANE_LINE};{side} border-radius: 0px; text-align: left;"
                f" padding: 0px {pad[1]}px 0px {pad[0]}px; font-weight: 700;"
                f" min-height: {COLOUR_ROW - 1}px; max-height: {COLOUR_ROW - 1}px; }}"  # (Hemlock) a sheet's height beats setFixedHeight
                f"QPushButton#{name}:hover {{ color: {theme.TEXT_BRIGHT}; background: {theme.SELECT_BG}; }}")
            return
        widget.setStyleSheet(f"#{name} {{ background: transparent; border: none;"
                             f" border-bottom: 1px solid {theme.PANE_LINE};{side} border-radius: 0px; }}")
        widget.layout().setContentsMargins(pad[0], 0, pad[1], 0)

    def _fit_brand(self) -> None:
        """(Petal set 4) under 1180 px the violet button says less."""
        kit = self._kit_card
        if kit is None:
            return
        kit.from_logo.setText(tt("Pick Colors From My Logo") if self.width() >= BRAND_WIDE
                              else tt("Colors From My Logo"))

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
                self._cell_look(chip, shown % COLUMNS)
                shown += 1
            elif free is None:
                free = i
        self.add_colour.setVisible(free is not None)
        if free is not None:
            grid.addWidget(self.add_colour, shown // COLUMNS, shown % COLUMNS)
            self._cell_look(self.add_colour, shown % COLUMNS, dashed=True)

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
        from sprigcast.app.card import flatten_section
        from sprigcast.app.rail_window import edge_page

        # (0.8 flat, Petal set 15-b) Your Seeds as lined rows under its tinted bar, the picked seed's boxes and
        # Lately on the other side of one line, all edge to edge
        flatten_section(mine, line_on_top=False, edge=True)
        flatten_section(seeds.fields_card, line_on_top=False)
        flatten_section(seeds.notes_card)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(_lent(mine))
        left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(_lent(seeds.fields_card))
        right.addWidget(_lent(seeds.notes_card))
        right.addStretch(1)
        seeds._show_notes()  # (after lending, which shows each card) hidden again when there's nothing in it
        seeds._fields_for = ()
        seeds._fill_fields()
        scroll, page = edge_page()
        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        columns.addLayout(left, 1)
        split = QFrame()
        split.setFixedWidth(1)
        split.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        columns.addWidget(split)
        columns.addLayout(right, 1)  # half: a seed's Message box shows its words whole
        page.layout().addLayout(columns, 1)
        return scroll

    # Lights ---------------------------------------------------------------------------------------------------

    def page_lights(self) -> QWidget:
        """Made in parts, a tick apart: at once it held the window 0.3 s on the PC (Dew, build 12)."""
        from sprigcast.app.rail_window import edge_page

        self._light_scroll, page = edge_page()

        def make() -> None:
            from sprigcast.app.lights_window import LightsWindow

            self._lights_made = LightsWindow(self, fill=False)
            self._lights_made.hide()

        self._light_steps = [make, lambda: self._lights_made.refresh(), lambda: self._lay_lights(page)]
        if self.isVisible():
            QTimer.singleShot(0, self, self._light_step)
        else:
            self._finish_lights()
        return self._light_scroll

    def _light_step(self) -> None:
        if self._light_steps:
            self._light_steps.pop(0)()
            if self._light_steps:
                QTimer.singleShot(0, self, self._light_step)

    def _finish_lights(self) -> None:
        while self._light_steps:
            self._light_steps.pop(0)()

    @property
    def _lights(self):
        """The Lights page's parts (whatever is still to come is made now), or None before it's opened."""
        self._finish_lights()
        return self._lights_made

    def _lay_lights(self, page: QWidget) -> None:
        lights = self._lights_made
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
        from sprigcast.app.card import flatten_section

        # (0.8 flat, Petal set 15-b) each part under its own tinted bar, flat on the pane, edge to edge
        flatten_section(lights.lights_frame, line_on_top=False, edge=True)  # its rows bring their own edge
        lights.empty.setStyleSheet(lights.empty.styleSheet() + " padding: 10px 20px 12px 20px;")
        for frame in (lights.add_frame, lights.rules_frame, lights.viewers_frame):
            flatten_section(frame)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(_lent(lights.lights_frame))
        left.addWidget(_lent(lights.add_frame))
        left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(_lent(lights.rules_frame))
        right.addStretch(1)
        rows = page.layout()
        rows.setSpacing(0)
        columns = self._light_columns = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        columns.setSpacing(0)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self._light_sides = (left, right)
        rows.addLayout(columns)
        rows.addWidget(_lent(lights.viewers_frame))
        every_card()  # after lending (lending shows a card): no lights = only Add Lights
        QTimer.singleShot(0, self, lambda: self.page_shown(self.current_page()))
        rows.addStretch(1)
        self._fit_lights()

    def _fit_lights(self) -> bool:
        """Side by side only when both columns fit whole in the page (no card cut at the right)."""
        columns = getattr(self, "_light_columns", None)
        if columns is None:
            return False
        left, right = self._light_sides
        scroll = self._light_scroll  # (as if its scroll bar were showing: the columns don't flip when it comes)
        room = scroll.width() - scroll.frameWidth() * 2 - scroll.verticalScrollBar().sizeHint().width() - 8
        def widest(side) -> int:  # (the cards as they are now: a side's layout kept an old, smaller answer)
            cards = (side.itemAt(i).widget() for i in range(side.count()))
            return max([side.minimumSize().width()] + [card.minimumSizeHint().width() for card in cards
                                                        if card is not None and not card.isHidden()])

        # (Dew, build 13: side by side the page was 9 px wider than its pane, so the rail folded to its icons on
        # Lights alone and the page names moved under the mouse)
        need = widest(left) + widest(right) + columns.spacing()
        wide = self.width() >= SIDE_BY_SIDE and room >= need
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if columns.direction() == direction:
            return False
        columns.setDirection(direction)
        return True

    def _fit_page(self) -> None:
        """Lights' columns are picked for the pane first, so the rail keeps its names when they fit one above the
        other (My Brand and Seeds keep them too)."""
        if self.isVisible() and self.current_page() == "lights" and not self._compact and self._fit_lights():
            QTimer.singleShot(0, self, self._fit_page)  # measured once the columns are laid out again
            return
        super()._fit_page()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().resizeEvent(event)
        self._fit_lights()
        self._fit_brand()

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
        self._light_steps.clear()
        if self._lights_made is not None:
            self._lights_made.look_timer.stop()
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
