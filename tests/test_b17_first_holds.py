"""Dew's last build 17 trial: Clip Player's middle cut twice before it was on screen, and three first-time holds."""

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _pump(app, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_the_middle_keeps_its_room_while_the_pop_up_is_still_being_built(monkeypatch):
    """Reopened from the inspector, the middle went 836 -> 568 -> 385 in one millisecond, before the pop-up showed."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    import sprigcast.store
    from sprigcast.app import card
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import Source
    from sprigcast.plugins import load_plugin_file

    room = QRect(0, 0, 1920, 1040)
    for module in list(sys.modules.values()):
        if getattr(module, "screen_room", None) is card.screen_room and module is not card:
            monkeypatch.setattr(module, "screen_room", lambda widget: room)
    monkeypatch.setattr(card, "screen_room", lambda widget: room)
    load_plugin_file(Path(sprigcast.store.__path__[0]) / "acorn_toss.py")
    mod = sys.modules["sprigcast_plugin_acorn_toss"]
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
               and c.__module__ == mod.__name__ and getattr(c, "steps", None))
    d = SettingsDialog("x", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    mid = d.mid_scroll
    cap = mid.cap
    bar = d._scroll.verticalScrollBar()
    bar.rangeChanged.emit(0, 268)  # (passing ranges while it's built, as on the PC)
    bar.rangeChanged.emit(0, 183)
    _pump(app, 0.2)
    assert mid.cap == cap  # not on screen yet: nothing given back
    d.show()
    _pump(app, 0.6)
    # on screen: only what this pop-up itself needs is given back (row 36), never the passing ranges' 268 + 183
    assert cap - 100 < mid.cap <= cap and bar.maximum() == 0
    d.close()
