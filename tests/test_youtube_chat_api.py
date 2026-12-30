"""YouTube chat through YouTube's official API (chat/youtube.py): signed in, only while live, slower when quiet,
paused for the day when YouTube's shared limit is used up, and a saved Off switch."""

import json
import threading

import pytest

from sprigcast.chat import youtube


@pytest.fixture
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _line(mid, text="hi", **who):
    return {"id": mid, "snippet": {"type": "textMessageEvent", "textMessageDetails": {"messageText": text}},
            "authorDetails": {"displayName": "Fern", "channelId": "UCfern", **who}}


def test_messages_super_chats_members_and_badges():
    line = youtube.message_from_api(_line("m1", "hi :leaf:", isChatModerator=True, isChatSponsor=True))
    assert (line.user, line.text, line.id, line.user_id) == ("Fern", "hi :leaf:", "m1", "UCfern")
    assert line.badges == ("moderator", "member")
    paid = youtube.message_from_api({"id": "p1", "snippet": {"type": "superChatEvent", "superChatDetails": {
        "amountDisplayString": "$5.00", "userComment": "love it"}}, "authorDetails": {"displayName": "Moss"}})
    assert paid.notice and paid.text == "Moss sent $5.00: love it" and paid.kind == "Super Chat"
    gift = youtube.message_from_api({"id": "g1", "snippet": {"type": "membershipGiftingEvent",
                                                             "membershipGiftingDetails": {"giftMembershipsCount": 5}},
                                     "authorDetails": {"displayName": "Oak"}})
    assert (gift.kind, gift.count, gift.text) == ("Gift Memberships", 5, "Oak gifted 5 memberships")
    owner = youtube.message_from_api(_line("o1", isChatOwner=True))
    assert owner.badges == ("broadcaster",)
    assert youtube.message_from_api({"id": "x", "snippet": {"type": "pollEvent"}}) is None


def test_a_streamed_answer_is_read_piece_by_piece():
    answers = [{"items": [_line("a")], "nextPageToken": "P1"}, {"items": [], "nextPageToken": "P2"}]
    text = json.dumps(answers)
    pieces = [text[i:i + 7].encode() for i in range(0, len(text), 7)]  # cut anywhere, even inside a word
    assert list(youtube.stream_objects(pieces)) == answers
    assert list(youtube.stream_objects([b"[", b"]"])) == []


def test_the_pause_lasts_until_midnight_pacific_and_says_so():
    import datetime as dt
    from zoneinfo import ZoneInfo

    pacific = ZoneInfo("America/Los_Angeles")
    now = dt.datetime(2026, 12, 28, 1, 56, tzinfo=ZoneInfo("America/Chicago")).timestamp()
    until = dt.datetime.fromtimestamp(youtube.next_youtube_day(now), pacific)
    assert (until.month, until.day, until.hour, until.minute) == (12, 28, 0, 0)  # 1:56 AM Central -> 2 AM Central
    assert youtube.paused_words(youtube.next_youtube_day(now)).startswith(
        "YouTube's daily limit is used up. YouTube chat is paused until ")


@pytest.fixture
def reader(app, monkeypatch):
    from sprigcast.output import stream_details

    monkeypatch.setattr(stream_details, "account", lambda service: "Sloth Bloom")
    monkeypatch.setattr(youtube, "_live", lambda: True)
    monkeypatch.setattr(youtube, "reading_off", lambda: False)
    monkeypatch.setattr(youtube, "_paused_until", 0.0)
    reads = []
    monkeypatch.setattr(youtube.YouTubeChat, "_add",
                        lambda self, video, chat: (reads.append(video), self.chats.__setitem__(video, chat),
                                                   self._stops.__setitem__(video, threading.Event())))
    chat = youtube.YouTubeChat()
    chat.reads = reads
    states = []
    chat.status.connect(states.append)
    chat.states = states
    yield chat
    chat.stop()


def test_nothing_is_asked_off_air_signed_out_or_switched_off(reader, monkeypatch):
    from sprigcast.output import stream_details

    asked = []
    monkeypatch.setattr(youtube, "_find", lambda wanted: asked.append(wanted) or [])
    monkeypatch.setattr(youtube, "_live", lambda: False)
    reader.start("@slothbloom")
    assert reader.states[-1] == "waiting: not live yet" and not asked
    monkeypatch.setattr(youtube, "_live", lambda: True)
    monkeypatch.setattr(stream_details, "account", lambda service: "")
    reader._step()
    assert reader.states[-1] == "offline: " + youtube.SIGN_IN and not asked
    monkeypatch.setattr(stream_details, "account", lambda service: "Sloth Bloom")
    monkeypatch.setattr(youtube, "reading_off", lambda: True)
    reader._step()
    assert reader.states[-1] == "offline: " + youtube.OFF_WORDS and not asked


def test_the_saved_off_switch_is_read_before_any_read(app, monkeypatch):
    from PySide6.QtCore import QSettings

    monkeypatch.delenv("SPRIGCAST_YOUTUBE_CHAT", raising=False)
    QSettings().setValue(youtube.OFF_SETTING, True)
    try:
        assert youtube.reading_off()
    finally:
        QSettings().remove(youtube.OFF_SETTING)
    assert not youtube.reading_off()
    monkeypatch.setenv("SPRIGCAST_YOUTUBE_CHAT", "off")
    assert youtube.reading_off()


