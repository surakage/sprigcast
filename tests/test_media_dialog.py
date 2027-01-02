"""The media settings card: real settings, no helper text, and sound files show their own rows."""

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_a_video_keeps_and_returns_its_settings(app):
    from sprigcast.app.media_dialog import MediaDialog

    d = MediaDialog("Clip", {"path": "C:/v/clip.webm", "restart_on_show": False, "clear_on_end": True,
                             "speed": 1.5, "volume_db": -9.0, "monitor": "only", "hw_decode": True, "group": "x"})
    d.show()
    values = d.values()
    assert values == {"path": "C:/v/clip.webm", "loop": False, "restart_on_show": False, "clear_on_end": True,
                      "play_on_start": False, "speed": 1.5, "hw_decode": True, "volume_db": -9.0, "muted": False,
                      "monitor": "only"}
    assert d.rows["shown"][1].isVisible() and not d.rows["play_on_start"][1].isVisible()
    assert d.shown.chip("hand").isVisible()  # a video can wait for Play (Maple, Mac build 21 reward clips)
    d.shown.chip("hand").click()
    assert d.values()["plays"] == "hand" and d.values()["restart_on_show"] is True
    d.shown.chip(False).click()
    d.switches["loop"].setChecked(True)
    assert not d.ends.isEnabled()  # a loop never ends
    d.speed.chip(2.0).click()
    d.hear.chip(True).click()
    assert d.values()["speed"] == 2.0 and d.values()["monitor"] is True


def test_a_sound_file_shows_its_plays_choice_not_picture_rows(app):
    """(user 2026-12-16) a sound file's Play at launch is the Plays choice's "When SprigCast Opens" now."""
    from sprigcast.app.media_dialog import MediaDialog

    d = MediaDialog("Ding", {"path": "C:/s/ding.mp3", "play_on_start": True})
    d.show()
    assert d.rows["plays"][1].isVisible() and not d.rows["play_on_start"][1].isVisible()
    assert d.values()["plays"] == "open" and d.values()["play_on_start"]
    assert not d.rows["ends"][1].isVisible() and not d.rows["hw_decode"][1].isVisible()


def test_an_odd_speed_from_the_api_is_kept(app):
    from sprigcast.app.media_dialog import MediaDialog

    assert MediaDialog("Clip", {"path": "a.mp4", "speed": 3.0}).values()["speed"] == 3.0


def test_a_sound_file_picks_its_blooms_and_back_on_air(app):
    """User 2026-12-19: Starting Soon music had to be played by hand. Plays In (the strip's picks) is in the sound
    file's settings, and With Its Bloom shows Back On Air (OBS's "Restart playback when source becomes active")."""
    from sprigcast.app.media_dialog import MediaDialog

    blooms = [("soon", "Starting Soon"), ("game", "Gaming"), ("brb", "Be Right Back")]
    d = MediaDialog("Music", {"path": "C:/s/lofi.mp3", "blooms": ["soon", "gone"], "restart_on_show": False},
                    sound_blooms=blooms)
    d.show()
    assert d.rows["plays_on"][1].isVisible() and d.rows["shown"][1].isVisible()
    assert d.rows["shown"][0].text() == "Back On Air" and d.plays_on.text() == "Starting Soon"
    assert d.values()["blooms"] == ["soon"] and d.values()["restart_on_show"] is False  # a deleted bloom drops out
    d._fill_plays_on()
    ticks = {a.text(): a for a in d.plays_on_menu.actions() if a.isCheckable()}
    ticks["Be Right Back"].setChecked(True)
    assert d.values()["blooms"] == ["soon", "brb"] and d.plays_on.text() == "2 Blooms"
    ticks["Gaming"].setChecked(True)
    assert d.values()["blooms"] == []  # every bloom ticked: the same as Every Bloom
    d.plays.chip("hand").click()
    assert not d.rows["shown"][1].isVisible() and d.rows["plays_on"][1].isVisible()  # by hand: no Back On Air
    assert "blooms" not in MediaDialog("Music", {"path": "C:/s/lofi.mp3", "blooms": ["soon"]}).values()


