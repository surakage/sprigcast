"""The bar under the canvases on Live (user 2026-12-04): centred under the horizontal canvas when both show, and
under whichever canvas shows alone."""

import time

import pytest


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("StageBarCenterTest")
    QSettings().clear()
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    w.resize(1600, 900)
    w.show()
    w._set_mode("live")
    _settle(app)
    yield w, app
    w.close()
    QSettings().clear()


def _settle(app):
    for _ in range(30):
        app.processEvents()
        time.sleep(0.005)


def _middle_of(widget, card):
    return widget.mapTo(card, widget.rect().center()).x()


def _canvas_middle(preview, card):
    from PySide6.QtCore import QPoint

    return preview.mapTo(card, QPoint(round(preview.canvas_rect().center().x()), 0)).x()


@pytest.mark.parametrize("view, under", [("both", "horizontal"), ("horizontal", "horizontal"),
                                         ("vertical", "vertical")])
def test_bar_sits_under_the_right_canvas(window, view, under):
    w, app = window
    w._set_live_view(view)
    _settle(app)
    card = w.live_stage.card
    bar = w.live_side.stage_bar
    assert abs(_middle_of(bar, card) - _canvas_middle(w.previews[under], card)) <= 2
