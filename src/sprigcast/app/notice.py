"""One look for every note, warning and message (user 2026-12-09: "all warnings and popups they get a brand makeover
that they all look similar instead of changing"). Pop-up cards (app/message.py), the saved-file note (empty.SavedNote)
and the window's floating notes (app/notes.py) all wear:

    ╭─────────────────────────────────────────────────────╮
    │ (✓)  Screenshot saved                           (×) │   the kind's disc: ✓ done (green), i info (blue),
    │      Live 2026-12-09 16-40-12.png                   │   ? a question (green), ! a heads-up (amber),
    │      [ Show in Explorer ]  [ Open ]                 │   × something went wrong (red)
    ╰─────────────────────────────────────────────────────╯

and a file that was just saved can be shown in its folder at once (user 2026-12-09: "a button to go the file
location"): Explorer, Finder or the Files app opens with the file picked.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from sprigcast.app import theme

GLYPHS = {"done": "✓", "info": "i", "ask": "?", "warn": "!", "bad": "×"}
RADIUS = 18  # every pop-up card's corners (card.CardDialog's popCard)


def colour(kind: str) -> str:
    return {"done": theme.ACCENT, "info": theme.INFO, "ask": theme.ACCENT, "warn": theme.WARN,
            "bad": theme.BAD}.get(kind, theme.INFO)


def disc_style(kind: str, size: int = 28) -> str:
    big = kind == "bad"  # (the × reads small at the same size)
    return (f"background: {colour(kind)}; color: {theme.ACCENT_TEXT}; border-radius: {size // 2}px;"
            f" font-size: {round(size * (0.7 if big else 0.56))}px; font-weight: 900;")


def disc(kind: str, size: int = 28) -> QLabel:
    """The kind's round mark, the same on every card."""
    mark = QLabel(GLYPHS.get(kind, "i"))
    mark.setObjectName("noticeDisc")
    mark.setFixedSize(size, size)
    mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
    mark.setStyleSheet(disc_style(kind, size))
    mark.setAccessibleName({"done": "Done", "warn": "Heads-up", "bad": "Problem", "ask": "Question"}.get(kind, "Note"))
    return mark


def card_style(name: str) -> str:
    """The card itself: a pop-up's panel, edge and corners."""
    return (f"#{name} {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
            f" border-radius: {RADIUS}px; }}")


def reveal_label() -> str:
    if sys.platform == "win32":
        return "Show in Explorer"
    if sys.platform == "darwin":
        return "Show in Finder"
    return "Show in Files"


def reveal(path: str | Path) -> None:
    """Open the file's folder with the file picked, without holding up the window. A folder opens as it is."""
    path = Path(path)
    if path.is_dir() or not path.exists():
        from sprigcast.app.open_folder import open_folder

        open_folder(path if path.is_dir() else path.parent)
        return
    from sprigcast.core import workers

    workers.run(_reveal, str(path), name="show file")


def _reveal(path: str) -> None:
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", path])  # noqa: S603, S607 (a file SprigCast saved)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])  # noqa: S603, S607
        elif not _show_items(path):
            subprocess.Popen(["xdg-open", str(Path(path).parent)])  # noqa: S603, S607
    except OSError:
        from sprigcast.app.open_folder import open_folder

        open_folder(Path(path).parent)


def _show_items(path: str) -> bool:
    """Linux: the desktop's file manager picks the file (org.freedesktop.FileManager1), where it has one."""
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtDBus import QDBusConnection, QDBusInterface

        face = QDBusInterface("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                              "org.freedesktop.FileManager1", QDBusConnection.sessionBus())
        if not face.isValid():
            return False
        reply = face.call("ShowItems", [QUrl.fromLocalFile(path).toString()], "")
        return not reply.errorMessage()
    except Exception:  # noqa: BLE001 (no D-Bus: the folder opens instead)
        return False


def open_file(path: str | Path) -> None:
    """Open the saved file in the PC's own app for it (the video player, the picture viewer)."""
    path = str(path)
    if sys.platform == "win32":
        from sprigcast.core import workers

        workers.run(os.startfile, path, name="open file")  # noqa: S606 (a file SprigCast saved)
        return
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl.fromLocalFile(path))
