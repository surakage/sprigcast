"""The sound pickers as Version 1 draws them (mockup 44): Audio Input, Audio Output and an app sound's apps.

Each is a pop-up of pills in two columns under a search field, the picked one pale green with its tick, then
Cancel and Save. They only pick: what a pick does is still the main window's (_pick_audio_device,
_pick_app_sound_apps), so nothing about how a sound works changes.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction, QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.card import FIELD_STYLE, CardDialog
from sprigcast.core.lang import tr, tt

WIDTH = 420  # (mockup: 400 at its scale, two columns of pills)
PILL_H = 38
ROWS_SHOWN = 6  # the list scrolls past six rows, as the mockup's

PICK_PILL = (
    f"QPushButton#pickPill {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE};"
    f" border-radius: {PILL_H // 2}px; min-height: {PILL_H - 2}px; max-height: {PILL_H - 2}px; padding: 0px; }}"
    f"QPushButton#pickPill:hover {{ background: {theme.RAISED_HOVER}; }}"
    f"QPushButton#pickPill:checked {{ background: {theme.SELECT_BG}; border: 1.5px solid {theme.SELECT_EDGE}; }}")


def tick_pixmap(colour: str, size: int = 14) -> QPixmap:
    """The mockup's thin tick, drawn sharp at the screen's scale."""
    ratio = 2.0
    pix = QPixmap(round(size * ratio), round(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(colour), size * 0.14)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    path = QPainterPath(QPointF(size * 0.18, size * 0.52))
    path.lineTo(QPointF(size * 0.42, size * 0.74))
    path.lineTo(QPointF(size * 0.84, size * 0.28))
    p.drawPath(path)
    p.end()
    return pix


def pick_pill(text: str, icon: str | None) -> QPushButton:
    """A pill to pick: its icon, its name in bold, and a tick at the far end while it's picked."""
    button = QPushButton()
    button.setObjectName("pickPill")
    button.setCheckable(True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(PICK_PILL)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    button.setToolTip(text)
    button.setAccessibleName(text)
    button.name = text
    inside = QHBoxLayout(button)
    inside.setContentsMargins(14, 0, 12, 0)
    inside.setSpacing(8)
    mark = QLabel()
    words = _Eliding(text)
    bold = words.font()
    bold.setWeight(bold.Weight.Bold)
    words.setFont(bold)
    words.setMinimumWidth(10)
    words.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    tick = QLabel()
    tick.setPixmap(tick_pixmap(theme.SELECT_TEXT))
    for part in (mark, words, tick):
        part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        part.setStyleSheet("background: transparent;")
    if icon:
        inside.addWidget(mark)
    else:
        mark.hide()
    inside.addWidget(words, 1)
    inside.addWidget(tick)

    def look(on: bool) -> None:
        colour = theme.SELECT_TEXT if on else theme.TEXT_BRIGHT
        words.setStyleSheet(f"background: transparent; color: {colour};")
        if icon:
            mark.setPixmap(icons.icon(icon, theme.SELECT_TEXT if on else theme.LABEL, 15).pixmap(15, 15))
        tick.setVisible(on)

    button.toggled.connect(look)
    look(False)
    return button


class _Eliding(QLabel):
    """A name that ends in "…" when its pill is too narrow, rather than being cut off mid letter."""

    def __init__(self, text: str):
        super().__init__(text)
        self.full = text

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, max(10, self.width())))


def search_field(placeholder: str) -> QLineEdit:
    edit = QLineEdit()
    edit.setPlaceholderText(tt(placeholder))
    edit.setStyleSheet(FIELD_STYLE)
    edit.setMinimumHeight(36)
    edit.setClearButtonEnabled(True)
    edit.addAction(QAction(icons.icon("search", theme.LABEL, 16), "", edit), QLineEdit.ActionPosition.LeadingPosition)
    from sprigcast.app import a11y

    return a11y.name_field(edit)


