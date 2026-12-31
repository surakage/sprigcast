"""The window says when the engine stopped and the picture stands still, and says nothing while it draws."""

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from sprigcast import sprigcore
from sprigcast.app import engine_warning, theme


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(sprigcore, "_engine_failed", "")
    monkeypatch.setattr(sprigcore, "_engine_trying", False)


def test_it_says_whether_the_engine_is_coming_back():
    assert engine_warning.text() == ""
    sprigcore.note_engine_failed("a lost graphics card", trying=True)
    assert engine_warning.text() == "The picture stopped. SprigCast is starting it again"
    sprigcore.note_engine_failed("a lost graphics card")
    assert engine_warning.text() == "The picture stopped. Restart SprigCast to bring it back"
    sprigcore.note_engine_works()
    assert engine_warning.text() == ""


def test_the_label_shows_only_while_the_warning_holds():
    QApplication.instance() or QApplication([])
    window = QMainWindow()
    label = engine_warning.install(window)
    assert label.isHidden() and label.text() == ""
    sprigcore.note_engine_failed("a frame stuck for 3 s", trying=True)  # the engine stops while SprigCast runs
    label.refresh()
    assert not label.isHidden() and label.text() == "The picture stopped. SprigCast is starting it again"
    sprigcore.note_engine_works()
    label.refresh()
    assert label.isHidden()


def test_a_missing_engine_file_says_install_again_with_a_red_mark():
    """(Petal, build 16) the line said "Restart SprigCast to bring it back" with the blue info mark, which can't help
    when the engine's file is missing or damaged."""
    QApplication.instance() or QApplication([])
    window = QMainWindow()
    label = engine_warning.install(window)
    sprigcore.note_engine_failed(sprigcore.MISSING)
    try:
        label.refresh()
        assert label.text() == "The picture stopped: a file is missing. Install SprigCast again"
        assert theme.BAD.lower() in label.styleSheet().lower()
    finally:
        sprigcore.note_engine_works()
