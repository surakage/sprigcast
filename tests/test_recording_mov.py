"""A Mac records MOV (Apple's QuickTime) too, and repots it to MP4 (user 2026-12-02)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import recording_dialog  # noqa: E402
from sprigcast.core.scene import RecordingSettings  # noqa: E402


def _page(monkeypatch, mac: bool, container: str = "mkv"):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(recording_dialog, "is_mac", lambda: mac)
    return recording_dialog.RecordingPage(RecordingSettings(container=container), "")


def test_mov_is_offered_on_a_mac_only(monkeypatch):
    kinds = lambda page: [page.container.itemData(i) for i in range(page.container.count())]  # noqa: E731
    assert kinds(_page(monkeypatch, True)) == ["mkv", "mp4", "mov"]
    other = _page(monkeypatch, False, "mov")  # a garden saved on a Mac, opened elsewhere
    assert kinds(other) == ["mkv", "mp4"] and other.container.currentData() == "mkv"


def test_a_mov_repots_like_an_mkv(monkeypatch):
    page = _page(monkeypatch, True, "mov")
    assert page.container.currentData() == "mov" and page.repot_row.isEnabled()
    assert page.repot_delete_row.label.text() == "Then Delete the MOV"
    page.container.setCurrentIndex(page.container.findData("mp4"))
    assert not page.repot_row.isEnabled()
