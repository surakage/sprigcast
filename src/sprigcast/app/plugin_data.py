"""What a plugin keeps (user 2026-12-27 "all data should have a backup or clear option"): Back Up, Restore and Clear
Data at the left of its pop-up's foot, Done at the right (Petal pc-08 plugins9).

A plugin keeps data when it has `leaderboard = community.Leaderboard(...)` (Thyme, PR 2713): its `.files` are the
saved boards' names. Back Up copies each (community.back_up), Restore picks one of the dated copies
(community.backups, newest first; community.restore backs up what's there first), Clear Data asks, then
community.clear_data(board) backs up first and clears (the plugin's own clear() keeps what must stay). All of them
work per signed-in Twitch account: signed out there's nothing to keep, and they say so. The table itself is drawn by
plugin_steps (the Leaderboard step).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from sprigcast.app import theme
from sprigcast.core.lang import day_words, tr, tt


def board_of(cls):
    """The plugin's Leaderboard, when it keeps data and this build has the shared backups (else None)."""
    from sprigcast import community

    board = getattr(cls, "leaderboard", None)
    if board is None or not getattr(board, "files", None):
        return None
    if not all(hasattr(community, n) for n in ("back_up", "backups", "restore", "clear_data")):
        return None
    return board


def _plain(words: str) -> QPushButton:
    button = QPushButton(tt(words))
    button.setStyleSheet(theme.button_style(14, "6px 16px"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def _say(parent, title: str, text: str) -> None:
    from sprigcast.app import message

    message.information(parent, tr(title), text)


def data_foot(dialog, cls) -> None:
    """Back Up, Restore and Clear Data at the left of the foot, for a plugin that keeps data."""
    board = board_of(cls)
    row = getattr(dialog, "button_row", None)
    if row is None or board is None:
        return
    back_up = _plain("Back Up")
    back_up.clicked.connect(lambda _=False: back_up_now(dialog, board))
    restore = _plain("Restore")
    restore.clicked.connect(lambda _=False: restore_pick(dialog, board))
    clear = QPushButton(tt("Clear Data"))
    clear.setStyleSheet(theme.CLEAR_LINE)
    clear.setCursor(Qt.CursorShape.PointingHandCursor)
    clear.setAutoDefault(False)
    clear.clicked.connect(lambda _=False: clear_now(dialog, board))
    for at, button in enumerate((back_up, restore, clear)):
        row.insertWidget(at, button)
    row.insertSpacing(2, theme.CLEAR_GAP - max(0, row.spacing()))  # (Petal 01-02) set apart from Restore
    dialog.back_up_button, dialog.restore_button, dialog.clear_button = back_up, restore, clear


def back_up_now(parent, board, quiet: bool = False) -> list:
    from sprigcast import community

    made = [path for path in (community.back_up(name) for name in board.files) if path is not None]
    if not quiet:
        _say(parent, "Back Up", tr("Backed up. Restore puts it back.") if made else tr("Nothing saved yet to back up."))
    return made


def restore_pick(parent, board, pick=None) -> bool:
    """The dated copies, newest first, in a small list; the picked one goes back (what's there is backed up first)."""
    from sprigcast import community

    copies = {name: list(community.backups(name) or []) for name in board.files}
    dates = sorted({p.stem for ps in copies.values() for p in ps}, reverse=True)  # "2026-12-27 08-14-03"
    if not dates:
        _say(parent, "Restore", tr("No backups yet."))
        return False
    if pick is None:
        from sprigcast.app.card import ask_choice

        shown = [_when(d) for d in dates]
        index = ask_choice(parent, tr("Restore"), tr("Backup"), shown, 0, primary="Restore")
        if index is None or index < 0:
            return False
        pick = dates[index]
    done = False
    for name, paths in copies.items():
        match = next((p for p in paths if p.stem == pick), None)
        if match is not None:
            done = bool(community.restore(name, match)) or done
    return done


def _when(stem: str) -> str:
    """"2026-12-27 08-14-03" as "Dec 27, 2026, 08:14" (a second copy that second keeps its "(2)")."""
    from datetime import datetime

    try:
        at = datetime.strptime(stem[:19], "%Y-%m-%d %H-%M-%S")
    except ValueError:
        return stem
    return f"{day_words(at, year=True)}, {at:%H:%M}{stem[19:]}"


def clear_now(parent, board, ask: bool = True) -> bool:
    from PySide6.QtWidgets import QMessageBox

    from sprigcast import community
    from sprigcast.app import message

    asks = getattr(board, "clear_asks", "") or "Clear everything this plugin keeps? It's backed up first, so Restore can undo it."
    if ask and message.question(parent, tr("Clear Data"), tr(asks),
                                go=tt("Clear Data")) != QMessageBox.StandardButton.Yes:
        return False
    return bool(community.clear_data(board))
