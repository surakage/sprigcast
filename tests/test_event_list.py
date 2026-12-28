"""(Petal plugins10, user "Looks good" 12-27) a step that is a list of events: switch, name, message, sound and an
arrow per event; the opened event's title goes back to the list."""

from __future__ import annotations

from types import SimpleNamespace as N

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.source import Source  # noqa: E402

EVENTS = ({"name": "Follow", "on": "follow_on", "text": "follow_text", "sound": "follow_sound",
           "keys": ("follow_volume", "follow_media"), "volume": "follow_volume", "more": ("follow_layout",), "more_words": "Layout", "sample": "twitch:follow"},
          {"name": "Raid", "on": "raid_on", "text": "raid_text", "sound": "raid_sound", "keys": ("raid_volume",)})


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _plugin():
    defaults = {"follow_on": True, "follow_text": "{name} followed!", "follow_sound": "chime", "follow_volume": 80,
                "follow_layout": "card", "follow_media": "", "raid_on": False, "raid_text": "{name} is raiding!", "raid_sound": "",
                "raid_volume": 100, "show_for": 6}
    sounds = (("", "None"), ("chime", "Chime"), ("drums", "Drums"))
    return type("EventTest", (Source,), {
        "__module__": "sprigcast.store.event_test", "kind": "event_test", "defaults": defaults,
        "choices": {"follow_sound": sounds, "raid_sound": sounds, "follow_layout": (("card", "Card"), ("over", "Over"))},
        "ranges": {"follow_volume": (0, 200, 5, "%"), "raid_volume": (0, 200, 5, "%")},
        "steps": (("Twitch", tuple(k for k in defaults if k != "show_for")), ("All Alerts", ("show_for",))),
        "event_lists": {"Twitch": ("Twitch Alerts", EVENTS)}})


def _dialog(cls):
    from sprigcast.app.settings_dialog import SettingsDialog

    defaults = dict(cls.defaults)
    return SettingsDialog("Event Test", defaults, dict(defaults), None, cls=cls,
                          collection=N(scenes=[], sources=[], bloom_key=lambda i: i))


def test_a_step_of_events_is_one_row_each(app):
    d = _dialog(_plugin())
    frame = d.step_cards["Twitch"]
    lists = frame.event_list
    assert [r.words.text() for r in lists.rows] == ["Follow", "Raid"]
    assert frame.title_words.text() == "Twitch Alerts"
    follow = lists.rows[0]
    assert follow.switch is d.fields["follow_on"]  # the event's own switch
    assert follow.text.text() == "{name} followed!"
    assert follow.sound.currentText() == "Chime"
    assert all(p.isHidden() for p in lists.pages)


def test_the_list_boxes_and_the_real_ones_follow_each_other(app):
    d = _dialog(_plugin())
    follow = d.step_cards["Twitch"].event_list.rows[0]
    follow.text.setText("{name} is here")
    assert d.values()["follow_text"] == "{name} is here"
    d.fields["follow_text"].setText("Hello {name}")
    assert follow.text.text() == "Hello {name}"
    follow.sound.setCurrentIndex(2)
    assert d.values()["follow_sound"] == "drums"


def test_an_opened_event_goes_back_by_its_title(app):
    d = _dialog(_plugin())
    lists = d.step_cards["Twitch"].event_list
    lists.rows[0].arrow.click()
    assert lists.shown == 0
    assert lists.list_page.isHidden() and not lists.pages[0].isHidden()
    assert lists.back_link.text().endswith("Twitch Alerts · Follow")
    assert d.preview_focus == "twitch:follow"
    assert "follow_text" in d.rows and "follow_volume" in d.rows
    bar, held = lists.folds[0]
    assert held.isHidden()
    bar.click()
    assert not held.isHidden()
    assert bar.isHidden()  # "More" once: the panel's own bar, whose up chevron folds it again
    lists.back_link.click()
    assert lists.shown is None and not lists.list_page.isHidden()
    assert held.isHidden()  # More folds again
    assert lists.folds[1] is None  # Raid has nothing under More


def test_every_event_key_is_saved(app):
    d = _dialog(_plugin())
    values = d.values()
    for key in _plugin().defaults:
        assert key in values


def test_the_opened_event_has_play_a_file_button_and_more_in_its_own_panel(app):
    from PySide6.QtWidgets import QPushButton

    d = _dialog(_plugin())
    lists = d.step_cards["Twitch"].event_list
    lists.open(0)
    plays = [b for b in lists.pages[0].findChildren(QPushButton) if b.objectName() == "eventPlay"]
    assert len(plays) == 1 and not plays[0].isEnabled()  # "chime" is no file and the plugin names no sound_file
    picks = [b for b in lists.pages[0].findChildren(QPushButton) if b.objectName() == "chooseFile"]
    assert picks and picks[0].text() == "Choose a File"
    d.fields["follow_media"].setText("/tmp/party.gif")
    assert picks[0].text() == "party.gif"
    assert d.values()["follow_media"] == "/tmp/party.gif"
    _bar, held = lists.folds[0]
    assert not lists.pages[0].isAncestorOf(held)  # More: a panel of its own, not more rows under the event's
    assert getattr(d, "mid_scroll", None) is not None  # only the middle scrolls
