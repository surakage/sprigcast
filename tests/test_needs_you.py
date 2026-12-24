"""Needs You (user 2026-12-24: "when someone sends these to be inspected need a way for it to alert me in sprigcast to
inspect ... and for all other plugins that need me to inspect"): one alert for everything waiting for a yes or no,
only for the streamer."""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from test_extension_plugins import requests  # noqa: E402,F401 (shared fixture)


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(requests, monkeypatch):  # noqa: F811
    _app()
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMainWindow

    from sprigcast import needs_you

    for key in ("alerts/needs_you_card", "alerts/needs_you_chime"):
        QSettings().remove(key)
    needs_you._LISTS.clear()
    win = QMainWindow()
    win.resize(1000, 640)
    win.show()
    yield win, requests[0]
    win.close()
    needs_you._LISTS.clear()


def test_everything_on_the_waiting_list_pings_without_the_name_of_a_nameless_meme(requests):  # noqa: F811
    from sprigcast import needs_you

    vr = requests[0]
    start = needs_you.VERSION[0]
    assert vr.ask("drawing", "twitch:1", "Fern", "Small Corner", 10)[0]
    assert vr.ask("meme", "twitch:1", "Fern", "a meme", 10, anon=True)[0]
    assert vr.ask("request", "twitch:1", "Moss", "Sing a song", 10)[0]
    pings = needs_you.since(start)
    assert [(p[1], p[2]) for p in pings] == [("drawing", "Fern"), ("meme", ""), ("request", "Moss")]
    assert needs_you.words("drawing", "Fern") == "Fern sent a drawing"
    assert needs_you.words("meme", "") == "A meme came in"
    assert needs_you.count() == 3


def test_a_plugins_own_list_counts_and_opens(requests):  # noqa: F811
    from sprigcast import needs_you

    ideas, opened = [1, 2], []
    needs_you.add_list("tier_vote", "Tier Vote ideas", lambda: len(ideas), lambda: opened.append(1), "an idea")
    try:
        assert needs_you.lists() == [("tier_vote", "Tier Vote ideas", 2, needs_you._LISTS["tier_vote"][2])]
        assert needs_you.words("tier_vote", "Ash") == "Ash sent an idea"
        needs_you.add_list("broken", "Broken", lambda: 1 / 0)  # a list that fails never stops the alert
        assert needs_you.count() == 2
    finally:
        needs_you.remove_list("tier_vote")
        needs_you.remove_list("broken")


def test_the_card_comes_in_rings_once_for_a_burst_then_folds_into_the_count(window, monkeypatch):
    from sprigcast.app import extension_window, needs_you_alert

    win, vr = window
    rung, opened = [], []
    alert = needs_you_alert.NeedsYouAlert(win, chime=rung.append)
    monkeypatch.setattr(extension_window, "open_twitch_extension", lambda w, page="": opened.append(page))
    for i in range(3):
        assert vr.ask("drawing", "twitch:1", "MossyMarshmallowWWWWWWWWW"[: 10 + i * 8], "Big Card", 1)[0]
    alert.tick()
    assert alert.card.isVisible() and not alert.chip.isVisible()
    assert alert.card.action.text() == "sent a drawing and 2 more"
    assert alert.card.title.text().replace("\u200b", "").startswith("MossyMarshmallow")  # whole: wraps, never cut
    assert alert.card.under.text() == "3 waiting for your yes or no."
    assert len(rung) == 1  # three at once ring once
    alert.slide.setCurrentTime(alert.slide.duration())  # slid all the way in
    assert alert.card.geometry().right() <= win.width()
    alert.later()
    assert not alert.card.isVisible() and alert.chip.isVisible() and "3 Waiting" in alert.chip.text()
    assert alert.chip.geometry().right() <= win.width() - needs_you_alert.MARGIN + 1
    alert.chip.click()
    assert opened == ["waiting"]
    vr.decline_all()
    alert.tick()
    assert not alert.chip.isVisible()  # all answered: nothing left at the top right


def test_the_switches_turn_the_card_and_chime_off(window):
    from PySide6.QtCore import QSettings

    from sprigcast.app import needs_you_alert

    win, vr = window
    QSettings().setValue(needs_you_alert.CARD_KEY, False)
    QSettings().setValue(needs_you_alert.CHIME_KEY, False)
    rung = []
    alert = needs_you_alert.NeedsYouAlert(win, chime=rung.append)
    assert vr.ask("request", "twitch:1", "Fern", "Sing a song", 1)[0]
    alert.tick()
    assert not alert.card.isVisible() and not rung
    assert alert.chip.isVisible()  # the count still shows: it's quiet, not hidden


def test_the_chime_is_soft_and_never_goes_into_the_mixer():
    import inspect

    from sprigcast.app import needs_you_alert

    sound = needs_you_alert.chime_sound()
    assert sound.shape[1] == 2 and abs(sound).max() < 0.5
    source = inspect.getsource(needs_you_alert.play_to_me)
    assert "Monitor(" in source and "mixer" not in source.split('"""')[2]


def test_a_full_header_puts_the_count_on_the_menu_disc_and_first_in_its_menu(window):
    from PySide6.QtWidgets import QMenu, QToolBar, QToolButton, QWidget

    from sprigcast.app import needs_you_alert

    win, vr = window
    bar = QToolBar("Mode")
    bar.setObjectName("modeBar")
    garden = QWidget()
    garden.setFixedSize(200, 30)
    full = QToolButton()
    full.setText("Record")
    full.setFixedSize(680, 30)  # no room after the status pill
    win.menu_button = QToolButton()
    win.menu_button.setFixedSize(38, 38)
    for w in (garden, full, win.menu_button):
        bar.addWidget(w)
    win.addToolBar(bar)
    win.live_side = type("Side", (), {"garden": garden})()
    for _ in range(5):
        _app().processEvents()
    alert = needs_you_alert.NeedsYouAlert(win, chime=lambda d: None)
    assert vr.ask("request", "twitch:1", "Fern", "Sing a song", 1)[0]
    alert.tick()
    alert.later()
    assert not alert.chip.isVisible() and alert.badge.isVisible() and alert.badge.text() == "1"
    disc = win.menu_button.mapTo(win, win.menu_button.rect().topRight())
    assert abs(alert.badge.geometry().right() - disc.x()) <= 6  # on the disc's corner
    menu = QMenu()
    menu.addAction("File")
    alert.menu_entry(menu)
    assert menu.actions()[0].text() == "Waiting for You (1)" and menu.actions()[1].isSeparator()