def test_a_sound_files_settings_play_pause_and_stop_it(app):
    """User 2026-12-19: "add the play pause in the settings as well so you can play it from live or pause or stop it"."""
    from sprigcast.app.media_dialog import MediaDialog

    asked = []
    state = {"state": "stopped", "position": 0.0, "duration": 180.0}

    def on_media(what):
        asked.append(what)
        if what == "toggle":
            state["state"] = "paused" if state["state"] == "playing" else "playing"
        elif what == "stop":
            state.update(state="stopped", position=0.0)
        elif what == "restart":
            state.update(state="playing", position=0.0)
        return dict(state)

    d = MediaDialog("Music", {"path": "C:/s/lofi.mp3"}, only="sound", on_media=on_media)
    assert d.now.text() == "Stopped" and not d.media_buttons["stop"].isEnabled()
    d.media_buttons["toggle"].click()
    assert d.now.text() == "Playing · 0:00 of 3:00" and d.media_buttons["toggle"].toolTip() == "Pause"
    state["position"] = 83.0
    d.media_buttons["toggle"].click()
    assert d.now.text() == "Paused · 1:23 of 3:00"
    d.media_buttons["stop"].click()
    assert d.now.text() == "Stopped" and asked[-1] == "stop"
    d.media_buttons["restart"].click()
    assert asked[-1] == "restart" and d.now.text().startswith("Playing")
    d._media_timer.stop()
    none = MediaDialog("Music", {"path": "C:/s/lofi.mp3"}, only="sound", on_media=lambda what: None)
    assert none.now.text() == "Save first, then play it from here." and not none.media_buttons["toggle"].isEnabled()
    none._media_timer.stop()
    assert MediaDialog("Clip", {"path": "C:/v/a.mp4"}, on_media=on_media).now is None  # a video: its own controls


def test_now_playing_stops_asking_once_its_window_is_gone(app):
    """(Dew, build 22) a sound file's parts sit in its sound settings window: closing that window deleted the
    buttons, and the 500 ms timer kept asking ("QPushButton already deleted") until SprigCast closed."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QWidget

    from sprigcast.app.media_dialog import MediaDialog

    asked = []
    parts = MediaDialog("Music", {"path": "C:/s/lofi.mp3"}, only="sound",
                        on_media=lambda what: asked.append(what) or {"state": "playing", "position": 1.0})
    holder = QWidget()
    parts.now_section.setParent(holder)  # moved into the other window, as main_window does
    holder.show()
    parts._media_tick()
    assert asked[-1] == "info"
    holder.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not parts._media_timer.isActive()
    asked.clear()
    parts._media_tick()
    parts.show_media({"state": "playing"})  # no RuntimeError
    assert asked == []


def test_a_wrapping_pill_goes_on_in_a_second_line(app):
    """(Dew G14) French Blocked Words at 1024: the Then pill was wider than its row and its picks lay over each other."""
    from sprigcast.app.media_dialog import Choice

    words = [(str(n), f"A long pick number {n}") for n in range(6)]
    pill = Choice(words, "0", pill=True, stretch=False, wrap=True)
    one_line = pill.sizeHint().width()
    pill.resize(one_line, pill.sizeHint().height())
    pill.show()
    app.processEvents()
    tall = pill.height()
    pill.resize(one_line // 2, tall)
    app.processEvents()
    assert pill.height() > tall
    chips = pill.group.buttons()
    for a, b in zip(chips, chips[1:]):
        if a.y() == b.y():
            assert a.geometry().right() < b.geometry().left()  # apart, never over the next
    assert all(chip.geometry().right() <= pill.width() for chip in chips)
    pill.deleteLater()
