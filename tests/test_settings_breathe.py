"""(User 2026-12-28, build 7: "opening plugin settings also freezes the screen") a plugin's settings are made in short
pieces: the app's own timers run between them, and presses wait until the pop-up is there."""

import time

from tests.test_plugins_window import _app, _window


def _open(parent, plugin="acorn_toss"):
    from sprigcast.app.plugins_window import plugin_kind, tool_class
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import source_class

    kind = plugin_kind(plugin)
    cls = source_class(kind) if kind else tool_class(plugin)
    defaults = dict(cls.defaults)
    return SettingsDialog(plugin, defaults, dict(defaults), parent, cls=cls), defaults


def test_the_app_keeps_moving_while_settings_are_made(tmp_path):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton

    app = _app()
    from sprigcast.plugins import load_plugins

    win = _window(tmp_path, ids=["acorn_toss"])
    load_plugins(tmp_path)
    press = QPushButton("Again", win)
    win.show()
    app.processEvents()
    ticks, presses = [], []
    press.clicked.connect(lambda: presses.append(1))
    timer = QTimer(interval=1)
    timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
    timer.start()
    began = time.perf_counter()
    dialog, defaults = _open(win)
    ended = time.perf_counter()
    timer.stop()
    # judged by the longest hold, not by how many pauses: a quicker build has fewer (it failed for being faster)
    moments = [began, *ticks, ended]
    longest = max(b - a for a, b in zip(moments, moments[1:]))
    assert len(ticks) >= 3 and longest < (ended - began) / 2
    assert not presses
    kept = dialog.values()
    assert {k: kept[k] for k in defaults if k in kept} == {k: v for k, v in defaults.items() if k in kept}
    QTest.mouseClick(press, Qt.MouseButton.LeftButton)
    assert presses  # the app answers again
    dialog.done(0)


def test_a_window_out_of_sight_is_made_in_one_go(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    _app()
    from sprigcast.app import breathe
    from sprigcast.plugins import load_plugins

    win = _window(tmp_path, ids=["acorn_toss"])
    load_plugins(tmp_path)
    paused = []
    monkeypatch.setattr(breathe.QApplication, "processEvents", lambda *a: paused.append(a))
    dialog, _defaults = _open(win)
    monkeypatch.undo()
    assert not paused and QApplication.instance() is not None
    dialog.done(0)
