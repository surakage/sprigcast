"""Game capture's settings: one drop-down for what to show, then the game's sound and pointer.

    Game Capture
    What to Capture [ ✦ Auto: Any Full-Screen Game     ▾ ]
                  a line on what the pick does
                ✦ Auto: Any Full-Screen Game
                ⌨ Game in Front, on a Hotkey
                ───────────────
                🎮 Elden Ring          (open now, with its icon)
                🌐 Firefox
    Game sound                                    (●)
    Mouse pointer                                 ( )
                     [ Cancel ] [ Save ]

The list of windows is read again every time the drop-down opens, so a game started after the card
opened still shows up. SprigCast captures through Windows itself and never hooks into a game.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QFileInfo, QSize, Qt, QTimer
from PySide6.QtWidgets import QFileIconProvider, QHBoxLayout, QLabel, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.app.window_list import WindowCombo, add_window
from sprigcast.core.lang import tr, tt

AUTO, HOTKEY = "Auto: Any Full-Screen Game", "Game in Front, on a Hotkey"
OFF = {"see_through": False, "fps_limit": 0, "border": False}  # the old "More" options, back to their defaults


def _row(label: str, widget: QWidget, note: str = "") -> QHBoxLayout:
    """A switch row: its name, and under it (when given) one quiet line on what it's for."""
    from PySide6.QtWidgets import QVBoxLayout

    row = QHBoxLayout()
    row.setContentsMargins(2, 0, 2, 0)
    words = QVBoxLayout()
    words.setSpacing(1)
    text = QLabel(tt(label))
    text.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
    words.addWidget(text)
    if note:
        line = QLabel(tr(note))
        line.setWordWrap(True)
        line.setStyleSheet(theme.MUTED_STYLE + "; font-size: 12px;")
        words.addWidget(line)
    row.addLayout(words, 1)
    row.addSpacing(12)
    row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


MODE_WORDS = {  # (user 2026-12-16 "easier to understand how to set things up") what each choice does, in a line
    "any": "Shows whichever game goes full screen. Best for most games, nothing else to set up.",
    "hotkey": "Shows the game in front when you press its hotkey. Good for windowed games you switch between.",
    "window": "Shows only this window, even when it's behind others. Start the game first so it's in the list.",
}
# (user 2026-12-16) the list shows games it knows (run from Steam, Epic, GOG, Xbox, Riot, EA, Ubisoft, Battle.net or
# itch folders); Show All Windows adds everything else, for a game installed elsewhere or an emulator.


