"""Panels: SprigCast's calmer take on docks.

Nothing floats or snaps around. Each screen has one fixed place for extra panels: a rounded card at
the bottom of Live's right column and of Build's left rail. Panels that share it get pill tabs
(Chat | Activity | Transitions). Any panel can pop out (↗) to its own window, say on a second
monitor, and goes back to its card when that window closes. Live and Build each remember which
panels they show, so chat can sit on Live while Build stays clear.

    ┌ Chat  Activity      ↗  × ┐
    │                          │
    │   (the panel's page)     │
    └──────────────────────────┘
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QSettings, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.core.lang import tr, tt

SETTINGS_KEY = "panels/state"
MODES = ("live", "build")
WHERE = {"live": "Live: right column", "build": "Build: left rail"}

TAB_STYLE = (
    f"QPushButton {{ background: transparent; color: {theme.SEG_TEXT}; border: 1px solid transparent;"
    f" border-radius: 12px; padding: 5px 12px; font-weight: 700; }}"
    f"QPushButton:hover {{ color: {theme.TEXT}; }}"
    # (user 2026-12-04) the same silver pick as Live | Build
    + theme.pick_checked("QPushButton")
)
TIGHT_TAB = "QPushButton { padding: 5px 8px; }"


PANEL_ICONS = {"chat": "chat", "activity": "star", "transitions": "fade"}  # a panel's line icon in the + menu


@dataclass
class Panel:
    key: str
    title: str
    widget: QWidget
    modes: tuple[str, ...] = MODES
    on_show: Callable[[], None] | None = None  # e.g. load a web page the first time it's seen


@dataclass
class State:
    shown: dict[str, list[str]] = field(default_factory=lambda: {m: [] for m in MODES})
    active: dict[str, str] = field(default_factory=dict)
    popped: list[str] = field(default_factory=list)

    @classmethod
    def load(cls) -> "State":
        try:
            raw = json.loads(str(QSettings().value(SETTINGS_KEY, "") or "{}"))
        except ValueError:
            raw = {}
        state = cls()
        for mode in MODES:
            state.shown[mode] = [str(k) for k in raw.get("shown", {}).get(mode, [])]
        state.active = {str(m): str(k) for m, k in raw.get("active", {}).items()}
        state.popped = [str(k) for k in raw.get("popped", [])]
        return state

    def save(self) -> None:
        QSettings().setValue(SETTINGS_KEY, json.dumps(
            {"shown": self.shown, "active": self.active, "popped": self.popped}))


class PanelCard(QFrame):
    """The fixed place on one screen: pill tabs, ↗ and ×, and the chosen panel below."""

    def __init__(self, manager: "Panels", mode: str):
        super().__init__()
        self.manager, self.mode = manager, mode
        self.setObjectName("panelCard")
        # (0.8 flat layout, user OK 12-23) a flat pane: its tabs on the tinted title bar with a line under it (paintEvent)
        self.setStyleSheet(theme.flat_pane("panelCard"))
        root = self.root_box = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 12)
        root.setSpacing(16)
        top = self.top_row = QHBoxLayout()
        top.setSpacing(6)
        self.tight = False
        # Version 1: the tabs share one dark pill that fills the row, with + at its end (the panels this screen
        # can show, ticked when shown: what the Panels menu had), then ↗ and × as round buttons.
        pill = self.tab_pill = QFrame()
        pill.setObjectName("panelTabs")
        pill.setStyleSheet(f"#panelTabs {{ background: {theme.CHROME}; border: 1px solid {theme.CARD_EDGE};"
                           f" border-radius: 16px; }}")
        pill_row = QHBoxLayout(pill)
        pill_row.setContentsMargins(3, 3, 3, 3)
        pill_row.setSpacing(2)
        self.tabs = QHBoxLayout()
        self.tabs.setSpacing(2)
        pill_row.addLayout(self.tabs, 1)
        self.add = QPushButton("+")
        self.add.setToolTip(tr("Panels to show here"))
        self.add.setAccessibleName(tr("Add a panel"))
        self.add.setStyleSheet(TAB_STYLE + "QPushButton { padding: 5px 10px; font-size: 15px; }")
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.clicked.connect(self._open_add)
        pill_row.addWidget(self.add)
        top.addWidget(pill, 1)
        self.pop = QPushButton()
        self.pop.setToolTip(tr("Pop out to its own window"))
        self.pop.setAccessibleName(tr("Pop out"))
        # (user 2026-12-04) the pearl pop-out of Build's canvas, a dark arrow
        self.pop.setIcon(icons.icon("pop-out", theme.PEARL_INK, 15))
        self.pop.setIconSize(QSize(15, 15))
        self.pop.setStyleSheet(theme.pearl_mute_disc(30))
        self.pop.setFixedSize(30, 30)  # round, the same size as the × beside it
        self.pop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button = theme.make_cross(QPushButton(), 30)
        self.close_button.setToolTip(tr("Hide this panel (Panels menu brings it back)"))
        for button in (self.pop, self.close_button):
            top.addWidget(button)
        self.pop.clicked.connect(lambda: self.current and manager.pop_out(self.current))
        self.close_button.clicked.connect(lambda: self.current and manager.set_shown(self.current, False, mode))
        root.addLayout(top)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        root.addWidget(self.stack, 1)
        self.setMinimumHeight(240)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        self.current: str | None = None
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        """(0.8) the tinted bar behind the tabs, with the line under it; plain fills only."""
        super().paintEvent(event)
        under = self.top_row.geometry().bottom() + 8
        if under <= 8:
            return
        from PySide6.QtGui import QColor, QPainter

        p = QPainter(self)
        p.fillRect(0, 0, self.width(), under, QColor(theme.PANE_TITLE))
        p.fillRect(0, under, self.width(), 1, QColor(theme.PANE_LINE))
        p.end()

    def set_tight(self, tight: bool) -> None:
        """A narrow column (Live on a 1024 wide screen): less edge and tab padding, so every tab name stays whole."""
        if tight == self.tight:
            return
        self.tight = tight
        edge = 8 if tight else 12
        self.root_box.setContentsMargins(edge, 8, edge, 12 if not tight else 8)
        self.top_row.setSpacing(4 if tight else 6)
        self.add.setStyleSheet(TAB_STYLE + f"QPushButton {{ padding: 5px {6 if tight else 10}px; font-size: 15px; }}")
        for button in self.buttons.values():
            button.setStyleSheet(TAB_STYLE + (TIGHT_TAB if tight else ""))
            button.setMinimumWidth(0)
            button.setMinimumWidth(button.sizeHint().width())

    def _open_add(self) -> None:

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        self.manager.fill_menu(menu, self.manager.menu_extras())
        try:
            menu.exec(self.add.mapToGlobal(self.add.rect().bottomLeft()))
        finally:
            menu.deleteLater()

    def show_panels(self, panels: list[Panel], active: str | None) -> None:
        for button in self.buttons.values():
            self.group.removeButton(button)
            self.tabs.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons.clear()
        while self.stack.count():
            widget = self.stack.widget(0)
            self.stack.removeWidget(widget)
            self.manager.shelve(widget)
        for panel in panels:
            button = QPushButton(tt(panel.title))
            button.setCheckable(True)
            button.setStyleSheet(TAB_STYLE + (TIGHT_TAB if self.tight else ""))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)  # tabs share the pill
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=panel.key: self.manager.select(k, self.mode))
            self.group.addButton(button)
            self.tabs.addWidget(button)
            self.buttons[panel.key] = button
            button.setMinimumWidth(button.sizeHint().width())  # a tab's name is never cut ("Cha", ":tivi")
            self.stack.addWidget(panel.widget)
            panel.widget.show()
        # (Petal, user OK 2026-12-29) beside Chat the + is Add a Page Tab in Chat's own menu; Panels lists the rest
        self.add.setVisible("chat" not in self.buttons)
        self.current = None
        self.setVisible(bool(panels))
        if panels:
            keys = [p.key for p in panels]
            self.choose(active if active in keys else keys[0])

    def choose(self, key: str) -> None:
        panel = self.manager.panels.get(key)
        if panel is None or key not in self.buttons:
            return
        self.current = key
        self.buttons[key].setChecked(True)
        self.stack.setCurrentWidget(panel.widget)
        for i in range(self.stack.count()):  # the tabs behind stay hidden (fill shows each one it shelves back)
            self.stack.widget(i).setVisible(self.stack.widget(i) is panel.widget)
        if panel.on_show is not None and self.isVisible():
            panel.on_show()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        if self.current is not None:
            panel = self.manager.panels.get(self.current)
            if panel is not None and panel.on_show is not None:
                panel.on_show()


class PanelWindow(QWidget):
    """A popped-out panel in its own window. Closing it puts the panel back in its card."""

    def __init__(self, manager: "Panels", panel: Panel):
        super().__init__(None, Qt.WindowType.Window)
        self.manager, self.key = manager, panel.key
        self.setWindowTitle(tt("{title} · SprigCast", title=panel.title))
        self.setObjectName("panelWindow")
        self.setStyleSheet(f"#panelWindow {{ background: {theme.BG}; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(panel.widget)
        panel.widget.show()
        geometry = QSettings().value(f"panels/window/{panel.key}")
        if geometry is None or not self.restoreGeometry(geometry):
            self.resize(380, 620)
        self._closing_quietly = False

    def take_back(self) -> None:
        """Close without docking back (the manager is moving the panel itself)."""
        self._closing_quietly = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        QSettings().setValue(f"panels/window/{self.key}", self.saveGeometry())
        super().closeEvent(event)
        if not self._closing_quietly:
            self.manager.dock_back(self.key)


class Panels(QObject):
    """Every panel, where each one shows, and the cards that show them."""

    changed = Signal()
    released = Signal(str)  # a held panel asked for by hand (menu, Show Chat): the window lets it stay

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.panels: dict[str, Panel] = {}
        self.cards: dict[str, PanelCard] = {m: PanelCard(self, m) for m in MODES}
        self.windows: dict[str, PanelWindow] = {}
        self._starts_in: dict[str, tuple[str, ...]] = {}  # panel -> the screens it starts shown on (add's shown_in)
        # Panels held off screen for now, keeping their place (Chat with no place that has chat: user 2026-12-04
        # "when the user is not using a platform with no chat ... it disappears and the canvas takes up that area")
        self.held: set[str] = set()
        self.state = State.load()
        self.mode = "build"
        self._shelf = QWidget(parent)  # panels not on screen wait here, hidden
        self._shelf.hide()
        self.menu_extras: Callable[[], list] = lambda: []  # Web panels… and Reset panels (the window sets it)

    # Panels ---------------------------------------------------------------------------

    def add(self, panel: Panel, shown_in: tuple[str, ...] = ()) -> None:
        """Register a panel. `shown_in`: screens to show it on the first time it's ever added."""
        new = panel.key not in self.panels and not any(panel.key in keys for keys in self.state.shown.values())
        self.panels[panel.key] = panel
        self._starts_in[panel.key] = tuple(m for m in shown_in if m in panel.modes)  # where Reset puts it back
        self.shelve(panel.widget)
        if new:
            for mode in shown_in:
                if mode in panel.modes and panel.key not in self.state.shown[mode]:
                    self.state.shown[mode].append(panel.key)
            self.state.save()
        self.refresh()

    def remove(self, key: str) -> None:
        panel = self.panels.pop(key, None)
        if key in self.windows:
            self._close_window(key)
        for keys in self.state.shown.values():
            if key in keys:
                keys.remove(key)
        if key in self.state.popped:
            self.state.popped.remove(key)
        self.state.save()
        self.refresh()
        if panel is not None:
            panel.widget.deleteLater()

    def shelve(self, widget: QWidget) -> None:
        widget.hide()
        widget.setParent(self._shelf)

    # Where they show ---------------------------------------------------------------------

    def is_shown(self, key: str, mode: str | None = None) -> bool:
        return key in self.state.shown.get(mode or self.mode, [])

    def is_popped(self, key: str) -> bool:
        return key in self.windows

    def hold(self, key: str, held: bool) -> None:
        """Keep a panel off its card for now (its shown/active state stays), or let it back."""
        if (key in self.held) == held:
            return
        (self.held.add if held else self.held.discard)(key)
        self.refresh()

    def on_screen(self, key: str, mode: str | None = None) -> bool:
        """In its card on this screen right now, or popped out."""
        return key in self.windows or (self.is_shown(key, mode) and key not in self.held)

    def has_panels(self, mode: str) -> bool:
        """Anything showing in this screen's card (the Live screen gives its column to the canvas when not)."""
        return any(k in self.panels and k not in self.windows and k not in self.state.popped and k not in self.held
                   and mode in self.panels[k].modes for k in self.state.shown[mode])

    def set_shown(self, key: str, shown: bool, mode: str | None = None) -> None:
        mode = mode or self.mode
        if shown and key in self.held:  # asked for by hand: it stays, whatever held it
            self.held.discard(key)
            self.released.emit(key)
        keys = self.state.shown[mode]
        if shown and key not in keys:
            keys.append(key)
            self.state.active[mode] = key
        elif not shown and key in keys:
            keys.remove(key)
        self.state.save()
        self.refresh()

    def select(self, key: str, mode: str | None = None) -> None:
        mode = mode or self.mode
        self.state.active[mode] = key
        self.state.save()
        self.cards[mode].choose(key)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.refresh()

    def pop_out(self, key: str) -> None:
        panel = self.panels.get(key)
        if panel is None or key in self.windows:
            return
        if key not in self.state.popped:
            self.state.popped.append(key)
            self.state.save()
        self.refresh()  # take it out of its card first
        window = PanelWindow(self, panel)
        self.windows[key] = window
        window.show()
        if panel.on_show is not None:
            panel.on_show()
        self.changed.emit()

    def dock_back(self, key: str) -> None:
        window = self.windows.pop(key, None)
        if window is not None:
            window.deleteLater()
        if key in self.state.popped:
            self.state.popped.remove(key)
            self.state.save()
        panel = self.panels.get(key)
        if panel is not None:
            self.shelve(panel.widget)
        self.refresh()

    def reset(self) -> None:
        """Every panel back where it starts: pop-outs closed, and those that start shown (Chat on Live) shown again.
        A plain empty state hid Chat for good after Reset panels (user, V1, 2026-12-04)."""
        for key in list(self.windows):
            self._close_window(key)
        self.state = State()
        for key, modes in self._starts_in.items():
            if key in self.panels:
                for mode in modes:
                    self.state.shown[mode].append(key)
        self.state.save()
        for panel in self.panels.values():
            self.shelve(panel.widget)
        self.refresh()

    def restore_popped(self) -> None:
        """Open the windows that were popped out when SprigCast last closed."""
        for key in list(self.state.popped):
            if key in self.panels and key not in self.windows:
                self.state.popped.remove(key)
                self.pop_out(key)

    def close_windows(self) -> None:
        """On quit: close pop-outs but remember them for next time."""
        for key in list(self.windows):
            self._close_window(key)

    def refresh(self) -> None:
        for mode, card in self.cards.items():
            if mode != self.mode:
                card.show_panels([], None)
                continue
            panels = [self.panels[k] for k in self.state.shown[mode]
                      if k in self.panels and k not in self.windows and k not in self.state.popped
                      and k not in self.held and mode in self.panels[k].modes]
            card.show_panels(panels, self.state.active.get(mode))
        self.changed.emit()

    # The Panels menu ---------------------------------------------------------------------

    def fill_menu(self, menu, extra_actions=(), after_panels=()) -> None:
        """This screen's panels (a tick on the ones showing), then after_panels, then extra_actions.
        Pop out is each panel's own ↗ button. Rebuilt only when the list or a tick changes (menu_refresh)."""
        from sprigcast.app.menu_refresh import refresh

        offered = [p for p in self.panels.values() if self.mode in p.modes]
        key = (tuple((p.key, p.title, self.on_screen(p.key), self.is_popped(p.key)) for p in offered),
               tuple(id(a) for a in (*after_panels, *extra_actions)))
        refresh(menu, key, lambda: self._build_menu(menu, offered, extra_actions, after_panels))

    def _build_menu(self, menu, offered, extra_actions, after_panels) -> None:
        from sprigcast.app.menu_look import TICKED, V1Menu, line_icon

        menu.clear()
        v1 = isinstance(menu, V1Menu)
        for panel in offered:
            on = self.on_screen(panel.key)
            action = menu.addAction(tt(panel.title) + (tr("  (popped out)") if self.is_popped(panel.key) else ""))
            if v1:  # (Dew, V1 build 9) its line icon, and V1's green ✓ drawn at the right, not a plain ✓ character
                action.setIcon(line_icon(PANEL_ICONS.get(panel.key, "window")))
                action.setProperty(TICKED, on)  # drawn ✓, not setCheckable: top menus keep no tick column
            else:
                theme.ticked(action, on)
            action.triggered.connect(lambda _=False, k=panel.key, on=on: self._menu_toggle(k, not on))
        for action in after_panels:
            menu.addAction(action)
        menu.addSeparator()
        for action in extra_actions:
            menu.addAction(action)

    def _menu_toggle(self, key: str, on: bool) -> None:
        if not on and key in self.windows:
            self._close_window(key)
            if key in self.state.popped:
                self.state.popped.remove(key)
            self.shelve(self.panels[key].widget)
        self.set_shown(key, on)

    def _close_window(self, key: str) -> None:
        window = self.windows.pop(key)
        window.take_back()
        window.deleteLater()

