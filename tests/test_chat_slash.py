"""Slash commands in the Chat panel's send box (chat/slash.py, user 2026-12-19): each site's own call, never words."""

from __future__ import annotations

import pytest

from sprigcast.chat import ChatMessage, moderation, slash
from sprigcast.chat.feed import FEED
from sprigcast.output import twitch_auth


@pytest.fixture
def calls(monkeypatch):
    done = []
    monkeypatch.setattr(twitch_auth, "moderate", lambda channel, action, **kw: done.append(("mod", action, kw)))
    monkeypatch.setattr(twitch_auth, "clear_chat", lambda channel: done.append(("clear", channel)))
    monkeypatch.setattr(twitch_auth, "set_chat_settings", lambda channel, body: done.append(("settings", body)))
    monkeypatch.setattr(twitch_auth, "set_chat_mode", lambda channel, mode, on: done.append(("mode", mode, on)))
    monkeypatch.setattr(twitch_auth, "helix_send",
                        lambda method, path_for, body=None, scope=None, **kw: done.append(
                            ("helix", method, path_for("1"), body, scope)))
    monkeypatch.setattr(twitch_auth, "twitch_channel", lambda name: {"id": "99", "login": name})
    monkeypatch.setattr(moderation, "act", lambda platform, channel, action, **kw: done.append(
        (platform, action, kw)))
    monkeypatch.setattr(moderation, "unban", lambda platform, channel, **kw: done.append((platform, "unban", kw)))
    return done


@pytest.fixture(autouse=True)
def feed():
    FEED.clear()
    yield
    FEED.clear()


def test_what_counts_as_a_command():
    assert slash.parse("hello") is None
    assert slash.parse("//clear") is None and slash.plain("//clear") == "/clear"
    assert slash.parse("/ban @Moss spam").name == "ban"
    assert slash.parse("/so moss").name == "shoutout"
    assert slash.seconds_of("10m", 0) == 600 and slash.seconds_of("90", 0) == 90 and slash.seconds_of("x", 0) is None
    assert slash.seconds_of("", 30) == 30


def test_twitch_runs_each_command_through_its_api(calls):
    sends = [("twitch", "suraruisuh")]
    assert slash.run(slash.parse("/clear"), sends) == ("Twitch: chat cleared.", False)
    slash.run(slash.parse("/slow 500"), sends)
    assert calls[-1] == ("settings", {"slow_mode": True, "slow_mode_wait_time": 120})  # Twitch's longest
    slash.run(slash.parse("/followers 10m"), sends)
    assert calls[-1] == ("settings", {"follower_mode": True, "follower_mode_duration": 10})
    slash.run(slash.parse("/timeout @Moss 5m"), sends)
    assert calls[-1] == ("mod", "timeout", {"user_id": "99", "seconds": 300})
    slash.run(slash.parse("/shield"), sends)
    assert calls[-1] == ("mode", "shield", True)
    slash.run(slash.parse("/vip moss"), sends)
    assert calls[-1][:3] == ("helix", "POST", "/channels/vips?broadcaster_id=1&user_id=99")
    note, bad = slash.run(slash.parse("/announce"), sends)
    assert bad and "type what to announce" in note


def test_a_place_that_cant_says_so_and_nothing_goes_into_chat(calls, monkeypatch):
    FEED.push(ChatMessage(platform="kick", user="Moss", text="hi", user_id="42"))
    sends = [("twitch", "suraruisuh"), ("kick", "suraruisuh"), ("youtube", "vid")]
    note, bad = slash.run(slash.parse("/clear"), sends)
    assert bad and note.startswith("Twitch: chat cleared") and "Kick can't" in note and "YouTube can't" in note
    slash.run(slash.parse("/ban moss"), [("kick", "suraruisuh")])
    assert calls[-1] == ("kick", "ban", {"user_id": "42", "seconds": 0})  # found from chat
    note, bad = slash.run(slash.parse("/ban nobody"), [("youtube", "vid")])
    assert bad and "hasn't chatted on YouTube lately" in note
    note, bad = slash.run(slash.parse("/dance"), sends)
    assert bad and "isn't a chat command" in note and "//dance" in note
    note, bad = slash.run(slash.parse("/ban"), sends)
    assert bad and "needs a name" in note


def test_new_twitch_permissions_are_asked_for():
    for scope in (twitch_auth.ANNOUNCE_SCOPE, twitch_auth.MODERATORS_SCOPE, twitch_auth.VIPS_SCOPE):
        assert scope in twitch_auth.SCOPES.split()
