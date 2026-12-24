"""The bar on Live's stage. (0.8 flat layout) It moved over the pictures and spans the stage; it was centred under
the horizontal canvas (user 2026-12-04)."""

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


@pytest.mark.parametrize("view", ["both", "horizontal", "vertical"])
def test_bar_sits_over_the_pictures_across_the_stage(window, view):
    """(0.8 flat layout, user OK 12-23) the slim row sits over the pictures and spans the stage: shapes and the
    transition chip on the left, the tools on the right, the same for every view."""
    w, app = window
    w._set_live_view(view)
    _settle(app)
    card = w.live_stage.card
    bar = w.live_side.stage_bar
    top = bar.mapTo(card, bar.rect().topLeft())
    picture = w.previews["vertical" if view == "vertical" else "horizontal"]
    assert top.y() <= picture.mapTo(card, picture.rect().topLeft()).y()  # over the pictures
    assert bar.width() >= card.width() - 2 * 14 - 2  # across the stage
    chip = w.live_panel.transition_chip
    assert chip.isVisibleTo(card) and chip.mapTo(card, chip.rect().topLeft()).x() < card.width() // 2
    tools = w.live_side.tools_group
    assert tools.mapTo(card, tools.rect().topLeft()).x() > card.width() // 2
