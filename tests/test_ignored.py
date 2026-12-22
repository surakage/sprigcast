"""The Ignore List (sprigcast/ignored.py): who's on it, the hub's note on each line, and the plugins that skip them."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from sprigcast import community, ignored
from sprigcast.chat import ChatMessage
from sprigcast.events import StreamEvent


@pytest.fixture(autouse=True)
def _list(tmp_path, monkeypatch):
    path = tmp_path / "ignore-list.json"
    monkeypatch.setattr(ignored, "_path", lambda: path)
    monkeypatch.setattr(ignored, "_accounts", lambda now: ({"twitch": "slothbot"}, {"twitch": "suraruisuh"}))
    ignored.forget()
    yield path
    ignored.forget()


def test_known_bots_on_at_first_and_can_be_turned_off():
    assert ignored.why("twitch", "Nightbot") == ignored.BOT
    assert ignored.is_ignored("kick", "@StreamElements")
    ignored.save({"known_bots": False})
    assert not ignored.is_ignored("twitch", "nightbot")


def test_your_bot_always_ignored_everywhere():
    ignored.save({"known_bots": False})
    assert ignored.why("twitch", "SlothBot") == ignored.YOUR_BOT
    assert ignored.why("kick", "slothbot") == ignored.YOUR_BOT  # the same bot name on another place


def test_own_account_only_when_turned_on():
    assert not ignored.is_ignored("twitch", "Suraruisuh")
    assert not ignored.is_ignored("youtube", "Someone", badges=("owner",))
    ignored.save({"own_account": True})
    assert ignored.why("twitch", "Suraruisuh") == ignored.OWN
    assert ignored.why("youtube", "My Channel", badges=("owner",)) == ignored.OWN
    assert not ignored.is_ignored("youtube", "Viewer")


def test_names_for_one_place_or_all(_list):
    assert ignored.add("@PebbleTon_Alt")
    assert ignored.add("kickrelay", "kick")
    assert not ignored.add("pebbleton_alt")  # already there for every place
    assert not ignored.add("bad name!")
    assert ignored.why("youtube", "pebbleton_alt") == ignored.LISTED
    assert ignored.is_ignored("kick", "KickRelay")
    assert not ignored.is_ignored("twitch", "kickrelay")
    ignored.forget()  # read back from the file
    assert [n["name"] for n in ignored.load()["names"]] == ["pebbleton_alt", "kickrelay"]
    assert ignored.remove("kickrelay", "kick")
    assert not ignored.is_ignored("kick", "kickrelay")
    assert _list.exists()


def test_entries_show_your_bots_first():
    ignored.add("someone", "twitch")
    assert ignored.entries() == [{"name": "slothbot", "place": "twitch", "tag": ignored.YOUR_BOT},
                                 {"name": "someone", "place": "twitch", "tag": "added"}]


def test_a_broken_file_starts_fresh(_list):
    _list.write_text("{not json", "utf-8")
    ignored.forget()
    assert ignored.load() == {"known_bots": True, "own_account": False, "names": []}


def test_mark_and_skip():
    bot = ChatMessage("twitch", "Nightbot", "!discord")
    me = ChatMessage("twitch", "Suraruisuh", "!walker 3", badges=("broadcaster",))
    viewer = ChatMessage("twitch", "Viewer", "hi")
    ignored.save({"own_account": True})
    assert ignored.mark(bot) == ignored.BOT and bot.ignored == ignored.BOT
    assert ignored.mark(me) == ignored.OWN
    assert ignored.mark(viewer) == ""
    assert ignored.skip(bot) and ignored.skip(bot, commands=True)
    assert ignored.skip(me) and not ignored.skip(me, commands=True)  # your commands still work
    assert not ignored.skip(viewer)


def test_redemption_by_an_ignored_account_is_refunded(monkeypatch):
    ignored.add("pebbleton_alt")
    settled = []

    class Reward:
        def settle(self, ref, done):
            settled.append((ref, done))

    community.gate_clear()
    event = StreamEvent(kind="redeem", platform="twitch", user="PebbleTon_Alt", ref="r1")
    assert community.gated(event, "first_five", Reward()) == "ignored"
    assert settled == [("r1", False)]
    test = StreamEvent(kind="redeem", platform="twitch", user="PebbleTon_Alt", ref="r2", test=True)
    assert community.gated(test, "first_five", Reward()) == ""  # Simulate still works


def test_walkers_skip_ignored_lines_but_your_royale_opens(monkeypatch):
    from sprigcast import walker_arena
    from sprigcast.store import chat_walkers

    crowd = chat_walkers.Crowd()
    settings = {"royale": True}
    assert chat_walkers.heard(crowd, "twitch:1", "Nightbot", "hello", 0.0, settings, ignored="bot") == "hidden"
    assert not crowd.walkers
    opened = []
    monkeypatch.setattr(walker_arena, "open_royale", lambda *a, **k: opened.append(a[1]) or "royale")
    assert chat_walkers.heard(crowd, "twitch:2", "Me", "!royale 50", 0.0, settings, boss=True, ignored="own") == "royale"
    assert opened == [50] and not crowd.walkers


def test_walkers_old_also_hide_names_move_into_the_list():
    from sprigcast.store import chat_walkers

    chat_walkers._FOLDED.clear()
    assert not chat_walkers.hidden("x", {"hidden_accounts": "oldbot; Another"})
    assert ignored.is_ignored("kick", "oldbot") and ignored.is_ignored("youtube", "another")


def test_chat_on_stream_leaves_ignored_lines_out():
    from sprigcast.chat.feed import Line
    from sprigcast.sources import chat

    shown = ChatMessage("twitch", "Viewer", "hi")
    hidden = ChatMessage("twitch", "Nightbot", "!discord", ignored="bot")
    lines = [Line(shown, 1.0), Line(hidden, 1.0)]
    source = chat.ChatSource.__new__(chat.ChatSource)
    source.settings = {"hide_after": 0}
    assert [line.message.user for line in source._shown_lines(lines, 2.0)] == ["Viewer"]


def test_chat_bot_leaderboard_leaves_ignored_out(monkeypatch):
    from sprigcast import chat_bot

    ledger = {"viewers": {"twitch:1": {"name": "Nightbot", "points": 9, "earned": 9, "month": 9},
                          "twitch:2": {"name": "Viewer", "points": 5, "earned": 5, "month": 5}}}
    monkeypatch.setattr(chat_bot, "_ledger", lambda: ledger)
    assert [row["name"] for row in chat_bot.leaders("month")] == ["Viewer"]


def test_who_marks_each_line_for_the_phones_chat_peek():
    # user 2026-12-22 ("does the chat ignore bot and your own accounts"): viewers only, whatever My Own Account says
    def who(platform, user, badges=()):
        m = ChatMessage(platform, user, "hi", badges=badges)
        ignored.mark(m)
        return ignored.who(m)

    ignored.add("kickrelay", "kick")
    assert who("twitch", "Suraruisuh") == "you"
    assert who("youtube", "My Channel", ("owner",)) == "you"
    assert who("twitch", "SlothBot") == "bot"
    assert who("kick", "Nightbot") == "bot"
    ignored.save({**ignored.load(), "known_bots": False})  # still a bot to the peek, though it counts for plugins
    assert who("kick", "Nightbot") == "bot"
    assert who("kick", "KickRelay") == "listed"
    assert who("twitch", "CozyFern") == "viewer"
    from sprigcast.chat import to_apps

    assert to_apps.line(ChatMessage("twitch", "SlothBot", "hi"))["who"] == "bot"
