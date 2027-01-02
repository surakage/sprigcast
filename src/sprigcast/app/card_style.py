"""A card plugin's Style tab extras (user 2026-12-04, Lily's plugin-style SPEC) and Tools → Brand Kit.

    ╭ Looks ─────────────────────────────────────╮
    │ [ Night Canopy pixel          ▾]  (⋯)      │   ⋯: Save as My Look, Share This Look, Load a Look, Forget
    ╰────────────────────────────────────────────╯
    ╭ Before and After ──────────────────────────╮
    │   Before              After                │   the card as opened, and as it is now (drawn on change)
    ╰────────────────────────────────────────────╯
    … Colors, Text and Shape (Font, Font File, …), Style Rules

The looks and the kit are core/style.py's (Root's PR 1219); this is only how they're picked and shown.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, ask_text, combo, section, section_title, snug_combo
from sprigcast.core import style
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

LOOK_FILES = "SprigCast Look (*.sprigcast-look)"
BRAND_FILES = "SprigCast Brand Kit (*.sprigcast-brand)"
FONT_FILES = "Fonts (*.ttf *.otf)"
PICTURE_FILES = "Pictures (*.png *.jpg *.jpeg *.webp *.svg)"
PREVIEW_W = 136  # each of Before and After, at most this wide on the card
SAMPLE_H = 96  # a plugin's own picture (its sample) in Before and After, at most this tall
BRAND = "Brand"  # the Looks list's entry made from the Brand kit


def menu_button(tip: str) -> QPushButton:
    """The violet ⋯ (colour sheet: More menus are violet, white dots)."""
    button = QPushButton("⋯")
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    button.setStyleSheet(theme.hue_disc_style(30, theme.HEADER_HUES["menu"], "QPushButton")
                         + "QPushButton { color: #ffffff; font-size: 15px; font-weight: 800; }")
    button.setFixedSize(30, 30)
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def small_button(text: str) -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(theme.button_style(15, "6px 12px") + "QPushButton { font-weight: 700; }")
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def clear_button(tip: str) -> QPushButton:
    button = QPushButton()
    theme.make_cross(button, 26)  # a Remove ×: the plain disc (the red one is only a pop-up's Close)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    button.setAutoDefault(False)
    return button


def every_look() -> dict[str, dict[str, str]]:
    """The Looks list: the ready-made ones, Brand when a kit has colours, then the streamer's own."""
    looks = dict(style.LOOKS)
    if style.brand().get("colors"):
        looks[BRAND] = style.brand_look()
    for name, look in style.my_looks().items():
        looks.setdefault(name, look)
    return looks


def _sample_words(settings: dict[str, Any], cls=None):
    """The card's own words (user 2026-12-04: the preview said "Starting Soon" whatever the card was): its label
    or line as set in the form, and its time when it counts; a vine only on a countdown."""
    import sys

    from sprigcast.core import cards

    module = sys.modules.get(getattr(cls, "__module__", "") or "")
    big = "12:34"
    if module is not None and hasattr(module, "seconds_of") and hasattr(module, "clock_text"):
        try:
            big = module.clock_text(module.seconds_of(settings))
        except Exception:  # noqa: BLE001  (a sample only)
            pass
    countdown = module is not None and hasattr(module, "seconds_of")
    small = ""
    # (user 2026-12-04) a countdown is the number and its bar, or the number only: no words above it
    for key in () if countdown else ("label", "before_text", "line", "text"):
        if isinstance(settings.get(key), str) and settings[key].strip():
            small = settings[key].strip()
            break
    bar = countdown and bool(settings.get("vine", True))
    return cards.Words(big, small, small_on_top=True, badge="sprig", vine=0.6 if bar else None)


def card_picture(settings: dict[str, Any], height: int, ratio: float, cls=None) -> QPixmap:
    """The card as these settings draw it, `height` px tall (Before and After, a kit's preview)."""
    from sprigcast.core import cards

    look = cards.look_of(settings)
    words = _sample_words(settings, cls)
    width = cards.card_width([words], look)
    detail = height * ratio / cards.H
    image = cards.paint(width, words, detail=detail, look=look)
    picture = QPixmap.fromImage(image)
    picture.setDevicePixelRatio(ratio)
    return picture


