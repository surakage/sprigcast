"""(Maple 2026-12-20, the 24/7 stream) the Chat Bot's YouTube lines stay inside YouTube's shared daily quota."""
import pytest

from sprigcast import chat_bot
from sprigcast.chat import moderation


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: f"{platform}-chan")
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "")
    monkeypatch.setattr(chat_bot.time, "sleep", lambda s: None)
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text, as_bot=False: lines.append(platform))
    monkeypatch.setattr(chat_bot, "_YT_BUDGET", dict(chat_bot._YT_BUDGET, day=""))
    with chat_bot._REFUSED_LOCK:
        chat_bot._REFUSED.clear()
    return lines


def test_game_lines_reach_youtube_at_most_once_per_gap(sent, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(chat_bot.time, "monotonic", lambda: clock[0])
    for _ in range(5):  # a level, finds ... a few seconds apart
        chat_bot._send_now("Word Bloom level 2", ("twitch", "youtube"), what="word bloom")
        clock[0] += 5
    assert sent.count("twitch") == 5 and sent.count("youtube") == 1
    assert "word bloom" not in chat_bot.refusals()  # quietly Twitch only: no amber note for a game
    clock[0] += chat_bot.YOUTUBE_GAME_GAP_S
    chat_bot._send_now("Word Bloom level 3", ("youtube",), what="word bloom")
    assert sent.count("youtube") == 2
    chat_bot._send_now("!uptime: 3 hours", ("youtube",), what="command:uptime")  # a viewer's ask still goes out
    assert sent.count("youtube") == 3


def test_the_days_youtube_lines_stop_at_the_budget_and_say_why(sent, monkeypatch):
    monkeypatch.setattr(chat_bot, "YOUTUBE_LINES_A_DAY", 3)
    for _ in range(5):
        chat_bot._send_now("Follow the channel!", ("twitch", "youtube"), what="timer:t1")
    assert sent.count("twitch") == 5 and sent.count("youtube") == 3
    assert "YouTube lines for today" in chat_bot.refusals()["timer:t1"]["youtube"]
    assert chat_bot.youtube_budget()["sent"] == 3
    monkeypatch.setattr(chat_bot, "_youtube_day", lambda: "2099-01-01")  # midnight Pacific: a fresh day
    chat_bot._send_now("Follow the channel!", ("youtube",), what="timer:t1")
    assert sent.count("youtube") == 4


def test_a_long_reply_counts_each_of_its_messages(sent, monkeypatch):
    monkeypatch.setattr(chat_bot, "YOUTUBE_LINES_A_DAY", 4)
    long = " ".join(f"word{n}" for n in range(70))  # 3 YouTube messages
    chat_bot._send_now(long, ("youtube",))
    assert sent.count("youtube") == 3 and chat_bot.youtube_budget()["sent"] == 3
    chat_bot._send_now(long, ("youtube",))  # 3 more would pass 4
    assert sent.count("youtube") == 3


def test_once_youtube_says_the_quota_is_used_up_no_more_youtube_lines_today(sent, monkeypatch):
    calls = []

    def say(platform, channel, text, as_bot=False):
        calls.append(platform)
        if platform == "youtube":
            raise moderation.ModerationError("YouTube's daily limit for SprigCast is used up. Try again tomorrow.")

    monkeypatch.setattr(moderation, "say", say)
    chat_bot._send_now("hi", ("youtube", "twitch"), what="command:hi")
    chat_bot._send_now("hi", ("youtube", "twitch"), what="command:hi")
    assert calls == ["youtube", "twitch", "twitch"] and chat_bot.youtube_budget()["quotaGone"]
    assert "until tomorrow" in chat_bot.refusals()["command:hi"]["youtube"]


def test_right_or_wrong_lines_take_only_their_share_of_youtubes_day(sent, monkeypatch):
    from sprigcast.stream_games import Verdicts

    assert Verdicts.WHAT in chat_bot.ANSWER_LINES
    monkeypatch.setattr(chat_bot, "YOUTUBE_ANSWER_LINES_A_DAY", 2)
    for _ in range(5):
        chat_bot._send_now("Not it, @Fern.", ("twitch", "youtube"), what=Verdicts.WHAT)
    assert sent.count("twitch") == 5 and sent.count("youtube") == 2
    chat_bot._send_now("!uptime: 3 hours", ("youtube",), what="command:uptime")
    assert sent.count("youtube") == 3 and Verdicts.WHAT not in chat_bot.refusals()
