"""The same Offline words again don't restyle the clock or refit the header (Dew, build 33: 13 of 32 freezes while
filters changed were the header refitting for nothing)."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))


def test_the_same_clock_words_twice_fit_once(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from test_add_menu import _window

    _col, w = _window(tmp_path, monkeypatch)
    try:
        fits = []
        monkeypatch.setattr(w, "_fit_header", lambda: fits.append(1))
        w._set_header_clock("Offline  ·  2 ready to go live", False)
        QApplication.processEvents()
        made = len(fits)
        assert made == 1
        for _ in range(5):  # a filter changed five times: same words
            w._set_header_clock("Offline  ·  2 ready to go live", False)
        QApplication.processEvents()
        assert len(fits) == made
        w._set_header_clock("Offline", False)  # new words: fitted again
        QApplication.processEvents()
        assert len(fits) == made + 1 and w.mode_clock.text() == "Offline"
        w.mode_clock.setText("REC 00:01")  # something else wrote into the clock: the same words are set again
        w._set_header_clock("Offline", False)
        assert w.mode_clock.text() == "Offline"
    finally:
        w.close()