class FileChip(QWidget):
    """A picked file (a font, a logo): its name in a chip, Add/Change, and a red × to drop it."""

    def __init__(self, path: str, add_words: str, types: str, empty: str = "None", after=None):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        self.path = str(path or "")
        self.types = types
        self.empty = empty
        self.after = after  # called with the new path (a font is copied into SprigCast's folder first)
        self.on_change = None  # called with the path after it changes (the Brand Kit's logo wakes its colour button)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.name = QLabel()
        self.name.setObjectName("fileChip")
        # the same see-through field as the pop-up's other boxes (Dew, 0.6 test build 4: "None" sat darker)
        self.name.setStyleSheet(f"#fileChip {{ background: transparent; border: 1px solid {theme.FIELD_EDGE};"
                                f" border-radius: 12px; padding: 5px 10px; color: {theme.TEXT_BRIGHT};"
                                " font-weight: 700; }")
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.addWidget(self.name, 1)
        self.add = small_button(add_words)
        self.add.clicked.connect(self.pick)
        row.addWidget(self.add)
        self.clear = clear_button(tr("Remove"))
        self.clear.clicked.connect(lambda: self.set_path(""))
        row.addWidget(self.clear)
        self.set_path(self.path)

    def pick(self) -> None:
        start = str(Path(self.path).parent) if self.path else str(Path.home())
        picked, _ = QFileDialog.getOpenFileName(self, tr("Choose file"), start, tr(self.types))
        if picked:
            self.set_path(picked, picked_now=True)

    def set_path(self, path: str, picked_now: bool = False) -> None:
        if picked_now and self.after is not None:
            try:
                path = str(self.after(path))
            except (OSError, ValueError) as exc:
                log.warning("style: couldn't use %s: %s", Path(path).name, exc)
                self.name.setText(tr("Couldn't use that file"))
                return
        self.path = str(path or "")
        shown = Path(self.path).name if self.path else tr(self.empty)
        self.name.setText(shown)
        self.name.setToolTip(self.path)
        self.clear.setVisible(bool(self.path))
        if self.on_change is not None:
            self.on_change(self.path)