class GameCaptureDialog(CardDialog):
    """windows: the open windows (win32_enum.WindowInfo); has_sound: the capture brings its own sound now.
    list_windows: called again whenever the drop-down opens (None keeps the first list).

    (user 2026-12-16 "make it a dropdown to save space ... easier to understand how to set things up") Preview, then
    What to Capture (one drop-down: Auto, the open games, Game in Front; a line under it says what the pick does),
    then Sound and Pointer (each switch says what it's for)."""

    def __init__(self, settings: dict[str, Any], windows: list, has_sound: bool, parent: QWidget | None = None,
                 list_windows: Callable[[], list] | None = None, grab=None):
        super().__init__("Game", parent, width=600)
        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        shell = LeafShell(self, "game_capture")  # (0.8 flat, Petal set 11) the one leaf shape
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.starter import BOX_HEIGHT, combo_style

        self._list_windows = list_windows
        self._icons = QFileIconProvider()
        self.was_mode = str(settings.get("mode", "any"))
        self.show_all = False  # (user 2026-12-16 "recognizing games only") games only until Show All Windows
        self._last_pick = (self.was_mode, str(settings.get("title", "")), str(settings.get("process", "")))
        self.capture = WindowCombo(self._reload)
        self.capture.setStyleSheet(combo_style())
        self.capture.setFixedHeight(BOX_HEIGHT)
        self.capture.setIconSize(QSize(18, 18))
        self.capture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.capture.setAccessibleName(tt("What to Capture"))
        self.capture.setMaxVisibleItems(12)
        self.capture.setMinimumWidth(250)
        shell.row(tt("Show"), self.capture)
        self.mode_note = QLabel()
        self.mode_note.setWordWrap(True)
        self.mode_note.setStyleSheet(theme.MUTED_STYLE + "; font-size: 12px;")
        shell.note(self.mode_note)
        self.hotkey_note = QLabel(tr("Set its key in Settings → Hotkeys."))
        self.hotkey_note.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 12px; font-weight: 700;"
                                       " background: transparent;")
        shell.note(self.hotkey_note)
        self._all_windows = list(windows)
        self._fill(self._all_windows, self._last_pick)

        self.sound = Switch()
        self.sound.setChecked(has_sound)
        self.sound.setToolTip(tr("Its own sound strip, so you can turn the game down without touching your mic."))
        shell.row(tt("Game Sound"), self.sound)
        self.cursor = Switch()
        self.cursor.setChecked(bool(settings.get("cursor", False)))
        self.cursor.setToolTip(tr("Most games hide it. Turn on for games you play by mouse."))
        shell.row(tt("Mouse Pointer"), self.cursor)
        shell.name(leaf_name() or tt("Game"))
        shell.finish([])
        self.ok = self.add_buttons(tr("Save"))
        self.foot_edge(16)
        self.capture.currentIndexChanged.connect(lambda *_: self._picked())
        self._mode_changed()
        from sprigcast.app.source_preview import add_preview

        shell.preview(add_preview(self, grab, lambda: {**settings, **self.values()[0]}))

    def _icon(self, w):
        path = getattr(w, "path", "")
        from sprigcast.app.icons import icon

        found = self._icons.icon(QFileInfo(path)) if path else None
        if found is not None and not found.isNull():
            return found
        from sprigcast.sources.app_audio import is_game_path

        return icon("gamepad", theme.ACCENT) if is_game_path(path) else icon("panel", theme.MUTED)

    def _fill(self, windows: list, pick: tuple[str, str, str]) -> None:
        """Auto and Game in Front, then the open windows (games first, A to Z). pick: (mode, title, process) to select."""
        from sprigcast.app.icons import icon
        from sprigcast.app.names import window_app, window_detail, window_name

        mode, title, process = pick
        from sprigcast.sources.app_audio import is_game_path

        # Games first: run from a launcher's games folder (Steam, Epic, GOG, Xbox / Game Pass, Riot, EA, Ubisoft,
        # Battle.net, itch), then the other windows (user 2026-12-15: games installed through those)
        games = [w for w in windows if is_game_path(getattr(w, "path", "") or "")]
        shown = windows if self.show_all else games
        self.hidden_windows = len(windows) - len(shown)
        self.windows = sorted(shown, key=lambda w: (not is_game_path(getattr(w, "path", "") or ""),
                                                    window_app(w.title, w.process, getattr(w, "app", "")).lower(),
                                                    w.title.lower()))
        box = self.capture
        box.blockSignals(True)
        box.clear()
        box.addItem(icon("gamepad", theme.ACCENT), tr(AUTO), ("any", "", ""))
        box.addItem(icon("keyboard", theme.MUTED), tr(HOTKEY), ("hotkey", "", ""))  # the two ways that need no pick
        box.insertSeparator(box.count())
        for w in self.windows:
            app = window_app(w.title, w.process, getattr(w, "app", ""))
            add_window(box, self._icon(w), app, window_detail(w.title, app, w.process), ("window", w.title, w.process))
        if not self.windows:
            box.addItem(icon("gamepad", theme.MUTED), tr("No games open right now"), None)
            item = box.model().item(box.count() - 1)
            if item is not None:
                item.setEnabled(False)
        if mode == "window" and (title or process) and not any(
                process and w.process.lower() == process.lower() for w in self.windows):
            app = window_name(title, process)
            add_window(box, icon("panel", theme.MUTED), app, window_detail(title, app, process),
                       ("window", title, process))  # not open right now (or not a game we know): keep it
        if self.hidden_windows:
            box.insertSeparator(box.count())
            box.addItem(icon("panel", theme.MUTED), tr("Show All Windows ({value} more)", value=self.hidden_windows),
                        ("all", "", ""))
        at = 0
        for i in range(box.count()):
            data = box.itemData(i)
            if not data or data[0] != mode:
                continue
            if mode != "window" or (process and data[2].lower() == process.lower()) or (
                    not process and data[1] == title):
                at = i
                break
        box.setCurrentIndex(at)
        box.blockSignals(False)

    def _reload(self) -> None:
        if self._list_windows is not None:
            self._all_windows = list(self._list_windows())
        data = self.capture.currentData() or ("any", "", "")
        self._fill(self._all_windows, data if data[0] != "all" else self._last_pick)

    def _picked(self) -> None:
        """Show All Windows: every open window joins the list (the pick stays), and the list opens again."""
        data = self.capture.currentData()
        if data and data[0] == "all":
            self.show_all = True
            self._fill(self._all_windows, self._last_pick)
            QTimer.singleShot(0, self, self.capture.showPopup)
            return
        if data:
            self._last_pick = tuple(data)
        self._mode_changed()

    def mode(self) -> str:
        data = self.capture.currentData()
        return str(data[0]) if data and data[0] != "all" else str(self._last_pick[0])

    def _mode_changed(self) -> None:
        self.mode_note.setText(tr(MODE_WORDS.get(self.mode(), MODE_WORDS["any"])))
        self.hotkey_note.visible_row.setVisible(self.mode() == "hotkey")

    def values(self) -> tuple[dict[str, Any], bool]:
        """(settings changes, game sound on)."""
        data = self.capture.currentData()
        mode, title, process = data if data and data[0] != "all" else self._last_pick
        out: dict[str, Any] = {"mode": mode, "cursor": self.cursor.isChecked(), **OFF}
        if mode == "window":
            out["title"], out["process"] = title, process
        elif mode == "any" or self.was_mode != "hotkey":
            out["title"], out["process"] = "", ""  # a hotkey capture starts empty until its key is pressed
        return out, self.sound.isChecked()

