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
    monkeypatch.setattr(card, "screen_room", lambda _w: QRect(0, 0, 1366, 480))  # (the build 16 redraw fits 620 whole)
    d = StarterDialog([], [], ["Mic A"], True, False)
    d.show()
    for _ in range(5):
        app.processEvents()
    inner = d._scroll.widget()
    assert not inner.isAncestorOf(d.go) and d.foot.isAncestorOf(d.go)  # not in the part that scrolls
    assert d.height() <= 480 and d._scroll.verticalScrollBar().maximum() > 0  # the rows scroll
    bottom = d.go.mapTo(d, d.go.rect().bottomLeft()).y()
    assert bottom < d.height() - 4  # the button is whole, inside the flat card's edge
    d.close()


def test_starter_kit_picks_a_real_camera_and_no_sound_type_is_on_without_an_output():
    """(Dew, build 18, G6) it picked Elgato Virtual Camera, and each Desktop Sound type was on saying "Pick an
    output…"."""
    import os
    from types import SimpleNamespace

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.starter import StarterDialog

    QApplication.instance() or QApplication([])
    cams = [SimpleNamespace(name="Elgato Virtual Camera", path="v"), SimpleNamespace(name="Facecam", path="f")]
    d = StarterDialog(cams, [], ["Mic A"], True, False, speakers=["Wave Link Stream", "Game (Elgato Virtual Audio)"])
    assert d.camera.currentData().name == "Facecam"
    switch, pick = d.type_rows["games"]
    assert pick.currentData() == "" and not switch.isChecked() and pick.isEnabled()
    pick.setCurrentIndex(2)
    pick.activated.emit(2)
    assert switch.isChecked() and d.app_sounds()["games"] == {"device": "Game (Elgato Virtual Audio)"}
    d.deleteLater()
