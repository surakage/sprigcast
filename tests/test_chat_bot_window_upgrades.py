"""Chat Bot window upgrades (user 2026-12-16, mockups 287/3-6): Also Does sounds, cards and blooms with their own
wait and level, Works In, Test Chat, smarter timed messages, Typo Help, Welcome Back Regulars and command stats."""

from types import SimpleNamespace

import pytest

chat_bot = pytest.importorskip("sprigcast.chat_bot")


@pytest.fixture
def window(monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QWidget

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastChatBotUpTest")
    QSettings().clear()
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_bot, "_bot_tokens", lambda: None)
    from sprigcast import chat_extras

    monkeypatch.setattr(chat_extras, "blooms_on_air", lambda: [("g", "Gameplay")])
    data = chat_bot.defaults()
    data["commands"] = [{"name": "lurk", "reply": "{user} is lurking", "places": ["twitch"]},
                        {"name": "hug", "reply": "hugs!", "places": ["twitch"]}]
    chat_bot.save(data, taken={})
    host = QWidget()
    s = SimpleNamespace
    host.collection = s(
        scenes=[s(id="1", name="Gameplay", kind="show", linked_to=None),
                s(id="2", name="Gameplay (Vertical)", kind="show", linked_to="1"),
                s(id="3", name="Just Chatting", kind="show", linked_to=None),
                s(id="4", name="Cam Sprig", kind="part", linked_to=None)],
        sources=[s(name="Airhorn", kind="media"), s(name="Hype Card", kind="image"), s(name="Mic", kind="audio_input")])

    from sprigcast.app.chat_bot_window import ChatBotWindow

    w = ChatBotWindow(host, run=lambda job, back: back(job(), None))
    yield w
    w._keep_later.stop()
    w.deleteLater()
    host.deleteLater()


def _saved(name):
    return next(c for c in chat_bot.load()["commands"] if c["name"] == name)


def test_garden_names_for_sounds_cards_and_blooms(window):
    assert window.target_names("sound") == ["Airhorn"]
    assert window.target_names("card") == ["Hype Card"]
    assert window.target_names("bloom") == ["Gameplay", "Just Chatting"]  # no twin, no sprig


def test_play_a_sound_with_its_own_wait_and_level(window, monkeypatch):
    window.pick("lurk")
    monkeypatch.setattr(window, "ask_target", lambda kind: "Airhorn")
    index = window.action.findData("sound")
    window.action.setCurrentIndex(index)
    window._action_picked(index)
    assert window.action.itemText(index) == "Play Airhorn"
    window.action_wait.setValue(45)
    window._apply_command()
    assert _saved("lurk")["also"] == [{"kind": "sound", "target": "Airhorn", "cooldown_s": 45, "who": "everyone"}]
    window.pick("hug")
    assert window.action.itemText(index) == "Play a Sound…"
    window.pick("lurk")
    assert window.action.currentData() == "sound" and window.action_wait.value() == 45


def test_nothing_picked_keeps_what_it_was(window, monkeypatch):
    window.pick("lurk")
    monkeypatch.setattr(window, "ask_target", lambda kind: "")
    index = window.action.findData("bloom")
    window.action.setCurrentIndex(index)
    window._action_picked(index)
    assert window.action.currentData() == ""
    assert not window.action_wait.isEnabled()


def test_a_mod_action_starts_moderators_and_nothing_else_clears_it(window):
    window.pick("lurk")
    index = window.action.findData("timeout")
    window.action.setCurrentIndex(index)
    window._action_picked(index)
    assert window.action_for.currentData() == "moderators"
    window._apply_command()
    assert _saved("lurk")["action"] == "timeout" and _saved("lurk")["also"][0]["who"] == "moderators"
    window.action.setCurrentIndex(0)
    window._action_picked(0)
    window._apply_command()
    assert _saved("lurk")["also"] == [] and _saved("lurk")["action"] == ""


def test_works_in_one_bloom(window):
    window.pick("lurk")
    window.works_in.setCurrentIndex(window.works_in.findText("Gameplay"))
    window._apply_command()
    assert _saved("lurk")["blooms"] == ["Gameplay"]
    window.pick("lurk")
    assert window.works_in.currentText() == "Gameplay"


