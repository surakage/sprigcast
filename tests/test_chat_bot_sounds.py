"""(user 2026-12-20) commands only named viewers can use, and walk-on sounds on a viewer's first line each stream."""

from __future__ import annotations

import pytest

import sprigcast.chat_actions  # noqa: F401 - the real runners first (see test_chat_bot)
from sprigcast import chat_actions, chat_bot
from sprigcast.chat import ChatMessage


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="":
                        lines.append((text, tuple(places))))
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    return lines


def msg(text, user="Penny", platform="twitch", user_id="p", badges=()):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user_id, badges=tuple(badges))


def test_a_command_only_its_viewers_can_use(sent):
    data = chat_bot.defaults()
    data["commands"] = [{"name": "penny", "reply": "Penny is here!", "users": "@Penny, kick:ivy", "places": ["twitch", "kick"],
                         "cooldown_s": 0, "viewer_cooldown_s": 0}]
    saved = chat_bot.save(data, taken={})
    assert saved["commands"][0]["users"] == ["penny", "kick:ivy"]
    assert chat_bot.heard(msg("!penny"), taken={}) == "Penny is here!"
    assert chat_bot.heard(msg("!penny", user="Moss", user_id="m", badges=("moderator",)), taken={}) == ""
    assert chat_bot.heard(msg("!penyn", user="Moss", user_id="m"), taken={}) == ""  # no typo help to it either
    assert chat_bot.heard(msg("!penny", user="Ivy", platform="kick", user_id="i"), taken={}) == "Penny is here!"
    assert chat_bot.heard(msg("!penny", user="Ivy", platform="twitch", user_id="i"), taken={}) == ""
    assert "Only penny, kick:ivy" in chat_bot.try_line("!penny", "twitch", "everyone", "Moss")["why"]


def test_walk_on_sounds_once_a_stream(sent, monkeypatch):
    from sprigcast.core import workers

    played = []
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    monkeypatch.setattr(chat_actions, "sound", lambda message, args, target="": played.append(target))
    live = {"since": 1.0}
    monkeypatch.setattr(chat_bot, "_live_since", lambda: live["since"])
    data = chat_bot.defaults()
    data["walk_ons"] = {"enabled": True, "items": [{"user": "@Penny", "sound": "Penny Horn"},
                                                    {"user": "penny", "platform": "kick", "sound": "Kick Horn"},
                                                    {"user": "", "sound": "x"}]}
    saved = chat_bot.save(data, taken={})
    assert len(saved["walk_ons"]["items"]) == 2 and chat_bot.wanted()
    chat_bot._new_stream_check()
    chat_bot._walk_on(msg("hi"))
    chat_bot._walk_on(msg("hi again"))
    chat_bot._walk_on(msg("hi", platform="kick"))
    chat_bot._walk_on(msg("hi", user="Moss", user_id="m"))
    assert played == ["Penny Horn", "Kick Horn"]
    live["since"] = 2.0  # a new stream: again
    chat_bot._new_stream_check()
    chat_bot._walk_on(msg("back"))
    assert played[-1] == "Penny Horn"
    live["since"] = None
    chat_bot._new_stream_check()
    chat_bot.RUN.walked.clear()
    chat_bot._walk_on(msg("offline"))
    assert len(played) == 3  # offline: nothing
