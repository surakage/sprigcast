"""(Dew, build 17 live on New Year's) the window held while a right-click menu was up, while the Stream window's picks
were set, and on a canvas tab change."""

from __future__ import annotations

import queue
from types import SimpleNamespace


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_sprig_sizes_wait_while_a_menu_is_up_and_come_after(monkeypatch, caplog):
    import logging

    _app()
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.events import SourceInfo, Stats

    events = queue.Queue()
    window = SimpleNamespace(engine=SimpleNamespace(events=events))
    first, newest = SourceInfo(sizes={"a": (1, 1)}, statuses={}), SourceInfo(sizes={"a": (2, 2)}, statuses={})
    stats = Stats.__new__(Stats)
    for event in (first, stats, newest):
        events.put(event)
    monkeypatch.setattr(QApplication, "activePopupWidget", staticmethod(lambda: object()))
    assert list(MainWindow._engine_events(window)) == [stats]  # the rest go on; sizes wait
    monkeypatch.setattr(QApplication, "activePopupWidget", staticmethod(lambda: None))
    window._info_held_at -= 1.0
    caplog.set_level(logging.INFO)
    assert list(MainWindow._engine_events(window)) == [newest]  # only the newest, once the menu has gone
    assert "waited for a menu (open 1.0 s), read as it closed" in caplog.text  # (Dew, build 18) not a fault
    assert list(MainWindow._engine_events(window)) == []


def test_a_quick_pick_sets_its_look_only_when_it_changes():
    _app()
    from sprigcast.app.stream_dialog import Segment

    seg = Segment([("h", "Horizontal"), ("v", "Vertical")], lambda v: None)
    sets = []
    real = seg.setStyleSheet
    seg.setStyleSheet = lambda style: (sets.append(style), real(style))
    seg.pick("v")
    seg.pick("h")
    assert sets == []  # :checked follows by itself
    seg.dim(True)
    assert len(sets) == 1  # a real change still sets it
    assert seg.buttons["h"].isChecked() and not seg.buttons["v"].isChecked()