def test_test_chat_shows_the_reply_and_sends_nothing(window, monkeypatch):
    sent = []
    monkeypatch.setattr(chat_bot, "_send_now", lambda *a, **k: sent.append(a))
    window.test_line.setText("!lurk")
    window.test_chat()
    assert "Moplet is lurking" in window.test_reply.text() and not sent
    window.test_line.setText("!nothing")
    window.test_chat()
    assert window.test_reply.text() == "No command matches that line."


def test_timed_and_account_switches_are_kept(window):
    window.skip_used.setChecked(False)
    window.pause_breaks.setChecked(False)
    window.typo_help.setChecked(False)
    window.streak_text.setText("Back again, {user}!")
    window._keep_settings()
    data = chat_bot.load()
    assert data["timed"]["skip_if_used_s"] == 0 and data["timed"]["pause_on_breaks"] is False
    assert data["typo_help"] is False and data["streak"]["text"] == "Back again, {user}!"
    window.streak_on.setChecked(False)
    assert window.streak_text.isHidden()


def test_stats_card_and_turn_off_unused(window, monkeypatch):
    monkeypatch.setattr(chat_bot, "stats", lambda: {"commands": {"lurk": {"used": 3, "top": "twitch"}},
                                                    "timers": {"t1": 2}, "never": ["hug"], "last": {}})
    window.fill_stats()
    assert not window.stats_card.isHidden()
    text = window.stats_lines.text()
    assert "!lurk  3 uses · mostly Twitch" in text and "Never used: !hug" in text
    window._turn_off_unused()
    assert _saved("hug")["enabled"] is False and window.turn_off_unused.isHidden()


def test_no_stats_no_card(window, monkeypatch):
    monkeypatch.setattr(chat_bot, "stats", lambda: {"commands": {}, "timers": {}, "never": ["hug"], "last": {}})
    window.fill_stats()
    assert window.stats_card.isHidden()


def test_a_bloom_can_go_back_after_a_while(window, monkeypatch):
    """(Fir 2026-12-19, 24/7 stream's !tour) Go Back After: shown for a bloom or card only, 0 keeps it."""
    window.pick("lurk")
    assert window.go_back_box.isHidden()
    monkeypatch.setattr(window, "ask_target", lambda kind: "Just Chatting")
    index = window.action.findData("bloom")
    window.action.setCurrentIndex(index)
    window._action_picked(index)
    assert not window.go_back_box.isHidden()
    window.go_back.setValue(45)
    window._apply_command()
    also = _saved("lurk")["also"][0]
    assert also["back_s"] == 45 and also["cooldown_s"] >= 45
    window.pick("hug")
    window.pick("lurk")
    assert window.go_back.value() == 45
    index = window.action.findData("timeout")
    window.action.setCurrentIndex(index)
    window._action_picked(index)
    assert window.go_back_box.isHidden()
    window._apply_command()
    assert "back_s" not in _saved("lurk")["also"][0]


def test_a_filter_is_picked_by_its_leaf_then_its_name(window, monkeypatch):
    """(Fir PR 2091) Also Does: Turn On a Filter, "<source> / <filter>", with Go Back After."""
    s = SimpleNamespace
    window.parent().collection.sources.append(s(name="Cam", kind="camera", filters=[s(name="Prism")],
                                                canvas_filters={"v": [s(name="Blur")]}))
    assert window.target_names("filter") == ["Cam / Blur", "Cam / Prism"]
    window.pick("lurk")
    monkeypatch.setattr(window, "ask_target", lambda kind: "Cam / Prism")
    index = window.action.findData("filter")
    window.action.setCurrentIndex(index)
    window._action_picked(index)
    assert window.action.itemText(index) == "Turn On Cam / Prism" and not window.go_back_box.isHidden()
    window.go_back.setValue(20)
    window._apply_command()
    also = _saved("lurk")["also"][0]
    assert also["kind"] == "filter" and also["target"] == "Cam / Prism" and also["back_s"] == 20


