"""Screen capture's and window capture's settings cards, laid out like game capture's.

    Screen capture                       Window capture
    Screen   [ Monitor 1: 1920x1080 ▾ ]  Window         [ 🌐 Firefox          ▾ ]
    Mouse pointer                  (●)   Find it again  [ Same app            ▾ ]
    Show SprigCast                 ( )   Mouse pointer                          (●)
                                         Show SprigCast                         ( )
                                         Window sound                           ( )

"Find it again" is how a window is looked up when it opens again: Same app (the default) takes another
window of the same app when the title changed, like a browser on a new tab; Exact title waits for that title.

"Show SprigCast" (off by default) is for recording SprigCast itself: on a screen capture it lets SprigCast's windows
through even with Settings › App › Your Data → Hide SprigCast from screen capture on; on a window capture it also
lists SprigCast's own windows. Off, a screen capture of the screen SprigCast is on doesn't show itself in itself
when that Privacy setting is on.

"Menus and pop-ups" (on by default) shows while one of SprigCast's own windows is picked: its menus, Settings and
other pop-ups are windows of their own, so a window capture alone never shows them. On, the screen is captured, cut
to where the window is (sources/capture.py), so whatever opens over it shows too.

The window list (app/window_list.py) names each window by its app and shows its title under it, with a search box
when it's long.
"""

from __future__ import annotations

import sys

from typing import Any, Callable

from PySide6.QtCore import QFileInfo, QSize, Qt
from PySide6.QtWidgets import QComboBox, QFileIconProvider, QHBoxLayout, QSizePolicy, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, field_label
from sprigcast.app.game_dialog import _row
from sprigcast.app.window_list import WindowCombo, add_window
from sprigcast.core.lang import tr, tt

MATCHES = (("Exact title", "title"), ("Same app", "app"))  # A to Z


def _combo(box: QComboBox) -> QComboBox:
    from sprigcast.app.starter import BOX_HEIGHT, combo_style

    box.setStyleSheet(combo_style())
    box.setFixedHeight(BOX_HEIGHT)
    # As wide as the card, not as the longest item: a long window title cut the pop-up off (PC 2026-11-25).
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(12)
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    box.view().setTextElideMode(Qt.TextElideMode.ElideMiddle)
    box.setIconSize(QSize(18, 18))
    box.setCursor(Qt.CursorShape.PointingHandCursor)
    box.setMaxVisibleItems(14)
    return box


class DisplayCaptureDialog(CardDialog):
    """monitors: win32_enum.MonitorInfo list."""

    def __init__(self, settings: dict[str, Any], monitors: list, parent: QWidget | None = None, grab=None):
        """grab: the Preview card's pictures (app/source_preview.py DraftGrab), None for no preview."""
        super().__init__("Screen", parent, width=600)
        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        shell = LeafShell(self, "display_capture")  # (0.8 flat, Petal set 11) the one leaf shape
        from sprigcast.app.icons import icon
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.pick_rows import ComboRows

        self.monitors = list(monitors)
        # (not .screen: that hid QWidget.screen(), and pop-up code calling it failed on Windows)
        self.screens = _combo(QComboBox())
        current = int(settings.get("monitor", 1))
        screen_icon = icon("monitor", theme.TEXT, 16)
        sizes: dict[int, str] = {}
        for m in self.monitors:
            self.screens.addItem(screen_icon, tr(m.label), m.index)
            sizes[m.index] = f"{m.width}×{m.height}"
        if current not in [m.index for m in self.monitors]:
            self.screens.addItem(screen_icon, tr("Monitor {current}", current=current), current)  # unplugged now: kept
            sizes[current] = tr("Not plugged in")
        self.screens.setCurrentIndex(max(0, self.screens.findData(current)))
        self.screens.setAccessibleName(tr("Screen"))
        # (mockup 46) each screen as a tile, two side by side: its number, and its size under it
        self.screen_tiles = ComboRows(self.screens, lambda i: (tr("Monitor {current}", current=self.screens.itemData(i)),
                                                              sizes.get(self.screens.itemData(i), "")), columns=2)
        tiles = shell.note(self.screen_tiles)  # the screens first, edge to edge in the rows
        tiles.layout().addWidget(self.screens)  # (hidden: the tiles stand for it)
        tiles.layout().setContentsMargins(14, 10, 14, 10)
        self.cursor = Switch()
        self.cursor.setChecked(bool(settings.get("cursor", True)))
        self.cursor.setAccessibleName(tr("Mouse pointer"))
        shell.row(tt("Mouse pointer"), self.cursor)
        self.show_own = Switch()
        self.show_own.setChecked(bool(settings.get("sprigcast", False)))
        self.show_own.setAccessibleName(tr("Show SprigCast"))
        more = []
        if sys.platform == "win32":  # only Windows can keep SprigCast out of a screen capture (Privacy)
            shell.more_row(tt("Show SprigCast"), self.show_own)
            more.append("Show SprigCast")
        else:
            self.show_own.hide()
        shell.name(leaf_name() or tt("Screen"))
        shell.finish(more)
        self.ok = self.add_buttons(tr("Save"))
        self.foot_edge(16)
        from sprigcast.app.source_preview import add_preview

        shell.preview(add_preview(self, grab, lambda: {**settings, **self.values()}))

    def values(self) -> dict[str, Any]:
        return {"monitor": int(self.screens.currentData() or 1), "cursor": self.cursor.isChecked(),
                "sprigcast": self.show_own.isChecked()}

    def monitor(self):
        """The picked MonitorInfo, or None when it isn't plugged in."""
        index = self.values()["monitor"]
        return next((m for m in self.monitors if m.index == index), None)


