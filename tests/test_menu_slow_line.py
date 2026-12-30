"""A menu slow to come up says where the time went (Dew, build 8: a sprig's right-click menu held the window 400-580 ms
and the log could only name exec)."""

import time

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtWidgets import QApplication

from sprigcast.app import menu_look


def _open(monkeypatch, slow_ms, before=0.0):
    app = QApplication.instance() or QApplication([])
    said = []
    monkeypatch.setattr(menu_look, "SLOW_MENU_MS", slow_ms)
    monkeypatch.setattr(menu_look.log, "info", lambda form, *a: said.append(form % a))
    menu = menu_look.V1Menu("")
    for words in ("Settings…", "Rename", "Remove"):
        menu.addAction(words)
    menu.filling_since = time.perf_counter() - before
    began = time.perf_counter()
    looks = QTimer()

    def look():
        if menu._time_up is None or time.perf_counter() - began > 5:
            menu.close()

    looks.timeout.connect(look)
    menu.aboutToShow.connect(lambda: menu_look.note_poll(time.perf_counter() - 0.02))
    looks.start(5)
    menu.exec(QPoint(20, 20))
    looks.stop()
    app.processEvents()
    assert menu._time_up is None and not menu_look._opening, "the menu was seen, and nothing is still being timed"
    return said


def test_a_slow_menu_says_which_step_took_long(monkeypatch):
    said = _open(monkeypatch, 150.0, before=0.3)
    assert len(said) == 1
    assert said[0].startswith("a menu of 3 rows took ")
    for step in ("filled 3", "made ready", "shown", "painted", "put on screen", "the preview timer took 2"):
        assert step in said[0], said[0]


def test_a_quick_menu_says_nothing(monkeypatch):
    assert _open(monkeypatch, 60_000.0) == []
