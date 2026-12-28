"""Counters for anything (chat_counters.py) and the viewer queue (chat_queue.py), in chat through the Chat Bot."""

from __future__ import annotations

import pytest

from sprigcast import chat_bot, chat_counters, chat_queue
from sprigcast.chat import ChatMessage


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(text))
    monkeypatch.setitem(chat_counters._ONE, "it", chat_counters.Counters(path=None))
    queue = chat_queue.Queue(path=None)
    queue.apply(enabled=True)
    monkeypatch.setitem(chat_queue._ONE, "it", queue)
    chat_bot.RUN.reset()
    chat_bot.save(chat_bot.defaults(), taken={})
    return lines


def msg(text, user="Fern", badges=(), platform="twitch", user_id=""):
    return ChatMessage(platform=platform, user=user, text=text, badges=tuple(badges), user_id=user_id or user.lower())


MOD = {"user": "Mod", "badges": ("moderator",)}


def test_moderators_make_and_change_counters_and_everyone_reads_them(sent):
    assert chat_bot.heard(msg("!count add wins")) == ""  # a viewer can't
    assert chat_bot.heard(msg("!count add wins", **MOD)) == "Counter wins added."
    assert chat_bot.heard(msg("!count wins +1", **MOD)) == "wins: 1"
    assert chat_bot.heard(msg("!count wins +", **MOD)) == "wins: 2"
    assert chat_bot.heard(msg("!count wins +10", **MOD)) == "wins: 12"
    assert chat_bot.heard(msg("!count wins -2", **MOD)) == "wins: 10"
    assert chat_bot.heard(msg("!count wins +1")) == "wins: 10"  # a viewer only reads it
    assert chat_bot.heard(msg("!count wins set 1500", **MOD)) == "wins: 1,500"
    assert chat_bot.heard(msg("!count wins -9999", **MOD)) == "wins: 0"  # never below 0
    assert chat_bot.heard(msg("!count wins banana", **MOD)).startswith("Try !count wins +1")
    assert chat_bot.heard(msg("!count nothing")) == "" and "no nothing counter" in chat_bot.heard(msg("!count nothing", **MOD))
    assert chat_bot.heard(msg("!count add wins", **MOD)) == "There's a wins counter already."
    assert "letters, numbers" in chat_bot.heard(msg("!count add b@d!", **MOD))
    chat_bot.heard(msg("!count add falls", **MOD))
    chat_bot.heard(msg("!count falls +3", **MOD))
    assert chat_bot.heard(msg("!counts")) == "falls: 3 | wins: 0" and sent[-1] == "falls: 3 | wins: 0"
    assert chat_bot.heard(msg("!count remove falls", **MOD)) == "Counter falls removed."


def test_a_reply_shows_a_counter_and_your_own_count_command_wins(sent):
    chat_counters.one().add("wins")
    chat_counters.one().change("wins", by=7)
    data = chat_bot.defaults()
    data["commands"] = [{"name": "record", "reply": "{count:wins} wins, {count:nothing} left as typed"},
                        {"name": "count", "reply": "my own count command"}]
    chat_bot.save(data, taken={})
    assert chat_bot.heard(msg("!record")) == "7 wins, {count:nothing} left as typed"
    assert chat_bot.heard(msg("!count wins")) == "my own count command"


def test_monthly_counters_start_over_and_the_file_backs_up_and_clears(tmp_path):
    month = ["2026-12"]
    book = chat_counters.Counters(path=tmp_path / "counters.json", month=lambda: month[0])
    book.add("monthly-wins", monthly=True)
    book.add("all-time")
    book.change("monthly-wins", by=5)
    book.change("all-time", by=9)
    assert chat_counters.Counters(path=tmp_path / "counters.json", month=lambda: month[0]).value("monthly-wins") == 5
    month[0] = "2027-01"
    assert [(r["name"], r["value"]) for r in book.all()] == [("all-time", 9), ("monthly-wins", 0)]
    assert book.backup(tmp_path / "copy.json") == 2 and book.clear() == 2 and book.all() == []
    with pytest.raises(KeyError):
        book.change("gone", by=1)


def test_viewers_join_see_their_place_and_leave_and_moderators_call_the_next(sent):
    assert chat_bot.heard(msg("!joinq", user="Ann")) == "Ann joined the queue at #1."
    assert chat_bot.heard(msg("!joinq", user="Ben", platform="kick")) == "Ben joined the queue at #2."
    assert chat_bot.heard(msg("!joinq", user="Cat")) == "Cat joined the queue at #3."
    assert chat_bot.heard(msg("!joinq", user="Ann")) == "Ann, you're #1 in the queue."
    assert chat_bot.heard(msg("!posq", user="Cat")) == "Cat, you're #3 of 3 in the queue."
    assert chat_bot.heard(msg("!posq", user="Dee")) == "Dee, you're not in the queue. Type !joinq to join."
    assert chat_bot.heard(msg("!leaveq", user="Ann")) == "Ann left the queue." and chat_bot.heard(msg("!leaveq", user="Ann")) == ""
    assert chat_bot.heard(msg("!nextq", user="Ann")) == ""  # a viewer can't
    assert chat_bot.heard(msg("!nextq 2", **MOD)) == "Up next: Ben (Kick), Cat!"
    assert chat_bot.heard(msg("!nextq", **MOD)) == "The queue is empty."
    assert chat_bot.heard(msg("!closeq", **MOD)) == "The queue is closed."
    assert chat_bot.heard(msg("!joinq", user="Dee")) == "The queue is closed right now."
    assert chat_bot.heard(msg("!openq", **MOD)).startswith("The queue is open")
    chat_queue.one().apply(most=1)
    chat_bot.heard(msg("!joinq", user="Dee"))
    assert chat_bot.heard(msg("!joinq", user="Eve")) == "The queue is full."
    assert chat_bot.heard(msg("!clearq", **MOD)) == "The queue is cleared." and chat_queue.one().people == []
    chat_queue.one().apply(enabled=False)
    assert chat_bot.heard(msg("!joinq", user="Dee")) == ""  # turned off: not a command at all


def test_joining_can_cost_points_given_back_to_whoever_leaves_or_is_cleared(sent, monkeypatch):
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    chat_bot.save(data, taken={})
    monkeypatch.setattr(chat_bot, "owners", lambda: {"twitch": "twitch:me"})
    chat_queue.one().apply(cost=50)
    for name in ("ann", "ben"):
        chat_bot.add_points(f"twitch:{name}", 60, name.title())
    assert "costs 50" in chat_bot.heard(msg("!joinq", user="Poor"))
    assert chat_bot.heard(msg("!joinq", user="Ann")).endswith("#1.") and chat_bot.points_of("twitch:ann") == 10
    chat_bot.heard(msg("!joinq", user="Ben"))
    chat_bot.heard(msg("!leaveq", user="Ann"))
    assert chat_bot.points_of("twitch:ann") == 60
    chat_bot.heard(msg("!clearq", **MOD))
    assert chat_bot.points_of("twitch:ben") == 60


def test_the_queue_is_kept_across_a_restart(tmp_path):
    queue = chat_queue.Queue(path=tmp_path / "queue.json")
    queue.apply(enabled=True, most=3, cost=5)
    queue.join("twitch:ann", "Ann", "twitch")
    again = chat_queue.Queue(path=tmp_path / "queue.json")
    assert again.get() == {"enabled": True, "open": True, "most": 3, "cost": 5,
                           "people": [{"key": "twitch:ann", "name": "Ann", "place": "twitch"}]}
    assert again.backup(tmp_path / "copy.json") == 1 and [p["name"] for p in again.clear()] == ["Ann"]