class StyleExtras:
    """The Looks card, Before and After, and the Font File row for a card plugin's Settings → Style page.

    form: the SettingsDialog (values(), _set(key, value), fields, defaults); opened: the settings it opened with."""

    def __init__(self, form, opened: dict[str, Any]):
        self.form = form
        self.opened = dict(opened)
        self.font_file = FileChip(str(opened.get("font_file") or ""), "Add Font File", FONT_FILES,
                                  after=style.add_font_file)
        self.font_file.setToolTip(tr("A .ttf or .otf font, used without installing it"))
        self._drawn = None

    # Looks --------------------------------------------------------------------------------------------------

    def looks_card(self) -> QFrame:
        frame, box = section(tr("Looks"), 10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.picker = combo()
        self.picker.setAccessibleName(tr("Looks"))
        # (Dew, build 6 on the PC: the grouped list ran past the screen's bottom) a list of 14 that scrolls: the
        # style sheet's own popup ignored setMaxVisibleItems and opened over the box at full length
        self.picker.setStyleSheet(self.picker.styleSheet() + " QComboBox { combobox-popup: 0; }")
        self.picker.activated.connect(lambda _i: self._use(self.picker.currentData()))
        row.addWidget(self.picker)
        self.more = menu_button(tr("More for looks"))
        self.more.clicked.connect(self._menu)
        row.addWidget(self.more)
        row.addStretch(1)  # (user 2026-12-09 "also the looks") the list as wide as its longest look, no wider
        box.addLayout(row)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"background: transparent; color: {theme.LABEL}; font-size: 12px;")
        self.note.hide()
        box.addWidget(self.note)
        self._fill_picker()
        return frame

    def _heading(self, words: str) -> None:
        """A group's name in the Looks list: small, grey and bold, and it can't be picked."""
        self.picker.addItem(words.upper(), None)
        item = self.picker.model().item(self.picker.count() - 1)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable & ~Qt.ItemFlag.ItemIsEnabled)
        font = item.font()
        font.setBold(True)
        font.setPixelSize(11)
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 1)
        item.setFont(font)
        item.setForeground(QColor(theme.LABEL))

    def _fill_picker(self, picked: str | None = None) -> None:
        self.picker.blockSignals(True)
        self.picker.clear()
        self.looks = every_look()
        # (user 2026-12-09 "the looks dropdown organize them by category") a heading above each group
        # a plugin's `unlooks`: looks that make no sense on its card (Punishments' words with Just Numbers, user
        # 2026-12-12 "make sure the entire plugin is up to standard")
        skip = set(getattr(getattr(self.form, "_cls", None), "unlooks", None) or ())
        for group, names in style.LOOK_GROUPS.items():
            names = [n for n in names if n not in skip]
            if not names:
                continue
            self._heading(tr(group))
            for name in names:
                self.picker.addItem(tr(name), name)
        mine = [name for name in self.looks if name not in style.LOOKS and name != BRAND]
        if mine or BRAND in self.looks:
            self._heading(tr("Your Looks"))
            for name in ([BRAND] if BRAND in self.looks else []) + mine:
                self.picker.addItem(tr(name) if name == BRAND else name, name)
        current = picked or self._matching()
        index = self.picker.findData(current) if current else -1
        if index < 0:
            self.picker.insertItem(0, tr("Your Own"), None)  # what's set matches no look
            index = 0
        self.picker.setCurrentIndex(index)
        snug_combo(self.picker, 160)
        self.picker.blockSignals(False)

    def settings(self) -> dict[str, Any]:
        return {**self.opened, **self.form.values(), "font_file": self.font_file.path}

    def _matching(self) -> str | None:
        now = style.look_settings(self.settings())
        for name, look in self.looks.items():
            filled = style.look_settings(style.apply_look(self.settings(), look, self.form.defaults))
            if filled == now:
                return name
        return None

    def _use(self, name) -> None:
        look = self.looks.get(name) if name else None
        if look is None:
            return
        applied = style.apply_look(self.settings(), look, self.form.defaults)
        for key in style.look_settings(applied):
            if key == "font_file":
                self.font_file.set_path(applied.get(key, ""))
            elif key in self.form.fields:
                self.form._set(key, applied.get(key, ""))
        index = self.picker.findData(None)
        if index >= 0 and name is not None:
            self.picker.removeItem(index)
        self._say("")

    def _menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self.more)
        theme.rounded_menus(menu)
        menu.addAction(tt("Save as My Look…")).triggered.connect(self.save_mine)
        menu.addAction(tt("Share This Look…")).triggered.connect(self.share)
        menu.addAction(tt("Load a Look…")).triggered.connect(self.load)
        picked = self.picker.currentData()
        if picked in style.my_looks():
            menu.addSeparator()
            menu.addAction(tr("Forget “{name}”", name=picked)).triggered.connect(lambda: self.forget(picked))
        menu.popup(self.more.mapToGlobal(self.more.rect().bottomLeft()))
        self._open_menu = menu

    def save_mine(self) -> None:
        name, ok = ask_text(self.form, tr("Save as My Look"), tr("Name"), primary="Save",
                            placeholder=tr("My Cozy Look"))
        if not ok or not name.strip():
            return
        try:
            style.save_my_look(name, self.settings())
        except ValueError as exc:
            self._say(str(exc).capitalize() + ".")
            return
        self._fill_picker(" ".join(name.split())[:40])
        self._say(tr("Saved. It's in every card's Looks now."))

    def share(self) -> None:
        name = self.picker.currentData() or tr("My look")
        path, _ = QFileDialog.getSaveFileName(self.form, tr("Share This Look"),
                                              str(Path.home() / f"{name}.sprigcast-look"), tr(LOOK_FILES))
        if not path:
            return
        try:
            style.export_look(path, name, self.settings())
        except OSError as exc:
            self._say(tr("Couldn't save it: {why}", why=exc.strerror or exc))
            return
        self._say(tr("Saved as {file}", file=Path(path).name))

    def load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.form, tr("Load a Look"), str(Path.home()), tr(LOOK_FILES))
        if not path:
            return
        try:
            name, look = style.import_look(path)
            style.save_my_look(name if name not in style.LOOKS else f"{name} (shared)", look)
        except ValueError as exc:
            self._say(str(exc).capitalize() + ".")
            return
        kept = name if name not in style.LOOKS else f"{name} (shared)"
        self._fill_picker(kept)
        self._use(kept)
        self._say(tr("Loaded “{name}”.", name=kept))

    def forget(self, name: str) -> None:
        style.forget_my_look(name)
        self._fill_picker()
        self._say(tr("Forgot “{name}”.", name=name))

    def _say(self, words: str) -> None:
        self.note.setText(words)
        self.note.setVisible(bool(words))

    # Before and After ---------------------------------------------------------------------------------------

    def before_after_card(self) -> QFrame:
        frame, box = section(tr("Before and After"), 8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        self.before = QLabel()
        self.after = QLabel()
        for col, (words, label) in enumerate(((tt("Before"), self.before), (tt("After"), self.after))):
            name = QLabel(words)
            name.setStyleSheet(f"background: transparent; color: {theme.LABEL}; font-size: 12px; font-weight: 800;")
            grid.addWidget(name, 0, col, Qt.AlignmentFlag.AlignHCenter)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setMinimumHeight(64)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # never widens the pop-up
            label.setObjectName("styleShot")
            label.setStyleSheet(f"#styleShot {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                                " border-radius: 12px; padding: 8px; }")
            grid.addWidget(label, 1, col)
            grid.setColumnStretch(col, 1)
        box.addLayout(grid)
        # (Dew 2026-12-08, the user's stream log: a leaf's settings froze the window 357 ms as they opened while
        # live) the two pictures are drawn the first time the card is seen (Style tab), not as the pop-up opens
        self._before_drawn = False
        self._timer = QTimer(self.after)
        self._timer.setInterval(250)  # only while the pop-up is open; redrawn only when something changed
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        QTimer.singleShot(0, self.after, self.refresh)  # shown at once when the card is on the first tab
        return frame

    def _shot(self, settings: dict[str, Any]) -> QPixmap:
        ratio = self.form.devicePixelRatioF() or 1.0
        from sprigcast.app.source_preview import has_sample, sample_qimage

        cls = getattr(self.form, "_cls", None)
        if has_sample(cls):  # (Dew, V1 build 9) the plugin's own picture, as its Preview, not a 12:34 card
            image = sample_qimage(cls, settings, getattr(self.form, "preview_focus", None))
            if image is not None:
                picture = QPixmap.fromImage(image).scaled(round(PREVIEW_W * ratio), round(SAMPLE_H * ratio),
                                                          Qt.AspectRatioMode.KeepAspectRatio,
                                                          Qt.TransformationMode.SmoothTransformation)
                picture.setDevicePixelRatio(ratio)
                return picture
        try:
            picture = card_picture(settings, 48, ratio, cls)
        except Exception:  # noqa: BLE001  (a preview never stops the pop-up)
            log.warning("style: couldn't draw the preview", exc_info=True)
            return QPixmap()
        if picture.width() / ratio > PREVIEW_W:
            picture = picture.scaledToWidth(round(PREVIEW_W * ratio), Qt.TransformationMode.SmoothTransformation)
            picture.setDevicePixelRatio(ratio)
        return picture

    def refresh(self) -> None:
        if not self.after.isVisibleTo(self.form):  # on a tab not shown yet: nothing drawn for it
            return
        if not self._before_drawn:
            self._before_drawn = True
            self.before.setPixmap(self._shot(self.opened))
        now = self.settings()
        key = (tuple(sorted((k, str(v)) for k, v in now.items())), getattr(self.form, "preview_focus", None))
        if key == self._drawn:
            return
        self._drawn = key
        self.after.setPixmap(self._shot(self.settings()))

    def font_file_row(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(6)
        name = QLabel(tt("Font File"))
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        column.addWidget(name)
        column.addWidget(self.font_file)
        return column

    def reset(self) -> None:
        self.font_file.set_path("")


# Tools → Brand Kit ---------------------------------------------------------------------------------------------


class BrandKitCard(CardDialog):
    """Set your brand once: up to 6 named colours, a title and a body font, a logo, frame and background. Every
    card's Style can then use them by name (brand-1, brand-title, brand-logo…) and the Looks list gets Brand."""

    def __init__(self, parent=None):
        super().__init__("Brand Kit", parent, width=480)
        self.add_close()
        kit = style.brand()
        intro = QLabel(tr("Set your brand once. Every card can use it, and changing it here changes them all."))
        intro.setWordWrap(True)
        intro.setStyleSheet(f"background: transparent; color: {theme.TEXT}; font-size: 13px;")
        self.body.addWidget(intro)
        # name and preview
        top = self.section("Your Brand", 10)
        self.name = QLineEdit(str(kit.get("name") or ""))
        self.name.setPlaceholderText(tr("Brand name (for sharing)"))
        self.name.setMaxLength(40)
        top.addWidget(self.name)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setObjectName("styleShot")
        self.preview.setStyleSheet(f"#styleShot {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                                   " border-radius: 12px; padding: 10px; }")
        self.preview.setMinimumHeight(76)
        top.addWidget(self.preview)
        # (user 2026-12-08 "not one long list, utilize tabs") Colors, Fonts and Pictures each on a tab under the
        # preview, picked by the house's pill; the stack keeps the tallest tab's size so the pop-up never jumps
        from sprigcast.app.leaf_pops import crisp_pill
        from sprigcast.app.media_dialog import Choice

        self.tab_names = ("Colors", "Fonts", "Pictures")
        self.tab_picker = crisp_pill(Choice(tuple(enumerate(self.tab_names)), 0, pill=True))
        for chip in self.tab_picker.group.buttons():
            chip.setMinimumHeight(30)
        self.body.addWidget(self.tab_picker)
        self.pages = QStackedWidget()
        self.pages.setStyleSheet("QStackedWidget { background: transparent; }")
        self.pages.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.body.addWidget(self.pages)
        self.tab_picker.group.idClicked.connect(self.show_tab)

        def page(title: str) -> QVBoxLayout:
            frame, box = section(tr(title), 8)
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            lay = QVBoxLayout(holder)
            lay.setContentsMargins(0, 0, 0, 0)
            frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)  # every tab full width
            lay.addWidget(frame)
            lay.addStretch(1)
            self.pages.addWidget(holder)
            return box

        # colours
        colours = page("Colors")
        self.colour_rows: list[tuple[QLineEdit, QLineEdit]] = []
        # (Dew's sweep 47) one line per colour, its colour then its name; an unnamed one shows "Color 1" (kept
        # as brand-1, the name cards use for it), not "brand-1" in the box
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        named = list((kit.get("colors") or {}).items())
        for i in range(style.MOST_BRAND_COLOURS):
            label, value = named[i] if i < len(named) else (f"brand-{i + 1}", "")
            name = QLineEdit("" if label == f"brand-{i + 1}" else label)
            name.setMaxLength(24)
            name.setPlaceholderText(tt(f"Color {i + 1}"))
            name.setProperty("fallback", f"brand-{i + 1}")
            name.setFixedHeight(38)  # the colour pill's height: one even line
            name.setToolTip(tr("Its name in card Styles (empty: brand-{n})", n=i + 1))
            code = QLineEdit(value)
            self.colour_rows.append((name, code))
            grid.addWidget(self._colour_pill(code), i, 0)
            grid.addWidget(name, i, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        colours.addLayout(grid)
        from_logo = small_button("Pick Colors From My Logo")
        from_logo.clicked.connect(self._colours_from_logo)
        self.from_logo = from_logo
        colours.addWidget(from_logo, 0, Qt.AlignmentFlag.AlignLeft)
        # fonts
        fonts = page("Fonts")
        self.fonts: dict[str, tuple[QComboBox, FileChip]] = {}
        for key, words in (("title_font", "Title Font"), ("body_font", "Body Font")):
            value = str(kit.get(key) or "")
            fonts.addWidget(section_title(tt(words)))
            box = combo()
            box.setEditable(True)
            box.addItem(tr("SprigCast's own"), "")
            for family in style.FONTS[1:]:
                box.addItem(tr(family), family)
            is_file = value.lower().endswith((".ttf", ".otf"))
            index = box.findData(value) if not is_file else 0
            if index >= 0:
                box.setCurrentIndex(index)
            else:
                box.setEditText(value)
            chip = FileChip(value if is_file else "", "Add Font File", FONT_FILES, after=style.add_font_file)
            fonts.addWidget(box)
            fonts.addWidget(chip)
            self.fonts[key] = (box, chip)
        # pictures
        pictures = page("Pictures")
        self.pictures: dict[str, FileChip] = {}
        for key, words in (("logo", "Logo"), ("frame", "Frame"), ("background", "Background")):
            pictures.addWidget(section_title(tt(words)))
            chip = FileChip(str(kit.get(key) or ""), "Choose", PICTURE_FILES)
            pictures.addWidget(chip)
            self.pictures[key] = chip
        # (Dew, build 18, F8; Petal) Pick Colors From My Logo stood bright with no logo: it's off until there is one
        self.pictures["logo"].on_change = self._logo_changed
        self._logo_changed(self.pictures["logo"].path)
        # share / load, then Save
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"background: transparent; color: {theme.LABEL}; font-size: 12px;")
        self.note.hide()
        self.body.addWidget(self.note)
        self.save = self.add_buttons("Save")
        self.more = menu_button(tr("Share or load a brand kit"))
        self.more.clicked.connect(self._menu)
        self.button_row.insertWidget(0, self.more)
        self._timer = QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._drawn = None
        self._refresh()
        self.show_tab(0)

    def show_tab(self, index: int) -> None:
        """Colors, Fonts or Pictures. The pop-up takes the shown tab's height (Dew, 0.6 test build 4: it stayed
        as tall as Colors, with a big empty gap under Fonts and Pictures)."""
        for i in range(self.pages.count()):
            self.pages.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
                                               if i == index else QSizePolicy.Policy.Ignored)
        self.pages.setCurrentIndex(index)
        self.tab_picker.set_value(index)
        self.pages.updateGeometry()
        if self.isVisible():
            QTimer.singleShot(0, self, self._fit_height)

    def _fit_height(self) -> None:
        self.resize(self.width(), self.sizeHint().height())

    def _colour_pill(self, code: QLineEdit) -> QWidget:
        from sprigcast.app.color_picker import Swatch, color_of, hex_of, pick_color
        from sprigcast.app.settings_dialog import COLOR_PILL_STYLE
        from sprigcast.app.press_room import give_room

        pill = QFrame()
        pill.setObjectName("colorPill")
        pill.setStyleSheet(COLOR_PILL_STYLE)
        pill.setFixedHeight(38)
        row = QHBoxLayout(pill)
        row.setContentsMargins(8, 0, 6, 0)
        row.setSpacing(6)
        swatch = Swatch(code.text(), 22)
        give_room(swatch)

        def show(text: str) -> None:
            from PySide6.QtGui import QColor

            swatch.show_color(color_of(text) if text.strip() else QColor())

        def pick() -> None:
            current = color_of(code.text())
            chosen = pick_color(current if current.isValid() else "#ffffff", self, tr("Color"))
            if chosen.isValid():
                code.setText(hex_of(chosen))

        swatch.clicked.connect(pick)
        code.textChanged.connect(show)
        show(code.text())
        code.setPlaceholderText(tr("None"))
        row.addWidget(swatch)
        row.addWidget(code, 1)
        return pill

    def kit(self) -> dict:
        colours = {}
        for name, code in self.colour_rows:
            if code.text().strip():
                colours[name.text().strip() or name.property("fallback")] = code.text().strip()
        out: dict[str, Any] = {"name": self.name.text().strip(), "colors": colours}
        for key, (box, chip) in self.fonts.items():
            out[key] = chip.path or box.currentText().strip()
            if not chip.path:
                index = box.findText(out[key])
                out[key] = box.itemData(index) if index >= 0 else out[key]
        for key, chip in self.pictures.items():
            out[key] = chip.path
        return out

    def _refresh(self) -> None:
        kit = self.kit()
        key = repr(sorted((k, repr(v)) for k, v in kit.items()))
        if key == self._drawn:
            return
        self._drawn = key
        # always on (Dew, 0.6 test build 4: greyed out it read as broken): with no logo yet it asks for one
        self.from_logo.setToolTip(tr("Picks your colors from your logo") if self.pictures["logo"].path
                                  else tr("Choose your logo, then its colors are picked for you"))
        taken = [name.text().strip() for name, code in self.colour_rows
                 if code.text().strip() and name.text().strip().lower() in style.NAMED]
        if taken:  # a name that's already a colour word (gold, red…) is kept as "<name>-brand": say so
            self._say(tr("“{name}” is already a color word, so it's saved as “{name}-brand”.", name=taken[0]))
        names = [n for n, _c in ((name.text().strip() or name.property("fallback"), code.text().strip())
                                 for name, code in self.colour_rows) if _c]
        if not names:
            self.preview.setText(tr("Add a color to see your card"))
            self.preview.setStyleSheet(self.preview.styleSheet() + f"#styleShot {{ color: {theme.LABEL}; }}")
            return
        before = style.brand()
        try:  # drawn with this kit for a moment, then the kept one put back (nothing is saved until Save)
            style._brand = style._clean_brand(kit)
            style.parse_look.cache_clear()
            style._resolve.cache_clear()
            look = style.brand_look()
            self.preview.setPixmap(card_picture({**look}, 56, self.devicePixelRatioF() or 1.0))
        except Exception:  # noqa: BLE001
            log.warning("brand kit: couldn't draw the preview", exc_info=True)
        finally:
            style._brand = before
            style.parse_look.cache_clear()
            style._resolve.cache_clear()

    def _logo_changed(self, path: str) -> None:
        if self.from_logo.isEnabled() != bool(path):
            log.info("brand kit: Pick Colors From My Logo is %s (%s)", "on" if path else "off",
                     "a logo is in" if path else "no logo yet")
        self.from_logo.setEnabled(bool(path))
        self.from_logo.setToolTip("" if path else tr("Add a logo under Pictures first."))

    def _colours_from_logo(self) -> None:
        logo = self.pictures["logo"].path
        if not logo:
            self.pictures["logo"].pick()
            logo = self.pictures["logo"].path
            if not logo:
                return
        found = style.colours_from_image(logo)
        if not found:
            self._say(tr("Couldn't find colors in that picture."))
            return
        for (_name, code), value in zip(self.colour_rows, found, strict=False):
            code.setText(value)
        self._say(tr("Picked {n} colors from your logo.", n=len(found)))

    def _menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self.more)
        theme.rounded_menus(menu)
        menu.addAction(tt("Share Brand Kit…")).triggered.connect(self.share)
        menu.addAction(tt("Load Brand Kit…")).triggered.connect(self.load)
        menu.popup(self.more.mapToGlobal(self.more.rect().bottomLeft()))
        self._open_menu = menu

    def share(self) -> None:
        name = self.name.text().strip() or tr("My brand")
        path, _ = QFileDialog.getSaveFileName(self, tr("Share Brand Kit"),
                                              str(Path.home() / f"{name}.sprigcast-brand"), tr(BRAND_FILES))
        if path:
            try:
                style.export_brand(path, self.kit())
                self._say(tr("Saved as {file}", file=Path(path).name))
            except OSError as exc:
                self._say(tr("Couldn't save it: {why}", why=exc.strerror or exc))

    def load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Load Brand Kit"), str(Path.home()), tr(BRAND_FILES))
        if not path:
            return
        try:
            kit = style.import_brand(path)
        except ValueError as exc:
            self._say(str(exc).capitalize() + ".")
            return
        self.fill(kit)
        self._say(tr("Loaded. Save to use it."))

    def fill(self, kit: dict) -> None:
        self.name.setText(str(kit.get("name") or ""))
        named = list((kit.get("colors") or {}).items())
        for i, (name, code) in enumerate(self.colour_rows):
            label, value = named[i] if i < len(named) else (f"brand-{i + 1}", "")
            name.setText("" if label == f"brand-{i + 1}" else label)
            code.setText(value)
        for key, (box, chip) in self.fonts.items():
            value = str(kit.get(key) or "")
            is_file = value.lower().endswith((".ttf", ".otf"))
            box.setEditText("" if is_file else value)
            chip.set_path(value if is_file else "")
        for key, chip in self.pictures.items():
            chip.set_path(str(kit.get(key) or ""))

    def _say(self, words: str) -> None:
        self.note.setText(words)
        self.note.setVisible(bool(words))

    def accept(self) -> None:
        kept = style.set_brand(self.kit())
        log.info("brand kit: saved (%d colors%s%s)", len(kept.get("colors", {})),
                 ", fonts" if kept.get("title_font") or kept.get("body_font") else "",
                 ", logo" if kept.get("logo") else "")
        super().accept()


def open_brand_kit(window) -> BrandKitCard:
    from sprigcast.app.modal import modal

    card = BrandKitCard(window)
    modal(card)
    return card