class PillGrid(QScrollArea):
    """Pills in two columns, filtered by a search field; scrolls past ROWS_SHOWN rows."""

    def __init__(self, exclusive: bool):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; }" + theme.SCROLL_BARS)
        holder = QWidget()
        holder.setObjectName("pickGrid")
        holder.setStyleSheet("#pickGrid { background: transparent; }")
        self.grid = QGridLayout(holder)
        self.grid.setContentsMargins(0, 0, 10, 0)
        self.grid.setHorizontalSpacing(9)
        self.grid.setVerticalSpacing(9)
        self.setWidget(holder)
        self.group = QButtonGroup(self)
        self.group.setExclusive(exclusive)
        self.pills: list[QPushButton] = []

    def add(self, text: str, icon: str | None, picked: bool = False) -> QPushButton:
        pill = pick_pill(text, icon)
        pill.setChecked(picked)
        self.group.addButton(pill, len(self.pills))
        self.pills.append(pill)
        self._lay_out(self.pills)
        return pill

    def _lay_out(self, shown: list[QPushButton]) -> None:
        for pill in self.pills:
            self.grid.removeWidget(pill)
            pill.setVisible(pill in shown)
        for at, pill in enumerate(shown):
            self.grid.addWidget(pill, at // 2, at % 2)
        rows = max(1, min(ROWS_SHOWN, (len(shown) + 1) // 2))
        self.setFixedHeight(rows * PILL_H + (rows - 1) * 9 + 2)

    def filter(self, text: str) -> None:
        words = text.strip().lower()
        self._lay_out([p for p in self.pills if words in p.name.lower()])


class DevicePicker(CardDialog):
    """Audio Input or Audio Output: one of the mics (or outputs) this computer has. picked() is its index."""

    def __init__(self, kind: str, labels: list[str], current: int = 0, primary: str = "Save",
                 parent: QWidget | None = None):
        output = kind == "audio_output"
        super().__init__("Audio Output" if output else "Audio Input", parent, width=WIDTH + 40)
        icon = "speaker" if output else "mic"
        self.add_close(icon, theme.ACCENT)
        self.search = search_field("Find an output" if output else "Find an input")
        self.body.addWidget(self.search)
        self.list = PillGrid(exclusive=True)
        for at, label in enumerate(labels):
            self.list.add(label, icon, at == current)
        self.search.textChanged.connect(self.list.filter)
        self.body.addWidget(self.list)
        self.ok = self.add_buttons(tr(primary))
        self.ok.setEnabled(self.picked() >= 0)
        self.list.group.idToggled.connect(lambda *_: self.ok.setEnabled(self.picked() >= 0))
        self.search.setFocus()

    def picked(self) -> int:
        return self.list.group.checkedId()


def ask_device(parent: QWidget | None, kind: str, labels: list[str], current: int = 0,
               primary: str = "Save") -> int | None:
    """The picked index, or None on Cancel."""
    from sprigcast.app.modal import modal

    dialog = DevicePicker(kind, labels, current, primary, parent)
    return dialog.picked() if modal(dialog) else None


class AppSoundPicker(CardDialog):
    """An app sound's apps (mockup 44, Audio Output): Apps (its usual ones, the game in front, apps open now) or
    Outputs (one whole output). changes() is what Save hands to the main window's _set_app_sound."""

    def __init__(self, usual_label: str, usual_ok: bool, usual: bool, game: bool, apps: list[tuple[str, str]],
                 picked: list[str], outputs: list[tuple[str, str]], device: str, parent: QWidget | None = None):
        from sprigcast.app.live_stage import Switch

        super().__init__("Audio Output", parent, width=WIDTH + 40)
        self.add_close("speaker", theme.ACCENT)
        self._game_start = game

        # Apps | Outputs, as the mockup's two halves
        tabs = QWidget()
        tabs.setObjectName("pickTabs")
        tabs.setStyleSheet(
            f"#pickTabs {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE}; border-radius: 17px; }}"
            f"QPushButton {{ background: transparent; border: none; border-radius: 13px; color: {theme.LABEL};"
            " font-weight: 700; min-height: 26px; max-height: 26px; }"
            + theme.pick_checked("QPushButton"))  # the brand's silver pick (user 2026-12-10)
        row = QHBoxLayout(tabs)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(4)
        self.apps_tab = QPushButton(tt("Apps"))
        self.outputs_tab = QPushButton(tt("Outputs"))
        sides = QButtonGroup(self)
        for tab in (self.apps_tab, self.outputs_tab):
            tab.setCheckable(True)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            sides.addButton(tab)
            row.addWidget(tab, 1)
        self.body.addWidget(tabs)

        # Apps
        self.apps_page = QWidget()
        self.apps_page.setObjectName("appsPage")
        self.apps_page.setStyleSheet("#appsPage { background: transparent; }")
        page = QVBoxLayout(self.apps_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        self.usual = Switch()
        self.usual.setChecked(usual)
        self.usual.setEnabled(usual_ok)
        self.game = Switch()
        self.game.setChecked(game)
        for text, switch in ((usual_label, self.usual), (tt("The full-screen game in front"), self.game)):
            line = QHBoxLayout()
            words = QLabel(text)
            words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
            switch.setAccessibleName(text)
            line.addWidget(words, 1)
            line.addWidget(switch)
            page.addLayout(line)
        self.app_search = search_field("Find an app")
        page.addWidget(self.app_search)
        self.apps = PillGrid(exclusive=False)
        lower = {a.lower() for a in picked}
        for name, label in apps:
            pill = self.apps.add(label, "monitor", name.lower() in lower)
            pill.app = name
        self.app_search.textChanged.connect(self.apps.filter)
        page.addWidget(self.apps)
        if not apps:
            none = QLabel(tt("Open the app, then come back here"))
            none.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
            page.addWidget(none)
        # The usual apps and picked ones are either-or: picking one turns Usual off, Usual on clears the picks
        self.usual.toggled.connect(lambda on: on and [p.setChecked(False) for p in self.apps.pills])
        self.apps.group.buttonToggled.connect(lambda _p, on: on and self.usual.setChecked(False))
        self.body.addWidget(self.apps_page)

        # Outputs
        self.outputs = PillGrid(exclusive=True)
        for name, label in outputs:
            pill = self.outputs.add(label, "speaker", name == device)
            pill.device = name
        self.body.addWidget(self.outputs)
        if not outputs:
            self.outputs_tab.setEnabled(False)

        self.apps_tab.toggled.connect(self._side)
        (self.outputs_tab if device and outputs else self.apps_tab).setChecked(True)
        self._side()
        self.ok = self.add_buttons(tr("Save"))

    def _side(self, *_args) -> None:
        apps = self.apps_tab.isChecked()
        self.apps_page.setVisible(apps)
        self.outputs.setVisible(not apps)

    def changes(self) -> dict:
        """For _set_app_sound: one output, or the apps (none: its usual ones) and whether it follows the game."""
        if self.outputs_tab.isChecked():
            pill = self.outputs.group.checkedButton()
            return {"device": pill.device} if pill is not None else {}
        out: dict = {"apps": [] if self.usual.isChecked() else [p.app for p in self.apps.pills if p.isChecked()]}
        if self.game.isChecked() != self._game_start:
            out["auto_game"] = self.game.isChecked()
        return out


class BloomsPicker(CardDialog):
    """Blooms (mockup 44): which blooms a sound plays in. Every Bloom, or the ones picked under Plays In; picked()
    is their ids (none: every bloom). What it does is unchanged: the sound is heard only while one of them is on
    air (sound per bloom)."""

    def __init__(self, blooms: list[tuple[str, str]], picked: list[str], every_word: str = "Every bloom",
                 parent: QWidget | None = None):
        from sprigcast.app.card import section
        from sprigcast.app.live_stage import Switch

        super().__init__("Blooms", parent, width=WIDTH + 40)
        self.add_close()
        self.every = Switch()
        self.every.setChecked(not picked)
        self.every.setAccessibleName(tt(every_word))
        line = QHBoxLayout()
        words = QLabel(tt(every_word))
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        line.addWidget(words, 1)
        line.addWidget(self.every)
        self.body.addLayout(line)
        frame, box = section(tt("Plays in"), 12)
        self.list = PillGrid(exclusive=False)
        for bloom_id, name in blooms:
            pill = self.list.add(name, None, bloom_id in picked)
            pill.bloom = bloom_id
        box.addWidget(self.list)
        self.body.addWidget(frame)
        # Every Bloom and picked blooms are either-or, as the menu's ticks were
        self.every.toggled.connect(lambda on: on and [p.setChecked(False) for p in self.list.pills])
        self.list.group.buttonToggled.connect(lambda _p, on: self.every.setChecked(
            not any(p.isChecked() for p in self.list.pills)))
        self.ok = self.add_buttons(tr("Save"))

    def picked(self) -> list[str]:
        return [] if self.every.isChecked() else [p.bloom for p in self.list.pills if p.isChecked()]
