"""Mikedog151, SC-LYWWRD (4 GB PC paging while live): the camera pop-up's preview and Optimize's opening."""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication


def test_the_preview_slows_down_when_its_pictures_are_slow():
    QApplication.instance() or QApplication([])
    from sprigcast.app.phone_camera import LiveView

    view = LiveView("x", lambda *a, **k: None)
    assert view.timer.interval() == view.EVERY_MS
    view._paced(40.0)  # a picture took the window 40 ms
    slow = view.timer.interval()
    assert slow >= 320 and slow <= view.SLOWEST_MS
    view._paced(500.0)
    assert view.timer.interval() == view.SLOWEST_MS
    for _ in range(40):  # quick again: back to its own pace, never quicker
        view._paced(1.0)
    assert view.timer.interval() == view.EVERY_MS
    view.deleteLater()


def test_live_or_recording_previews_come_five_times_a_second():
    from sprigcast.app.source_preview import ON_AIR_EVERY_MS, _pace

    grab = SimpleNamespace(every_ms=66)
    _pace(SimpleNamespace(streaming=None, recording=None), grab)
    assert grab.every_ms == 66
    _pace(SimpleNamespace(streaming=object(), recording=None), grab)
    assert grab.every_ms == ON_AIR_EVERY_MS


def test_optimize_makes_its_suggestions_page_when_needed():
    QApplication.instance() or QApplication([])
    from sprigcast.app.wizard import OptimizeWizard
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    wizard = OptimizeWizard(col, {}, run_in_thread=True)
    try:
        assert not wizard._later_built and "upload_row" not in wizard.__dict__
        assert wizard.pages.count() == 3
        wizard.upload_row.setVisible(False)  # asked for: the page is made, in its place
        assert wizard._later_built and wizard.pages.count() == 3
        assert wizard.pages.widget(2).isAncestorOf(wizard.upload_row)
        assert wizard.pages.widget(2).isAncestorOf(wizard.change_rows.parentWidget())
    finally:
        wizard._timer.stop()
        wizard.deleteLater()
