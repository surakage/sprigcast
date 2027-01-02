"""QTimer.singleShot(0, owner, call) lets go of the call when its owner goes first (core/later_calls.py): PySide keeps
it for good, and a Settings page closed right after it opened stayed in memory whole."""

from __future__ import annotations

import gc
import logging
import os
import weakref

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication

from sprigcast.core import later_calls


class Page(QObject):
    ran = 0

    def go(self) -> None:
        self.ran += 1


@pytest.fixture
def app(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.delenv("SPRIGCAST_OLD_LATER_CALLS", raising=False)
    monkeypatch.setattr(QTimer, "singleShot", staticmethod(QTimer.singleShot))  # put back afterwards
    later_calls.install()
    later_calls._waiting.clear()
    monkeypatch.setattr(later_calls, "_let_go", [0, 1])
    return app


def _delete(page) -> None:
    page.deleteLater()
    QCoreApplication.sendPostedEvents(page, QEvent.Type.DeferredDelete)


def test_a_call_still_runs_once_and_in_order(app):
    page, order = Page(), []
    QTimer.singleShot(0, page, page.go)
    QTimer.singleShot(0, page, lambda: order.append(1))
    QTimer.singleShot(0, page, lambda: order.append(2))
    assert not page.ran  # not before the next turn
    for _ in range(5):
        app.processEvents()
    assert page.ran == 1 and order == [1, 2] and not later_calls._waiting


def test_a_page_closed_before_its_call_is_let_go(app, caplog):
    page = Page()
    QTimer.singleShot(0, page, page.go)
    QTimer.singleShot(0, page, lambda page=page: page.go())
    gone = weakref.ref(page)
    _delete(page)
    del page
    with caplog.at_level(logging.INFO, logger="sprigcast.core.later_calls"):
        assert later_calls.let_go() == 2
    for _ in range(5):
        app.processEvents()
    gc.unfreeze()
    gc.collect()
    assert gone() is None
    assert "later calls: 2 let go so far" in caplog.text
    assert later_calls.let_go() == 0


def test_the_other_forms_are_left_to_pyside(app):
    page = Page()
    QTimer.singleShot(0, page.go)
    QTimer.singleShot(1, page, page.go)
    assert not later_calls._waiting
    while page.ran < 2:
        app.processEvents()


def test_the_app_lets_go_on_its_beat(app, monkeypatch):
    from sprigcast.core import pacing

    page = Page()
    QTimer.singleShot(0, page, page.go)
    _delete(page)
    pacing.ui_beat()
    assert not later_calls._waiting
