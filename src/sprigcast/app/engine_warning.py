"""The window's warning that the picture stopped: the engine stopped during this run and is being started again, or
can't be (render/native_again.py)."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel

from sprigcast import sprigcore
from sprigcast.app import theme
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

CHECK_MS = 5_000  # the engine can stop while SprigCast runs: looked at again this often


def text() -> str:
    return sprigcore.engine_warning()


def install(window) -> QLabel:
    """A label in the window's notes card (at the bottom), shown only while the warning holds: a red disc beside it
    when only installing again helps (Petal, build 16: it had the blue info mark and a restart's words)."""
    from PySide6.QtWidgets import QHBoxLayout, QWidget

    from sprigcast.app import notice

    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(10)
    mark = notice.disc("bad", 24)
    row.addWidget(mark)
    label = QLabel()
    label.setObjectName("engineWarning")
    label.setStyleSheet(f"color: {theme.WARN}; padding: 0 10px;")
    row.addWidget(label, 1)
    label.hide()
    holder.hide()
    notes = getattr(window, "notes", None)
    if notes is not None:  # Version 1: no status bar; it stays in the window's notes card while it holds
        notes.add_lasting(holder)
    else:
        window.statusBar().addPermanentWidget(holder)

    def refresh() -> None:
        now = text()
        if tr(now) != label.text():
            missing = now == sprigcore.engine_warning() and sprigcore.MISSING in str(sprigcore._engine_failed)
            label.setText(tr(now))
            label.setStyleSheet(f"color: {theme.BAD if missing else theme.WARN}; padding: 0 10px;")
            mark.setVisible(missing)
            label.setVisible(bool(now))
            holder.setVisible(bool(now))
            if now:
                log.warning("window says: %s", now)

    timer = QTimer(label)
    timer.setInterval(CHECK_MS)
    timer.timeout.connect(refresh)
    timer.start()
    label.refresh = refresh  # type: ignore[attr-defined]
    refresh()
    return label
