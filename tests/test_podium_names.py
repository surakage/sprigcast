"""(user 2026-12-11 "find a way for the names not to cut, also make sure the profile pictures from the redeemer is
actually shown if the name cant be fixed without clipping remove it and show only the profile picture")"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _font(px):
    from PySide6.QtGui import QFont

    font = QFont()
    font.setPixelSize(px)
    font.setBold(True)
    return font


def test_a_name_that_fits_stays_whole(app):
    from sprigcast.core.people_card import fit_name

    words, font, m = fit_name("Vartaras · 2", _font(22), 200)
    assert words == "Vartaras · 2" and font.pixelSize() == 22


def test_a_long_name_shrinks_then_loses_its_count_then_goes(app):
    from sprigcast.core.people_card import fit_name

    words, font, m = fit_name("TheLongestTwitchName · 12", _font(22), 200)
    assert "…" not in words and m.horizontalAdvance(words) <= 200
    assert words in ("TheLongestTwitchName · 12", "TheLongestTwitchName")
    words, _font_, _m = fit_name("AbsolutelyEnormousViewerNameHere · 12", _font(22), 90)
    assert words == ""  # the picture alone, never a cut name


def test_saved_viewers_get_their_pictures_asked_for(app, monkeypatch):
    from sprigcast.core import avatars, workers

    asked = []
    monkeypatch.setattr(avatars, "ON", [True])
    monkeypatch.setattr(workers, "run", lambda fn, event, key, name="": asked.append((key, event.user)))
    avatars.forget()
    avatars.want_known("twitch", "12345", "Vartaras")
    avatars.want_known("twitch", "12345", "Vartaras")  # once a run
    assert asked == [(("twitch", "12345"), "Vartaras")]
    avatars.forget()
