"""A chat command's box shows one "!" and keeps what's saved as it was (Petal 12-31)."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def app():
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


def _shown(box) -> str:
    from PySide6.QtWidgets import QLineEdit

    return ("" if box.mark.isHidden() else "!") + QLineEdit.text(box)


@pytest.mark.parametrize("value, default, shown", [
    ("quiz", "quiz", "!quiz"), ("!quiz", "quiz", "!quiz"), ("!tts", "!tts", "!tts"), ("tts", "!tts", "tts"),
    ("", "quiz", "!")])
def test_one_mark_shows_and_what_was_saved_stays(value, default, shown):
    from sprigcast.app.command_box import CommandBox

    box = CommandBox(value, default)
    assert _shown(box) == shown and box.text() == value


def test_a_mark_typed_or_pasted_is_the_one_already_there():
    from PySide6.QtWidgets import QLineEdit

    from sprigcast.app.command_box import CommandBox

    for default, kept in (("quiz", "trivia"), ("!tts", "!trivia")):
        box = CommandBox(default, default)
        box.selectAll()
        box.insert("!trivia")
        assert QLineEdit.text(box) == "trivia" and box.text() == kept
        box.setCursorPosition(0)
        box.insert("!!")
        assert QLineEdit.text(box) == "trivia" and box.cursorPosition() == 0
        box.selectAll()
        box.insert("")
        assert box.text() == ""


def test_each_weights_chance():
    from sprigcast.app.plugin_steps import chance_words

    assert chance_words([55, 30, 12, 3]) == ["55%", "30%", "12%", "3%"]
    assert chance_words([1000, 0, 0, 1]) == ["99%", "0%", "0%", "<1%"]
    assert chance_words([0, 0]) == ["", ""] and chance_words([5, 0]) == ["100%", "0%"]


def test_critter_catch_says_the_chances_and_how_each_chat_plays(monkeypatch):
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import critter_catch as cc

    monkeypatch.setattr("sprigcast.app.shown_places.signed_in", set)
    cls = cc.CritterCatchSource
    had = {**cls.defaults, "common_share": 100, "uncommon_share": 100, "rare_share": 100, "guardian_share": 100}
    dialog = SettingsDialog("Critter Catch", dict(cls.defaults), had, None, cls=cls)
    from sprigcast.app.plugin_steps import _unit_of

    words = {k: _unit_of(dialog.fields[k]) for k in cls.chances}
    assert {w.text() for w in words.values()} == {"25%"}
    dialog.fields["guardians"].setChecked(False)  # off: they count for nothing
    assert words["guardian_share"].text() == "0%" and words["rare_share"].text() == "33%"
    dialog.fields["common_share"].setValue(0)
    assert words["common_share"].text() == "0%" and words["rare_share"].text() == "50%"
    assert dialog.values()["rare_share"] == 100  # the weights are kept
    dialog.close()
    monkeypatch.setattr(cc, "shop_open", lambda *_a: False)
    say = lambda key, **s: cls.place_notes[key]({**cls.defaults, **s})  # noqa: E731
    assert say("twitch_typed", jar_reward_id="a") == "By Rewards"
    assert say("twitch_typed", **{f"{j}_reward_id": "" for j in cc.JARS}) == "!catch, No Reward Set"  # chat types it
    assert say("twitch_typed", jar_reward_id="a", twitch_typed=True, command="!grab") == "!grab"
    assert say("kick_typed", kick_jar_reward_id="a") == "By Rewards" and say("kick_typed", kick_typed=True) == "!catch"
    assert say("kick_typed", **{f"kick_{j}_reward_id": "" for j in cc.JARS}) == "Off"
    assert say("chat_throws") == "!catch"
    # (Dew's overnight check) Kick's switch is off there, yet Chat Bot Points let its chat type it: the card says why
    monkeypatch.setattr(cc, "shop_open", lambda *_a: True)
    assert say("kick_typed") == "!catch, with Points" and say("kick_typed", kick_typed=True) == "!catch"
