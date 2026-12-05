"""A sound's settings pop-up (V1 mockup 41): user 2026-12-05 "cant type in the volume box or left and right",
"i cant change the monitor", Balance as -/0/+."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import sound_pop  # noqa: E402
from sprigcast.app.sound_card import Sound  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _pop(sound):
    changes = []
    pop = sound_pop.SoundPop(sound, lambda sid, c: changes.append(c), lambda sid: None)
    pop.show()
    QApplication.processEvents()
    return pop, changes


def test_typing_in_volume_and_balance_moves_them(app):
    pop, changes = _pop(Sound(id="mic", name="Mic", group="Voice", volume_db=-12, balance=-0.02))
    try:
        assert pop.values["volume"].text() == "-12 dB" and pop.values["balance"].text() == "-2"
        pop.values["volume"].setText("-6")
        pop.values["volume"].editingFinished.emit()
        assert {"volume_db": -6.0} in changes and pop.values["volume"].text() == "-6 dB"
        pop.values["balance"].setText("+15")
        pop.values["balance"].editingFinished.emit()
        assert {"balance": 0.15} in changes and pop.values["balance"].text() == "+15"
        pop.values["balance"].setText("0")
        pop.values["balance"].editingFinished.emit()
        assert pop.values["balance"].text() == "0"
        pop.values["volume"].setText("loud")  # no number: put back as it was
        pop.values["volume"].editingFinished.emit()
        assert pop.values["volume"].text() == "-6 dB"
    finally:
        pop.deleteLater()


def test_numbers_are_kept_in_range():
    assert sound_pop.read_number("+40 dB", -60, 12) == 12
    assert sound_pop.read_number("−200", -100, 100) == -100
    assert sound_pop.read_number("dB", -60, 12) is None


def test_monitor_changes_and_desktop_sound_says_why_it_cant(app):
    pop, changes = _pop(Sound(id="mic", name="Mic", group="Voice"))
    try:
        pop.tune.hear[True].click()
        assert {"monitor": True} in changes and not pop.no_monitor.isVisible()
    finally:
        pop.deleteLater()
    pop, changes = _pop(Sound(id="desk", name="Desktop", group="Game", can_monitor=False))
    try:
        assert pop.no_monitor.isVisible() and not pop.tune.hear[True].isEnabled()
    finally:
        pop.deleteLater()
