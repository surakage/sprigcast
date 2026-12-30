"""The window says when the engine stopped and the picture stands still, and says nothing while it draws."""

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from sprigcast import sprigcore
from sprigcast.app import engine_warning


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
