"""P3 (creator list 2026-12-09): Tools > Sound > Loudness, the stream's loudness against a Podcast or YouTube target.
It listens to the mixer only while open."""

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("LoudnessWindowTest")
    QSettings().clear()
    yield app
    QSettings().clear()


class Mixer:
    def __init__(self):
        self.taps = []

    def add_tap(self, fn, tracks):
        self.taps.append(fn)

    def remove_tap(self, fn):
        self.taps.remove(fn)


def _tone(amp):
    t = np.arange(48000 * 4) / 48000
    tone = (amp * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
    return np.stack([tone, tone], 1)


def test_the_meter_listens_only_while_open_and_reads_against_the_target(app):
    from sprigcast.app.loudness_window import TARGET_KEY, LoudnessWindow

    mixer = Mixer()
    card = LoudnessWindow(mixer)
    w = card.panel
    assert not mixer.taps, "nothing listens before it shows"
    assert w.note.text() == "Nothing heard yet"
    card.show()
    assert len(mixer.taps) == 1
    mixer.taps[0](_tone(0.2))  # about -14 LUFS
    w.read()
    assert w.short_label.text() == "-14.0" and w.note.text().startswith("On target for YouTube")
    w.target.picked.emit("podcast")
    assert QSettings().value(TARGET_KEY) == "podcast" and "louder than Podcast" in w.note.text()
    w.reset_button.click()
    assert w.short_label.text() == "–"
    card.close()
    assert not mixer.taps, "closed: the mixer tap is gone"


def test_keep_open_has_one_meter(app, monkeypatch):
    from sprigcast.app import loudness_window

    from PySide6.QtWidgets import QWidget

    class Window(QWidget):
        engine = type("E", (), {"mixer": Mixer()})()

    host = Window()
    monkeypatch.setattr(loudness_window.LoudnessWindow, "show", lambda self: None)
    first = loudness_window.keep_open(host)
    assert loudness_window.keep_open(host) is first
