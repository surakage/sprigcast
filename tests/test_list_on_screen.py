"""Dew, build 7 on the PC: with Settings low on the screen, the Looks list's bottom slid under the taskbar. A drop-down's
open list now moves up (or shrinks) to the screen's free area."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QScreen  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_a_drop_downs_list_stays_above_the_taskbar(app, monkeypatch):
    from sprigcast.app.card import combo

    whole = app.primaryScreen().geometry()
    free = QRect(whole.x(), whole.y(), whole.width(), whole.height() - 48)  # a taskbar along the bottom
    monkeypatch.setattr(QScreen, "availableGeometry", lambda self: QRect(free))
    host = QWidget()
    box = combo()
    box.setStyleSheet(box.styleSheet() + " QComboBox { combobox-popup: 0; }")
    box.setParent(host)
    for i in range(40):
        box.addItem(f"Look {i}")
    host.setGeometry(whole.x() + 100, whole.bottom() - 120, 300, 60)
    host.show()
    box.showPopup()
    end = time.monotonic() + 0.3
    while time.monotonic() < end:
        app.processEvents()
    popup = box.view().window()
    assert popup.isVisible()
    assert popup.geometry().bottom() <= free.bottom() and popup.geometry().top() >= free.top()
    # Windows' theme has Qt open a list over the whole screen, taskbar too (UseFullScreenForPopupMenu): there the
    # list landed under it. Put there, it's moved back up.
    from sprigcast.app.card import fit_on_screen

    popup.move(popup.x(), whole.bottom() - popup.height() + 1)
    assert popup.geometry().bottom() > free.bottom()
    fit_on_screen(popup)
    assert popup.geometry().bottom() <= free.bottom()
    box.hidePopup()
    host.close()
