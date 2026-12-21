"""Chat levels (chat_levels.py + chat_bot, user 2026-12-20): XP beside the points per place, level-up messages,
titles before the name in the bot's replies, XP from games and plugins, never for bots or you, Twitch VIP at a level."""

from __future__ import annotations

import pytest

import sprigcast.chat_actions  # noqa: F401 - the real runners first (see test_chat_bot)
from sprigcast import chat_bot, chat_levels
from sprigcast.chat import ChatMessage


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="":
                        lines.append((text, tuple(places))))
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 0.0)
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_bot, "bot_names", lambda: {"sproutbot"})
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "streamer")
    return lines


def msg(text, user="Fern", platform="twitch", user_id="f", badges=()):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user_id, badges=tuple(badges))


def _levels(places=None, **changes):
    data = chat_bot.defaults()
    platforms = data["levels"]["platforms"]
    for key in ("text", "title_text", "vip_level", "announce"):
        if key in changes:
            value = changes.pop(key)
            for name, place in platforms.items():
                if key != "vip_level" or name == "twitch":
                    place[key] = value
    for name, place in platforms.items():
        place["enabled"] = places is None or name in places
    data["levels"].update(enabled=True, **changes)
    return chat_bot.save(data, taken={})


def test_the_level_math_and_titles():
    s = chat_levels.clean({"base": 100, "growth": 50})
    assert [chat_levels.level_of(x, s) for x in (0, 99, 100, 249, 250, 450)] == [0, 0, 1, 1, 2, 3]
    assert chat_levels.progress(260, s) == {"level": 2, "into": 10, "next": 200}
    assert chat_levels.title_for(4, s) == "" and chat_levels.title_for(12, s) == "Sprout"
    assert chat_levels.new_title(9, 10, s) == "Sprout" and chat_levels.new_title(10, 11, s) == ""
    odd = chat_levels.clean({"titles": [{"level": 3, "title": "  Big   Fan "}, {"level": 3, "title": "dup"}, "x"],
                             "level_word": "!Rank"})
    assert odd["titles"] == [{"level": 3, "title": "Big Fan"}] and odd["level_word"] == "rank"


def test_chat_gives_xp_once_a_gap_levels_up_and_titles_go_before_the_name(sent):
    _levels(per_message=60, message_gap_s=60, base=100, growth=0,
            titles=[{"level": 2, "title": "Sprout"}], text="{user} is level {level}!")
    fern = msg("hello")
    chat_bot._chatted(fern, 0.0)
    chat_bot._chatted(fern, 10.0)  # within the gap: nothing
    assert chat_bot.xp_of("twitch:f") == 60 and sent == []
    chat_bot._chatted(fern, 70.0)
    assert chat_bot.xp_of("twitch:f") == 120 and sent == [("Fern is level 1!", ("twitch",))]
    chat_bot._chatted(fern, 140.0)
    chat_bot._chatted(fern, 210.0)  # 240 XP: level 2, the Sprout title
    assert sent[-1] == ("🌱 Sprout Fern reached level 2 and is now a Sprout!", ("twitch",))
    assert chat_bot.heard(msg("!level"), taken={}) == "Sprout Fern is level 2 (40/100 XP to the next)."
    data = chat_bot.load()
    data["commands"] = [{"name": "hi", "reply": "Hello {user}!", "cooldown_s": 0, "viewer_cooldown_s": 0}]
    chat_bot.save(data, taken={})
    assert chat_bot.heard(msg("!hi"), taken={}) == "Hello Sprout Fern!"
    assert chat_bot.heard(msg("!hi", user="Moss", user_id="m"), taken={}) == "Hello Moss!"


def test_each_place_its_own_and_never_bots_or_you(sent):
    _levels(per_message=10, message_gap_s=0)
    chat_bot._chatted(msg("hi", platform="kick", user_id="f"), 0.0)
    chat_bot._chatted(msg("hi", platform="twitch", user_id="f"), 0.0)
    chat_bot._chatted(msg("hi", user="SproutBot", user_id="sproutbot"), 0.0)
    chat_bot._chatted(msg("hi", user="Streamer", user_id="streamer"), 0.0)
    assert chat_bot.xp_of("kick:f") == 10 and chat_bot.xp_of("twitch:f") == 10
    assert chat_bot.xp_of("twitch:sproutbot") == 0 and chat_bot.xp_of("twitch:streamer") == 0
    _levels(per_message=10, message_gap_s=0, places=["twitch"])
    chat_bot._chatted(msg("hi", platform="kick", user_id="f"), 1.0)
    assert chat_bot.xp_of("kick:f") == 10  # Kick not counted now


def test_watching_games_and_plugins_give_xp(sent):
    data = chat_bot.defaults()
    data["levels"].update(enabled=True, per_message=0, per_watch=20, per_reward=7)
    data["points"].update(enabled=True, amount=0, per_message=0)
    chat_bot.save(data, taken={})
    chat_bot._chatted(msg("hi"), 0.0)
    chat_bot._earn(0.0)
    chat_bot._earn(300.0)
    assert chat_bot.xp_of("twitch:f") == 20
    chat_bot.reward("twitch:f", 5, "Fern", "First Five")
    assert chat_bot.xp_of("twitch:f") == 27


def test_vip_at_a_level_on_twitch_once(sent, monkeypatch):
    from sprigcast.core import workers
    from sprigcast.output import twitch_auth

    calls = []
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    monkeypatch.setattr(twitch_auth, "helix_send", lambda method, path_for, body=None, scope=None: calls.append(
        (method, path_for("me"), scope)))
    _levels(per_message=100, message_gap_s=0, base=100, growth=0, vip_level=2)
    for at in range(4):
        chat_bot._chatted(msg("hi", user_id="123"), float(at))
        chat_bot._chatted(msg("hi", platform="kick", user_id="123"), float(at))
    assert calls == [("POST", "/channels/vips?broadcaster_id=me&user_id=123", twitch_auth.VIPS_SCOPE)]


def test_your_own_level_command_wins(sent):
    data = chat_bot.defaults()
    data["commands"] = [{"name": "level", "reply": "mine", "cooldown_s": 0, "viewer_cooldown_s": 0}]
    data["levels"].update(enabled=True)
    chat_bot.save(data, taken={})
    assert chat_bot.heard(msg("!level"), taken={}) == "mine"


def test_each_place_has_its_own_tab_and_vip_is_twitch_only():
    s = chat_levels.clean({"enabled": True, "platforms": {"kick": {"enabled": False, "text": "Kick {level}",
                                                                   "vip_level": 9},
                                                          "twitch": {"vip_level": 25}}})
    assert s["places"] == ["twitch", "youtube"] and s["platforms"]["kick"]["text"] == "Kick {level}"
    assert "vip_level" not in s["platforms"]["kick"] and "vip_level" not in s["platforms"]["youtube"]
    assert s["platforms"]["twitch"]["vip_level"] == 25
    assert chat_levels.clean({})["platforms"]["twitch"]["vip_level"] == 0  # VIP only once you pick a level


def test_total_is_every_step_added_up():
    """Dew, 0.7 test build 1: the window put one step (need) under "Total to reach"."""
    setting = chat_levels.defaults()
    assert [chat_levels.total(n, setting) for n in (2, 5, 10)] == [250, 1000, 3250]
    assert all(chat_levels.level_of(chat_levels.total(n, setting), setting) == n for n in (1, 2, 5, 10, 30))
    assert chat_levels.total(0, setting) == 0