def test_the_editor_is_three_steps_and_more_and_keeps_every_field(window):
    """(0.8 flat, Petal set 14) one page read top to bottom; who, waits, cost and where fold under More. Every field
    of the five tabs it replaces (user 2026-12-20) is still here."""
    from PySide6.QtCore import QSettings

    from sprigcast.app.chat_bot_window import MORE_OPEN

    window.pick("lurk")
    for name in ("name", "aliases", "says", "says_wait", "write_button", "send_as", "action", "play_sound",
                 "action_wait", "action_for", "go_back", "who", "works_in", "only_users", "wait_all", "wait_one",
                 "cost", "where", "group", "test_line", "test_who", "test_button", "delete_button", "apply_button"):
        assert getattr(window, name).window() is window, name
    assert window.more_words.text() == "Everyone  ·  Waits 30 sec  ·  Every Bloom"
    assert window.more_box.isHidden() and not window.name.isHidden()
    window.more_fold.click()
    assert not window.more_box.isHidden() and QSettings().value(MORE_OPEN, False, type=bool)
    window.wait_all.setValue(45)
    assert "Waits 45 sec" in window.more_words.text()
    # the editor's own switch turns the command, and its row in the list follows
    assert window.edit_on.isChecked() and window.rows["lurk"].on.isChecked()
    window.edit_on.setChecked(False)
    assert _saved("lurk")["enabled"] is False and not window.rows["lurk"].on.isChecked()


def test_only_these_viewers_saves_and_shows_again(window):
    window.pick("lurk")
    window.only_users.setText("Penny, @kick:Ivy  moss")
    window._apply_command()
    assert _saved("lurk")["users"] == ["penny", "kick:ivy", "moss"]
    window.pick("hug")
    assert window.only_users.text() == ""
    window.pick("lurk")
    assert window.only_users.text() == "penny, kick:ivy, moss"


def test_the_speaker_tile_makes_a_sound_command(window, monkeypatch):
    window.pick("hug")
    monkeypatch.setattr(window, "ask_target", lambda kind: "Airhorn" if kind == "sound" else "")
    window._quick_sound()
    assert window.action.currentData() == "sound"
    window._apply_command()
    assert _saved("hug")["also"][0]["kind"] == "sound" and _saved("hug")["also"][0]["target"] == "Airhorn"


def test_walk_ons_rows_save_whole_ones(window):
    window.show_page([k for k, _w in __import__("sprigcast.app.chat_bot_window", fromlist=["PAGES"]).PAGES]
                     .index("walkons"))
    window.walk_on.setChecked(True)
    window._add_walk_row({"user": "Penny", "platform": "kick", "sound": "Airhorn"})
    window._add_walk_row({"user": "", "platform": "", "sound": "Airhorn"})  # no name yet: not kept
    window._keep_settings()
    walk = chat_bot.load()["walk_ons"]
    assert walk["enabled"] is True
    assert walk["items"] == [{"user": "penny", "platform": "kick", "sound": "Airhorn"}]
    window._fill_walk_ons()
    lines = window._walk_lines()
    assert len(lines) == 1 and lines[0].sound.currentData() == "Airhorn" and lines[0].place.currentData() == "kick"


def test_what_the_ai_took_over_says_so(window):
    """(user 2026-12-22 "main thing is to not have overlaps") one sender per message, and both windows agree on it."""
    from sprigcast import chat_ai

    window.first_on.setChecked(False)
    assert window.first_on.isEnabled() and window.first_ai.isHidden()
    chat_ai.save({"enabled": True, "provider": "openai", "places": list(chat_bot.SAY_PLACES),
                  "voice": {"enabled": True, **dict.fromkeys(chat_ai.THANKS, False)}})
    window._fill_account()
    assert not window.first_ai.isHidden() and "The AI sends this" in window.first_ai.text()
    assert window.first_on.isEnabled()  # on or off, whoever sends it
    assert window.thanks_on.isEnabled() and window.thanks_ai.isHidden()
    chat_ai.save({"enabled": False})
    window._fill_account()
    assert window.first_on.isEnabled() and window.first_ai.isHidden() and window.first_text.isHidden()
