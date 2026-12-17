"""(user 2026-12-17) Chat Bot > Unfollows: the switch, the status line, the list with Came Back, Clear and Clear All."""

import time

import pytest


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def back(monkeypatch):
    from sprigcast import chat_unfollows as cu

    now = time.time()
    data = {"on": True, "accounts": {"1": {"login": "me", "checked": now - 420, "followers": {"9": "x", "8": "y"},
            "unfollows": [{"id": "a", "name": "PixelFern", "left": now - 3000, "back": 0},
                          {"id": "b", "name": "mossy", "left": now - 4 * 3600, "back": now - 3600}]}}}
    monkeypatch.setattr(cu, "_DATA", data)
    monkeypatch.setattr(cu, "_save", lambda: None)
    return cu


def test_the_list_shows_who_left_and_who_came_back(app, back, monkeypatch):
    from PySide6.QtWidgets import QLabel, QMessageBox

    from sprigcast.app import message as msgbox
    from sprigcast.app.unfollows_page import UnfollowsPage, ago

    assert ago(time.time() - 30) == "just now" and ago(time.time() - 86400 - 5) == "yesterday"
    page = UnfollowsPage()
    page.fill()
    words = [w.text() for w in page.findChildren(QLabel)]
    assert "PixelFern" in words and "CAME BACK" in words
    assert "2 followers" in page.status.text() and page.track.isChecked() and page.check_now.isEnabled()
    page._forget("a")
    assert [u["id"] for u in back.unfollows()["unfollows"]] == ["b"]
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    page._forget(None)
    assert back.unfollows()["unfollows"] == [] and not page.empty.isHidden()


def test_off_says_so_and_check_now_waits(app, back):
    from sprigcast.app.unfollows_page import UnfollowsPage

    page = UnfollowsPage()
    page.fill()
    page.track.setChecked(False)
    assert not back.is_on() and page.status.text() == "Off" and not page.check_now.isEnabled()
