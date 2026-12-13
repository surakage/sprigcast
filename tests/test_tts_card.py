"""(user 2026-12-11 "tts does not have looks and it clips also had the option to not show overlay") Text to Speech:
off by default nothing on screen; Show a Card While Reading shows the whole message in the Look picked."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def tts(store_imports_undone):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import sprigcast.store.text_to_speech as tts

    return tts


def test_off_by_default_it_is_sound_only(tts):
    source = tts.TextToSpeechSource("t1", {})
    try:
        assert source.size == (0, 0) and source.video_frame() is None
    finally:
        source.sleep()


def test_the_card_shows_while_a_line_is_said(tts):
    import numpy as np

    source = tts.TextToSpeechSource("t2", {"show_card": True})
    try:
        assert source.size == tts.BOX
        source._now = tts.Line("Fern says: " + "a cozy line " * 12, name="Fern")
        source._sound = np.zeros((10, 2), dtype=np.float32)
        frame = None
        for _ in range(3):
            frame = source.video_frame() if frame is None else frame
        assert frame is not None and frame.shape[1] == tts.BOX[0] * source.detail
        assert source._shown == ("Fern", "a cozy line " * 12)  # whole, without "Fern says:"
    finally:
        source.sleep()


def test_the_voice_is_named_not_its_id(tts, monkeypatch):
    monkeypatch.setattr(tts, "voices_listed", lambda: [("", "Default Voice"), ("onecore:HKEY\\\\Tokens\\\\MSTTS_ZIRA",
                                                                                   "Microsoft Zira")])
    s = {"engine": "system", "voice": "onecore:HKEY\\\\Tokens\\\\MSTTS_ZIRA"}
    assert tts.voice_name(s) == "Computer Voices  ·  Microsoft Zira"
    assert tts.voice_name({"engine": "system", "voice": ""}) == "Computer Voices"
    assert "HKEY" not in tts.voice_name({"engine": "system", "voice": "onecore:HKEY\\\\Tokens\\\\MSTTS_ARIA"})


def test_the_style_tab_has_looks(tts):
    from sprigcast.core import style

    assert all(k in tts.TextToSpeechSource.defaults for k in ("text_color", "card_color", "corners", "custom_look"))
    assert set(style.STYLE_KEYS) & set(tts.TextToSpeechSource.defaults)


def test_on_screen_card_holds_its_switch():
    """(Dew, build 10) show_card is named like a look key (show_*): it went to Style and On Screen stood empty."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store.text_to_speech import TextToSpeechSource

    d = TextToSpeechSource.defaults
    dialog = SettingsDialog("Text to Speech", d, d, None, cls=TextToSpeechSource)
    assert "show_card" in dialog.rows
    assert dialog.values()["show_card"] is False
    dialog.deleteLater()
