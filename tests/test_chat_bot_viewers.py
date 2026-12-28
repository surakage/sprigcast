"""Earn More multipliers, more kinds of points, and each viewer's stats (watch time, lines, first seen)."""

from __future__ import annotations

import pytest

from sprigcast import chat_bot
from sprigcast.chat import ChatMessage


@pytest.fixture
def bot(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(text))
    monkeypatch.setattr(chat_bot, "owners", lambda: {"twitch": "twitch:me", "kick": "kick:me"})
    monkeypatch.setattr(chat_bot, "_viewers_live", lambda: True)
    chat_bot.RUN.reset()
    data = chat_bot.defaults()
    data["points"].update(enabled=True, per_message=2, amount=10, every_min=5,
                          earn_more={"subscribers": 2, "vips": 3, "moderators": 99},
                          extra=[{"name": "Gems", "per_message": 1, "amount": 5}, {"name": "Gems"}, {"name": "!!"},
                                 {"name": "Star Dust", "word": "points"}, {"name": "Tokens", "word": "tok"}])
    chat_bot.save(data, taken={})
    return lines


def msg(text, user="Fern", badges=(), platform="twitch"):
    return ChatMessage(platform=platform, user=user, text=text, badges=tuple(badges), user_id=user.lower())


def test_settings_are_tidied(bot):
    points = chat_bot.load()["points"]
    assert points["earn_more"] == {"subscribers": 2, "vips": 3, "moderators": chat_bot.EARN_MORE_MOST}
    assert [(k["key"], k["word"]) for k in points["extra"]] == [("gems", "gems"), ("tokens", "tok")]  # no doubles
    assert points["stats_word"] == "watchtime"


def test_subscribers_and_vips_earn_more_of_every_kind(bot):
    chat_bot._chatted(msg("hi", "Plain"), 0.0)
    chat_bot._chatted(msg("hi", "Sub", ("subscriber",)), 0.0)
    chat_bot._chatted(msg("hi", "Both", ("subscriber", "vip")), 0.0)
    assert [chat_bot.points_of(f"twitch:{n}") for n in ("plain", "sub", "both")] == [2, 4, 6]
    assert [chat_bot.extra_of(f"twitch:{n}", "gems") for n in ("plain", "sub", "both")] == [1, 2, 3]
    chat_bot._earn(0.0)
    chat_bot._earn(301.0)  # the points clock: 10 each, times their Earn More
    assert [chat_bot.points_of(f"twitch:{n}") for n in ("plain", "sub", "both")] == [12, 24, 36]
    assert chat_bot.extra_of("twitch:both", "gems") == 3 + 15


def test_an_extra_kind_has_its_own_word_and_a_command_can_cost_it(bot):
    chat_bot._chatted(msg("hi"), 0.0)
    assert chat_bot.heard(msg("!gems")) == "Fern has 1 Gems."
    assert chat_bot.heard(msg("!gems give Fern 50")) == ""  # a viewer can't
    assert chat_bot.heard(msg("!gems give Fern 50", "Mod", ("moderator",))) == "Fern now has 51 Gems."
    assert chat_bot.heard(msg("!gems give Fern", "Mod", ("moderator",))) == "Use !gems give @name amount"
    assert chat_bot.heard(msg("!gems @Nobody")) == "No Gems yet for Nobody."
    data = chat_bot.load()
    data["commands"] = [{"name": "shine", "reply": "{user} shines ✨", "cost": 40, "cost_kind": "gems",
                         "cooldown_s": 0, "viewer_cooldown_s": 0}]
    chat_bot.save(data, taken={})
    before = chat_bot.points_of("twitch:fern")
    assert chat_bot.heard(msg("!shine")) == "Fern shines ✨" and chat_bot.extra_of("twitch:fern", "gems") == 11
    assert chat_bot.heard(msg("!shine")) == "Fern, !shine costs 40 Gems (you have 11)."
    assert chat_bot.points_of("twitch:fern") == before  # the main points weren't touched


def test_each_viewers_lines_watch_time_and_first_seen_are_kept(bot, monkeypatch):
    clock = [1_800_000_000]
    monkeypatch.setattr(chat_bot.time, "time", lambda: clock[0])
    for _ in range(3):
        chat_bot._chatted(msg("hello"), 0.0)
    chat_bot._earn(0.0)
    clock[0] += 300
    chat_bot._earn(301.0)
    clock[0] += 300
    chat_bot._earn(602.0)
    stats = chat_bot.viewer_stats("twitch:fern")
    assert (stats["lines"], stats["watch_min"], stats["first"], stats["last"]) == (3, 10, 1_800_000_000, 1_800_000_600)
    assert stats["extra"] == {"gems": 3 + 10} and stats["name"] == "Fern" and chat_bot.viewer_stats("twitch:x") is None
    said = chat_bot.heard(msg("!watchtime"))
    assert said.startswith("Fern has watched for 10 min and typed 3 lines (here since ")
    assert chat_bot.heard(msg("!watchtime @Nobody")) == "Nothing yet for Nobody."
    assert chat_bot._watched(135) == "2 h 15 min"
    kept = chat_bot._row(chat_bot._ledger()["viewers"]["twitch:fern"])  # what the file keeps and loads again
    assert kept["lines"] == 3 and kept["watch_min"] == 10 and kept["extra"] == {"gems": 13}
    assert "lines" not in chat_bot._row({"name": "Old", "points": 5})  # rows from before: nothing added
