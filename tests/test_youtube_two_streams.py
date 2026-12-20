"""(Maple 2026-12-20, the 24/7 stream) one YouTube channel live twice, horizontal and vertical (a broadcast and a chat
each): both chats are read, and a reply goes to the chat its line came from."""
import json
from types import SimpleNamespace

import pytest

from sprigcast import chat_bot
from sprigcast.chat import ChatMessage, moderation


def _streams_page(items):
    data = {"contents": {"tabs": [{"content": {"richGridRenderer": {"contents": [
        {"richItemRenderer": {"content": item}} for item in items]}}}]}}
    return f"<script>var ytInitialData = {json.dumps(data)};</script>"


def _lockup(video, live):
    badge = "THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE" if live else "THUMBNAIL_OVERLAY_BADGE_STYLE_DEFAULT"
    return {"lockupViewModel": {"contentId": video, "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                                "contentImage": {"overlays": [{"badges": [{"badgeStyle": badge, "text": "LIVE"}]}]}}}


def test_the_live_tab_names_every_live_stream():
    from sprigcast.chat.youtube import live_videos_from_streams_page

    page = _streams_page([_lockup("AAAAAAAAAAA", True), _lockup("BBBBBBBBBBB", True), _lockup("CCCCCCCCCCC", False),
                          {"videoRenderer": {"videoId": "DDDDDDDDDDD", "badges": [
                              {"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_LIVE_NOW"}}]}}])
    assert live_videos_from_streams_page(page) == ["AAAAAAAAAAA", "BBBBBBBBBBB", "DDDDDDDDDDD"]
    assert live_videos_from_streams_page("<html>no data</html>") is None


@pytest.fixture
def reader(monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.instance() or QCoreApplication([])
    from sprigcast.chat.youtube import YouTubeChat

    started = []
    monkeypatch.setattr(YouTubeChat, "_step", lambda self: started.append(self.channel))
    chat = YouTubeChat()
    chat.start("@slothbloom")
    chat.video, chat._stage = "AAAAAAAAAAA", "poll"
    chat.started = started
    yield chat
    chat.stop()


def test_the_other_live_stream_is_read_too_and_its_lines_say_where_they_came_from(reader):
    got = []
    reader.message.connect(got.append)
    reader._streams_found(["BBBBBBBBBBB", "AAAAAAAAAAA"])
    assert list(reader.rooms) == ["BBBBBBBBBBB"] and reader.started[-1] == "v:BBBBBBBBBBB"
    room = reader.rooms["BBBBBBBBBBB"]
    room.video, room._stage = "BBBBBBBBBBB", "poll"  # (its _step names the video it reads)
    assert reader.videos == ["AAAAAAAAAAA", "BBBBBBBBBBB"]

    def line(mid):
        return [{"addChatItemAction": {"item": {"liveChatTextMessageRenderer": {
            "id": mid, "message": {"runs": [{"text": "hi"}]}, "authorName": {"simpleText": "Fern"},
            "authorExternalChannelId": "UCfern"}}}}]

    reader._handle(line("one"))
    room._handle(line("two"))
    room._handle(line("one"))  # the same line seen twice is shown once
    assert [(m.id, m.room) for m in got] == [("one", "AAAAAAAAAAA"), ("two", "BBBBBBBBBBB")]

    reader._streams_found([])  # an unreadable or lagging page keeps what's read
    assert list(reader.rooms) == ["BBBBBBBBBBB"]
    reader._streams_found(["AAAAAAAAAAA"])  # the vertical stream ended
    assert reader.rooms == {} and reader.videos == ["AAAAAAAAAAA"]


def test_a_reply_goes_to_the_stream_its_line_came_from_and_timers_to_each(monkeypatch):
    sent = []
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "")
    monkeypatch.setattr(chat_bot.time, "sleep", lambda s: None)
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text, as_bot=False: sent.append((platform, channel)))
    monkeypatch.setattr(chat_bot, "_YT_BUDGET", dict(chat_bot._YT_BUDGET, day=""))
    hub = SimpleNamespace(readers={"youtube": SimpleNamespace(video="AAAAAAAAAAA",
                                                              videos=["AAAAAAAAAAA", "BBBBBBBBBBB"])},
                          names=lambda: {})
    monkeypatch.setattr(chat_bot, "_HUB", [hub])
    message = ChatMessage(platform="youtube", user="Fern", text="!uptime", room="BBBBBBBBBBB")
    assert chat_bot.reply_place(message) == "youtube@BBBBBBBBBBB"
    assert chat_bot.reply_place(ChatMessage(platform="kick", user="x", text="y")) == "kick"
    chat_bot._send_now("Live for 3 hours", (chat_bot.reply_place(message),), what="command:uptime")
    assert sent == [("youtube", "BBBBBBBBBBB")]
    sent.clear()
    chat_bot._send_now("Follow the channel!", ("youtube",), what="timer:t1")
    assert sent == [("youtube", "AAAAAAAAAAA"), ("youtube", "BBBBBBBBBBB")]
    assert chat_bot.youtube_budget()["sent"] == 3  # each stream's line counts against the day's YouTube budget


def test_auto_mod_acts_in_the_chat_the_line_was_written_in(monkeypatch):
    from sprigcast.chat import automod

    mod = automod.AutoMod.__new__(automod.AutoMod)
    mod.channel = lambda platform: "AAAAAAAAAAA"
    runs = []
    monkeypatch.setattr("sprigcast.core.workers.run", lambda fn, *args, **kw: runs.append(args))
    mod._run_on_worker(ChatMessage(platform="youtube", user="spam", text="x", room="BBBBBBBBBBB"), "links", "delete", 0)
    mod._run_on_worker(ChatMessage(platform="youtube", user="spam", text="x"), "links", "delete", 0)
    assert [a[-1] for a in runs] == ["BBBBBBBBBBB", "AAAAAAAAAAA"]