def test_each_live_chat_is_read_once_and_lines_say_where_they_came_from(reader):
    reader._wanted = True
    reader._found([("AAAAAAAAAAA", "chat-1"), ("BBBBBBBBBBB", "chat-2"), ("CCCCCCCCCCC", "chat-2")], "")
    assert reader.reads == ["AAAAAAAAAAA", "BBBBBBBBBBB"]  # two broadcasts sharing one chat: read once
    assert reader.videos == ["AAAAAAAAAAA", "BBBBBBBBBBB"] and reader.states[-1] == "live"
    got, deleted, cleared = [], [], []
    reader.message.connect(got.append)
    reader.deleted.connect(deleted.append)
    reader.cleared.connect(cleared.append)
    reader._handle("AAAAAAAAAAA", [_line("one")], True)
    reader._handle("BBBBBBBBBBB", [_line("two"), _line("one")], True)  # the same line twice shows once
    assert [(m.id, m.room) for m in got] == [("one", "AAAAAAAAAAA"), ("two", "BBBBBBBBBBB")]
    reader._handle("AAAAAAAAAAA", [
        {"id": "d", "snippet": {"type": "messageDeletedEvent", "messageDeletedDetails": {"deletedMessageId": "one"}}},
        {"id": "b", "snippet": {"type": "userBannedEvent",
                                "userBannedDetails": {"bannedUserDetails": {"channelId": "UCspam"}}}}], True)
    assert deleted == ["one"] and cleared == ["UCspam"]
    reader._found([("AAAAAAAAAAA", "chat-1")], "")  # the vertical one ended
    assert reader.videos == ["AAAAAAAAAAA"]


def test_the_days_limit_used_up_pauses_every_reader_until_youtubes_next_day(reader, monkeypatch):
    reader._wanted = True
    reader._found([("AAAAAAAAAAA", "chat-1")], "")
    asked = []
    monkeypatch.setattr(youtube, "_find", lambda wanted: asked.append(wanted) or [])
    reader._over("AAAAAAAAAAA", "quota")
    assert youtube.quota_paused() and reader.videos == []
    reader._step()
    assert reader.states[-1].startswith("offline: YouTube's daily limit is used up.") and not asked


def test_a_quiet_chat_waits_between_streams_and_a_busy_one_does_not(app, monkeypatch):
    reader = youtube.YouTubeChat()
    answers = iter([(0, "P1", False), (0, "P2", False), (0, "P3", False), (0, "P4", False), (2, "P5", False),
                    (0, "P6", True)])
    waits = []

    class Stop(threading.Event):
        def wait(self, timeout=None):
            waits.append(timeout)
            return False

    monkeypatch.setattr(reader, "_one_stream", lambda video, chat, page, fresh, stop: next(answers))
    reader._read("AAAAAAAAAAA", "chat-1", Stop())
    assert waits == [youtube.QUIET_PAUSE_S, youtube.QUIET_PAUSE_S]  # after the 3rd and 4th empty streams only


def test_the_panel_says_sign_in_and_the_pause_above_chat(app):
    from types import SimpleNamespace

    from sprigcast.app.chat_panel import ChatPanel

    for state, shown in (("offline: " + youtube.SIGN_IN, "Sign"),
                         ("offline: " + youtube.paused_words(youtube.next_youtube_day()), "YouTube's daily limit"),
                         ("offline: couldn't reach YouTube", ""), ("live", "")):
        fake = SimpleNamespace(hub=SimpleNamespace(states={"youtube": state}, readers={"youtube": object()}))
        why = ChatPanel.needs(fake).get("youtube", ("", False))[0]
        assert why.startswith(shown) and bool(why) == bool(shown)


def test_youtube_is_asked_only_while_sending_to_youtube(monkeypatch):
    from sprigcast import chat_extras, plugin_hooks
    from sprigcast.chat import youtube

    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: 100.0)
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch"})
    assert not youtube.sending_to_youtube()  # Twitch only: no units spent
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch", "youtube"})
    assert youtube.sending_to_youtube()
    monkeypatch.setattr(chat_extras, "live_places", lambda: None)  # can't tell yet: any stream counts
    assert youtube.sending_to_youtube()
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: None)
    assert not youtube.sending_to_youtube()


def test_the_log_says_how_much_of_youtubes_limit_this_sprigcast_used(monkeypatch, caplog):
    """Dew 12-29: the limit ran out 24 minutes before a stream ended; the log couldn't say how much this PC used."""
    from sprigcast.output import stream_details as sd

    monkeypatch.setattr(sd, "_youtube_spent", {})
    monkeypatch.setattr(sd, "_call", lambda *a, **k: {})
    with caplog.at_level("INFO"):
        for _ in range(99):
            sd.youtube_spent(5, "chat")
        sd._yt("t", "GET", "liveBroadcasts?part=snippet")
        sd._yt("t", "GET", "search?part=id")
    assert sd.youtube_spent_total() == 596 and sd.youtube_spent_words() == "chat 495, search 100, liveBroadcasts 1"
    assert any("about 596 units" in r.getMessage() for r in caplog.records)