# Windows' own helpers that have a titled window; never the first pick for a new window capture (tester row 77:
# "Windows host process (Rundll32)" came first in the A to Z list and was picked).
SYSTEM_WINDOWS = frozenset({"lockapp.exe", "rundll32.exe", "searchhost.exe", "shellexperiencehost.exe",
                            "startmenuexperiencehost.exe", "textinputhost.exe"})


def first_pick(windows: list) -> tuple[str, str]:
    """(title, process) for a new window capture: the window used last (the list comes front to back) that is
    an app's and not one of Windows' helpers; ("", "") when there is none."""
    for w in windows:
        if w.process.lower() not in SYSTEM_WINDOWS:
            return w.title, w.process
    return "", ""


class WindowCaptureDialog(CardDialog):
    """windows: win32_enum.WindowInfo list; has_sound: the capture brings its own sound now.
    list_windows: called again whenever the drop-down opens (None keeps the first list); list_own: the same with
    SprigCast's own windows too, used while Show SprigCast is on."""

    def __init__(self, settings: dict[str, Any], windows: list, has_sound: bool, parent: QWidget | None = None,
                 list_windows: Callable[[], list] | None = None, list_own: Callable[[], list] | None = None,
                 grab=None):
        super().__init__("Window", parent, width=600)
        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        shell = LeafShell(self, "window_capture")  # (0.8 flat, Petal set 11) the one leaf shape
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.pick_rows import ComboRows, ComboSegments
        from sprigcast.app.window_list import APP_ROLE, DETAIL_ROLE, label

        self._list_windows = list_windows
        self._list_own = list_own
        self.show_own = Switch()
        self.show_own.setChecked(bool(settings.get("sprigcast", False)))
        self._icons = QFileIconProvider()
        self.window = _combo(WindowCombo(self._reload))
        self.window.setAccessibleName(tr("Window"))
        if self.show_own.isChecked() and list_own is not None:
            windows = list_own()  # SprigCast's own windows too
        self._fill(list(windows), (str(settings.get("title", "")), str(settings.get("process", ""))))
        # (mockup 46) the windows as rows under Find a window, the app and its title, the program under them;
        # clicking into Find reads the open windows again, as opening the drop-down did
        box = self.window
        self.window_rows = ComboRows(
            box, lambda i: (label(box.itemData(i, APP_ROLE) or "", box.itemData(i, DETAIL_ROLE) or ""),
                            str((box.itemData(i) or ("", ""))[1])),
            find="Find a window", visible=3, on_look=self._reload)
        rows = shell.note(self.window_rows)  # Find a window and its rows, edge to edge
        rows.layout().addWidget(self.window)  # (hidden: the rows stand for it)

        self.match = _combo(QComboBox())
        for name, key in MATCHES:
            self.match.addItem(tr(name), key)
        self.match.setCurrentIndex(max(0, self.match.findData(str(settings.get("match", "app")))))
        self.match.setAccessibleName(tr("Find it again"))
        rows.layout().addWidget(self.match)

        self.cursor = Switch()
        self.cursor.setChecked(bool(settings.get("cursor", True)))
        self.cursor.setAccessibleName(tr("Mouse pointer"))
        self.sound = Switch()
        self.sound.setChecked(has_sound)
        self.sound.setAccessibleName(tr("Window sound"))
        shell.row(tt("Window sound"), self.sound)
        shell.row(tt("Mouse pointer"), self.cursor)
        shell.more_row(tt("Find it again"), ComboSegments(self.match))  # (mockup 46) Exact Title | Same App
        self.show_own.setAccessibleName(tr("Show SprigCast"))
        self.show_own.toggled.connect(lambda *_: self._reload())  # SprigCast's windows join or leave the list
        self.popups = Switch()
        self.popups.setChecked(bool(settings.get("popups", True)))
        self.popups.setAccessibleName(tr("Menus and pop-ups"))
        self.popups_row = shell.more_row(tt("Menus and pop-ups"), self.popups)
        shell.more_row(tt("Show SprigCast"), self.show_own)
        self.window.currentIndexChanged.connect(lambda *_: self._show_popups_row())
        self.show_own.toggled.connect(lambda *_: self._show_popups_row())
        shell.name(leaf_name() or tt("Window"))
        shell.finish(["Find It Again", "Show SprigCast"])
        self.ok = self.add_buttons(tr("Save"))
        self.foot_edge(16)
        self.ok.setEnabled(self.window.count() > 0)
        self._show_popups_row()
        from sprigcast.app.source_preview import add_preview

        shell.preview(add_preview(self, grab, lambda: {**settings, **self.values()[0]} if self.window.count() else None))

    def picked_own(self) -> bool:
        """The picked window is one of SprigCast's own."""
        data = self.window.currentData()
        if not data:
            return False
        return tuple(data) in self._own or str(data[1]).lower() == "sprigcast.exe"

    def _show_popups_row(self) -> None:
        if hasattr(self, "popups_row"):
            self.popups_row.setVisible(self.show_own.isChecked() and self.picked_own())

    def _icon(self, w):
        from sprigcast.app.icons import icon

        path = getattr(w, "path", "")
        return self._icons.icon(QFileInfo(path)) if path else icon("panel", theme.MUTED)

    def _fill(self, windows: list, pick: tuple[str, str]) -> None:
        """The open windows A to Z (plus the saved one when it isn't open). pick: (title, process) to select."""
        import os

        from sprigcast.app.icons import icon
        from sprigcast.app.names import window_app, window_detail, window_name

        title, process = pick
        if not title and not process:
            title, process = first_pick(windows)
        self.windows = sorted(windows, key=lambda w: (window_app(w.title, w.process, getattr(w, "app", "")).lower(),
                                                      w.title.lower()))
        self._own = {(w.title, w.process) for w in self.windows if getattr(w, "pid", 0) == os.getpid()}
        box = self.window
        box.blockSignals(True)
        box.clear()
        for w in self.windows:
            app = window_app(w.title, w.process, getattr(w, "app", ""))
            add_window(box, self._icon(w), app, window_detail(w.title, app, w.process), (w.title, w.process))
        if (title or process) and not any(
                (process and w.process.lower() == process.lower()) or (not process and w.title == title)
                for w in self.windows):
            app = window_name(title, process)
            add_window(box, icon("panel", theme.MUTED), app, window_detail(title, app, process),
                       (title, process))  # closed now
        at = 0
        for i in range(box.count()):
            t, p = box.itemData(i)
            if (process and p.lower() == process.lower() and t == title) or (not process and t == title):
                at = i
                break
            if process and p.lower() == process.lower():
                at = i  # same app, another title: keep looking for the exact one
        box.setCurrentIndex(at)
        box.blockSignals(False)
        if hasattr(self, "ok"):
            self.ok.setEnabled(box.count() > 0)
        self._show_popups_row()

    def _reload(self) -> None:
        lister = self._list_own if self.show_own.isChecked() and self._list_own is not None else self._list_windows
        if lister is None:
            return
        self._fill(list(lister()), self.window.currentData() or ("", ""))

    def values(self) -> tuple[dict[str, Any], bool]:
        """(settings changes, window sound on)."""
        title, process = self.window.currentData() or ("", "")
        out = {"title": title, "process": process, "match": str(self.match.currentData() or "app"),
               "cursor": self.cursor.isChecked(), "sprigcast": self.show_own.isChecked()}
        if self.show_own.isChecked() and self.picked_own():
            out["popups"] = self.popups.isChecked()
        return out, self.sound.isChecked()
