"""A3 (creator list 2026-12-09): Help → Search Help, offline, from docs/help."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from sprigcast.app import help_search  # noqa: E402


def test_every_help_page_loads_with_a_title_and_summary():
    pages = help_search.load()
    assert len(pages) >= 10
    assert all(p.title and p.summary and p.body for p in pages)
    assert pages[0].group == "Start here"


def test_search_finds_by_title_keyword_other_apps_words_and_half_typed_words():
    found = help_search.index().search
    assert found("recording")[0].slug == "recording"
    assert found("scene")[0].slug == "blooms-and-sprigs"  # OBS's word for a bloom (terms.json)
    assert found("obs")[0].slug == "moving-from-obs"
    assert found("reco") and found("reco")[0].slug == "recording"
    assert found("zzqx") == []
    assert len(found("")) == len(help_search.index().pages)


def test_the_window_shows_a_page_and_goes_there():
    QApplication.instance() or QApplication([])
    from sprigcast.app.help_window import HelpWindow

    class Window(QWidget):
        opened = []

        def _open_settings(self, tab="General"):
            self.opened.append(tab)

        def _set_mode(self, mode):
            self.opened.append(mode)

        def open_sound(self):
            self.opened.append("sound")

    host = Window()
    w = HelpWindow(host)
    w.search.setText("sound")
    w._find()
    page = w.page()
    assert page is not None and "Sound" in w.reader.toPlainText()
    if page.opens:
        assert w.go.isVisibleTo(w)
        w._go_there()
        assert host.opened
    w.search.setText("zzqx")
    w._find()
    assert w.none.isVisibleTo(w) and w.page() is None
