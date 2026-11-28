"""The Starter kit pop-up (app/starter.py) on a short screen."""

import pytest


def test_the_buttons_stay_under_the_scrolling_part(monkeypatch):
    """Sim PC row 74: on a screen too short for the whole pop-up, Not now and Make my blooms scrolled away."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import card
    from sprigcast.app.starter import StarterDialog

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(card, "screen_room", lambda _w: QRect(0, 0, 1366, 620))
    d = StarterDialog([], [], ["Mic A"], True, False)
    d.show()
    for _ in range(5):
        app.processEvents()
    inner = d._scroll.widget()
    assert not inner.isAncestorOf(d.go) and d.foot.isAncestorOf(d.go)  # not in the part that scrolls
    assert d.height() <= 620 and d._scroll.verticalScrollBar().maximum() > 0  # the rows scroll
    bottom = d.go.mapTo(d, d.go.rect().bottomLeft()).y()
    assert bottom < d.height() - 26  # the button is whole, above the shadow's room
    d.close()
