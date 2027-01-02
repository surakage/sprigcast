"""Dew's overnight window check, 2027-01-02, area A (menus, Settings, Help, Garden Check): the small faults."""

import os

import keyring
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def qapp(monkeypatch):
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    return QApplication.instance() or QApplication([])


def test_settings_search_lists_while_typing_and_says_when_nothing_is_found(qapp):
    from PySide6.QtTest import QTest

    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    w = SettingsWindow(SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)]),
                       default_recordings_folder="/tmp/r", encoder="NVENC")
    try:
        w.show()
        w.search.setFocus()
        QTest.keyClicks(w.search, "bitrate")
        qapp.processEvents()
        found = w.search.completer()
        names = [found.completionModel().index(i, 0).data() for i in range(found.completionCount())]
        assert "Recording bitrate" in names and "Bitrate (stream)" in names  # (A3: the list was empty)
        assert w.search_none.isHidden()
        w.search.clear()
        QTest.keyClicks(w.search, "zzqq")
        assert not w.search_none.isHidden()
    finally:
        w.close()


def test_a_whole_word_wins_over_loose_letters():
    from sprigcast.app.palette import Command, matched, rank, score

    snap = Command("Snapping", "Settings", lambda: None)
    loose = [Command("Show Notes And Pictures", "View", lambda: None), Command("Split Audio", "Tools", lambda: None)]
    assert rank([*loose, snap], "snap")[0] is snap  # (A4)
    assert matched("Settings: Snapping", "snap") == [10, 11, 12, 13]
    assert score("Snapping", "snap") > score("Show Notes And Pictures", "snap")


def test_a_number_past_its_largest_becomes_the_largest(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from sprigcast.app.settings_cards import number

    box = number(10, 1, 200, "Distance")
    box.show()
    box.setFocus()
    box.lineEdit().selectAll()
    QTest.keyClicks(box, "999")
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert box.value() == 200  # (A5: it was 99, without a word)


def test_a_muted_mic_has_unmute_and_a_test_run_says_so():
    from types import SimpleNamespace

    from sprigcast.app import doctor
    from sprigcast.app.health_page import place_parts
    from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

    changed = []
    mic = SourceConfig(id="mic", kind="audio_input", name="Shure", settings={"muted": True})
    c = SimpleNamespace(collection=SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=[mic]), loudest={},
                        set_sound=lambda sid, ch: changed.append((sid, ch)))
    found = next(f for f in doctor._audio(c) if "Shure" in f.text)
    assert found.act is not None  # (A15)
    found.act[1]()
    assert changed == [("mic", {"muted": False})]
    assert place_parts("Twitch (horizontal) test") == ("twitch", "Horizontal, bandwidth test")  # (A17)
    assert place_parts("Kick (vertical)") == ("kick", "Vertical")
