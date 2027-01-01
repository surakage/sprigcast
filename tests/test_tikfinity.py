"""TikTok through TikFinity (user 2026-12-16): TikFinity's local WebSocket frames become chat lines and stream events.
Gift streaks count once at their end, likes only at milestones, a follow or share once a viewer a session."""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from sprigcast.chat import PLATFORMS, make_reader, tikfinity
from sprigcast.events import EVENTS, KINDS, simulated

@pytest.fixture(autouse=True)
def on_windows(monkeypatch):
    """TikFinity's app is Windows only: these tests run as on Windows (the Mac/Linux test says what's offered there)."""
    monkeypatch.setattr(tikfinity, "SUPPORTED", True)
    from sprigcast.app import chat_bot_window

    monkeypatch.setattr(chat_bot_window, "SAY_PLACES", (*chat_bot_window.PLACES, ("tiktok", "TikTok")))


PERSON = {"uniqueId": "fern.sloth", "nickname": "Fern", "userId": "7001", "profilePictureUrl": "https://p/x.webp"}


@pytest.fixture
def reader():
    QApplication.instance() or QApplication([])
    got, lines = [], []
    EVENTS.listen(got.append)
    r = tikfinity.TikFinityChat()
    r.message.connect(lines.append)
    yield r, got, lines
    EVENTS.unlisten(got.append)
    r.stop()


def _send(r, event, **data):
    r.handle_text(json.dumps({"event": event, "data": {**PERSON, **data}}))


def test_tiktok_is_a_chat_platform_read_through_tikfinity():
    QApplication.instance() or QApplication([])
    assert PLATFORMS["tiktok"][0] == "TikTok"
    assert isinstance(make_reader("tiktok"), tikfinity.TikFinityChat)
    assert {"share", "likes"} <= set(KINDS)


def test_chat_lines(reader):
    r, got, lines = reader
    _send(r, "chat", comment="hello canopy", msgId="m1")
    _send(r, "chat", comment="hello canopy", msgId="m1")  # the same frame twice shows once
    assert [(m.platform, m.user, m.text, m.user_id) for m in lines] == [("tiktok", "Fern", "hello canopy", "7001")]
    assert not got  # chat isn't a stream event


def test_a_gift_streak_counts_once_at_its_end(reader):
    r, got, lines = reader
    for n in (1, 2, 3):
        _send(r, "gift", giftName="Rose", giftType=1, repeatCount=n, repeatEnd=False, diamondCount=1, msgId=f"g{n}")
    assert not got and not lines
    _send(r, "gift", giftName="Rose", giftType=1, repeatCount=5, repeatEnd=True, diamondCount=1, msgId="g9")
    assert [(e.kind, e.amount, e.money, e.reward) for e in got] == [("cheer", 5, "5 coins", "Rose ×5")]
    assert lines[0].notice and lines[0].kind == "Gift" and lines[0].text == "Fern sent Rose ×5"
    _send(r, "gift", giftName="Lion", giftType=2, repeatCount=1, diamondCount=29999, msgId="g10")  # not a streak gift
    assert got[-1].amount == 29999 and got[-1].reward == "Lion"


def test_follows_and_shares_once_a_session(reader):
    r, got, _ = reader
    _send(r, "follow", msgId="f1")
    _send(r, "follow", msgId="f2")  # unfollow, follow again: no second alert
    _send(r, "share", msgId="s1")
    _send(r, "social", displayType="pm_mt_guidance_share", msgId="s2")
    assert [e.kind for e in got] == ["follow", "share"]


def test_subs_and_resubs(reader):
    r, got, _ = reader
    _send(r, "subscribe", subMonth=1, msgId="u1")
    _send(r, "subscribe", subMonth=4, msgId="u2")
    assert [(e.kind, e.amount) for e in got] == [("sub", 0), ("resub", 4)]


def test_likes_only_at_milestones(reader):
    r, got, lines = reader
    r.likes = tikfinity.Likes(100)
    for total in (15, 60, 99, 101, 150, 350):
        _send(r, "like", likeCount=5, totalLikeCount=total)
    assert [(e.kind, e.amount) for e in got] == [("likes", 100), ("likes", 300)]  # 200 jumped over: one at 300
    assert not lines


def test_joining_a_running_live_skips_the_old_milestones():
    likes = tikfinity.Likes(100)
    assert likes.heard({"totalLikeCount": 5400}) is None
    assert likes.heard({"totalLikeCount": 5510}).amount == 5500


def test_newer_frames_with_the_viewer_under_user(reader):
    r, got, lines = reader
    r.handle_text(json.dumps({"event": "chat", "data": {"comment": "hi", "user": PERSON}}))
    assert lines[0].user == "Fern"
    r.handle_text("not json")
    r.handle_text(json.dumps({"event": "config", "data": {}}))
    assert len(lines) == 1


def test_switch_and_port():
    QApplication.instance() or QApplication([])
    assert tikfinity.url().startswith("ws://127.0.0.1:")


def test_simulated_tiktok_events():
    gift = simulated("tiktok:cheer")
    assert (gift.platform, gift.kind, gift.money) == ("tiktok", "cheer", "5 coins")
    assert simulated("tiktok:likes").amount == 1000


def test_alerts_have_a_tiktok_tab():
    from sprigcast.store import alerts
    from sprigcast.events import StreamEvent

    s = alerts.AlertsSource.defaults
    gift = StreamEvent(kind="cheer", platform="tiktok", user="Fern", amount=5, money="5 coins", reward="Rose ×5")
    assert alerts.wanted(gift, s)
    assert alerts.words(gift, s)[0] == "Fern sent Rose ×5!"
    card = alerts.alert_card(gift, s)
    assert (card.num, card.unit) == ("5", "Coins")
    likes = StreamEvent(kind="likes", platform="tiktok", user="Fern", amount=1000)
    assert alerts.words(likes, s)[0] == "1,000 likes! Thanks, Fern!"
    assert not alerts.wanted(StreamEvent(kind="raid", platform="tiktok", user="Pal", amount=5), s)
    sims = [sim[0] for sim in alerts.AlertsSource.simulations({})]
    assert "tiktok:cheer" in sims and "tiktok:likes" in sims


def test_tools_card_shows_setup_when_off_and_unlocks_when_on(monkeypatch):
    QApplication.instance() or QApplication([])
    from sprigcast.app import connections_page, tikfinity_card
    from sprigcast import plugin_store

    settings = QSettings()
    old = settings.value(tikfinity.ON_SETTING)
    try:
        tikfinity.set_enabled(False)
        card = tikfinity_card.TikFinityCard()
        assert card.badge.text() == "Off" and not card.setup.isHidden() and card.options.isHidden()
        assert "TikFinity" in plugin_store.needs_sign_in(("tiktok",))
        card.switch.setChecked(True)
        assert tikfinity.enabled() and card.setup.isHidden() and not card.options.isHidden()
        assert plugin_store.needs_sign_in(("tiktok",)) == ""
        assert {"Alerts", "Chat Walkers"} <= set(tikfinity_card.unlocked())
        assert connections_page.linked_apps() == []  # on, but not reading TikFinity yet
        tikfinity.STATUS[0] = "live"
        card.refresh()
        assert card.badge.text() == "Connected"
        assert ("TikFinity", "TikTok chat and events") in connections_page.connected_apps(None)
    finally:
        tikfinity.STATUS[0] = "off"
        settings.setValue(tikfinity.ON_SETTING, old if old is not None else False)


# Writing in TikTok chat: SprigCast answers TikFinity's "Streamer.bot Connection" (checked live 2026-12-16) ------


@pytest.fixture
def sending():
    """Both switches on, on a free port; everything put back after."""
    from sprigcast.chat import tikfinity_send

    QApplication.instance() or QApplication([])
    settings = QSettings()
    old = {k: settings.value(k) for k in (tikfinity.ON_SETTING, tikfinity_send.SEND_SETTING,
                                          tikfinity_send.PORT_SETTING)}
    settings.setValue(tikfinity_send.PORT_SETTING, 0)
    tikfinity_send._QUEUE.clear()
    tikfinity_send._SENT.clear()
    tikfinity.set_enabled(True)
    settings.setValue(tikfinity_send.SEND_SETTING, True)
    yield tikfinity_send
    if tikfinity_send._SERVER[0] is not None:
        tikfinity_send._SERVER[0].stop()
        tikfinity_send._SERVER[0] = None
    tikfinity_send._QUEUE.clear()
    tikfinity_send._SENT.clear()
    for k, v in old.items():
        if v is None:
            settings.remove(k)
        else:
            settings.setValue(k, v)


def test_send_is_off_unless_both_switches_are_on(sending):
    QSettings().setValue(sending.SEND_SETTING, False)
    assert not sending.ready() and not sending.say("hi")
    QSettings().setValue(sending.SEND_SETTING, True)
    tikfinity.set_enabled(False)
    assert not sending.ready() and not sending.say("hi")
    tikfinity.set_enabled(True)
    assert sending.ready() and sending.say("hi")


def test_a_line_goes_out_as_streamer_bot_wraps_it_and_within_tiktoks_limit():
    from sprigcast.chat import tikfinity_send

    frame = json.loads(tikfinity_send.wrap("x" * 400))
    assert frame["event"] == {"source": "General", "type": "Custom"}
    assert frame["data"]["action"] == "sendChatbotMessage"
    assert len(frame["data"]["args"]["message"]) == tikfinity_send.TEXT_MAX == 150
    assert frame["timeStamp"].endswith("Z")


def test_answers_what_tikfinity_asks_like_streamer_bot():
    from sprigcast.chat import tikfinity_send

    info = json.loads(tikfinity_send.answer(json.dumps({"request": "GetInfo", "id": "a1"})))
    assert info["id"] == "a1" and info["status"] == "ok" and info["info"]["name"] == "Streamer.bot"
    events = json.loads(tikfinity_send.answer(json.dumps({"request": "GetEvents", "id": "a2"})))
    assert events["events"] == {"General": ["Custom"]}
    sub = json.loads(tikfinity_send.answer(json.dumps({"request": "Subscribe", "id": "a3",
                                                        "events": {"General": ["Custom"], "Twitch": ["Follow"]}})))
    assert sub["events"] == {"General": ["Custom"]}
    action = json.loads(tikfinity_send.answer(json.dumps({"request": "DoAction", "id": "a4", "args": {}})))
    assert action == {"id": "a4", "status": "ok"}  # TikFinity's own alerts: nothing done (the feed has them)
    assert tikfinity_send.answer("not json") is None
    hello = json.loads(tikfinity_send.hello())
    assert hello["request"] == "Hello" and hello["info"]["name"] == "Streamer.bot"


def test_lines_wait_for_tikfinity_then_go_two_every_15_seconds(sending):
    class Client:
        def __init__(self):
            self.got = []

        def sendTextMessage(self, text):  # noqa: N802
            self.got.append(json.loads(text)["data"]["args"]["message"])

    sender = sending.TikFinitySender()
    for n in range(4):
        assert sending.say(f"line {n}")
    assert sender.drain(now=sending._QUEUE[0][1]) == 0  # TikFinity not connected yet: they wait
    client = Client()
    sender.clients.append(client)
    t = sending._QUEUE[0][1] + 1
    assert sender.drain(now=t) == 2 and client.got == ["line 0", "line 1"]
    assert sender.drain(now=t + 5) == 0  # TikFinity's spam limit
    assert sender.drain(now=t + 15.5) == 2 and client.got[2:] == ["line 2", "line 3"]  # (15 exactly can round under)
    assert sending.is_echo("line 0", now=t + 3) and not sending.is_echo("line 0", now=t + 3)  # counts once


def test_lines_that_wait_too_long_are_dropped(sending):
    sender = sending.TikFinitySender()
    sending.say("old")
    assert sender.drain(now=sending._QUEUE[0][1] + sending.WAIT_S + 1) == 0 and not sending._QUEUE


def test_the_echo_of_a_posted_line_is_left_out_of_chat(reader, sending):
    import time

    r, _got, lines = reader
    sending._SENT.append(("!discord is in my bio", time.monotonic()))
    _send(r, "chat", comment="!discord is in my bio", msgId="m1", userIdentity={"isAnchor": True})
    assert lines == []
    _send(r, "chat", comment="!discord is in my bio", msgId="m2", userIdentity={"isAnchor": True})
    assert len(lines) == 1  # you typed it yourself after: shown


def test_tiktok_badges_from_user_identity(reader):
    r, _got, lines = reader
    _send(r, "chat", comment="hi", msgId="b1",
          userIdentity={"isAnchor": False, "isModeratorOfAnchor": True, "isSubscriberOfAnchor": True})
    _send(r, "chat", comment="hello", msgId="b2", userIdentity={"isAnchor": True})
    assert set(lines[0].badges) == {"moderator", "subscriber"} and lines[1].badges == ("broadcaster",)


def test_the_server_listens_and_greets_tikfinity(sending):
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWebSockets import QWebSocket

    sending.sync()
    server = sending._SERVER[0]
    assert server is not None and sending.STATUS[0] == "waiting"
    got = []
    sock = QWebSocket()
    sock.textMessageReceived.connect(got.append)
    sock.open(QUrl(f"ws://127.0.0.1:{server.server.serverPort()}/"))
    loop = QEventLoop()
    QTimer.singleShot(3000, loop.quit)
    sock.textMessageReceived.connect(lambda _t: loop.quit())
    loop.exec()
    assert got and json.loads(got[0])["request"] == "Hello"
    assert sending.STATUS[0] == "connected"
    sock.close()
    QSettings().setValue(sending.SEND_SETTING, False)
    sending.sync()
    assert sending._SERVER[0] is None and sending.STATUS[0] == "off"


def test_chat_bot_offers_tiktok_with_its_own_limit(sending):
    from sprigcast import chat_bot

    assert chat_bot.CHAT_LIMITS["tiktok"] == 150
    parts = chat_bot.parts_for("word " * 100, "tiktok")
    assert len(parts) == 2 and all(len(p) <= 150 for p in parts)
    assert chat_bot._places(["tiktok", "nowhere"]) == ["tiktok"]
    assert chat_bot._channel("tiktok") == tikfinity.CHANNEL
    QSettings().setValue(sending.SEND_SETTING, False)
    assert chat_bot._channel("tiktok") == ""  # locked until it can write there


def test_quitting_with_tikfinity_connected_is_quiet(sending):
    """Build 17 (2026-12-16): on quit the socket was already deleted with the server when it said it disconnected."""
    import shiboken6
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWebSockets import QWebSocket

    sending.sync()
    server = sending._SERVER[0]
    sock = QWebSocket()
    loop = QEventLoop()
    sock.textMessageReceived.connect(lambda _t: loop.quit())
    QTimer.singleShot(3000, loop.quit)
    sock.open(QUrl(f"ws://127.0.0.1:{server.server.serverPort()}/"))
    loop.exec()
    client = server.clients[0]
    shiboken6.delete(client)  # as Qt does when the window goes
    server._gone(client)  # its disconnected signal, after: no RuntimeError
    assert server.clients == []
    sending._SERVER[0] = None
    server.stop()
    sock.close()


def test_chat_bot_logos_read_the_tiktok_switch_once_per_build(monkeypatch):
    """Build 18: opening the Chat Bot held the window 471 ms in the switch reads, once per row of logos."""
    QApplication.instance() or QApplication([])
    from sprigcast.app import chat_bot_window
    from sprigcast.chat import tikfinity_send

    reads = []
    monkeypatch.setattr(tikfinity_send, "ready", lambda: reads.append(1) or True)
    monkeypatch.setattr(chat_bot_window, "_READY", [-1e9, False])
    for _ in range(10):
        chat_bot_window.PlaceChips(("twitch", "tiktok"))
    assert len(reads) == 1


def test_mac_and_linux_offer_no_tikfinity(monkeypatch):
    """TikFinity's desktop app is Windows only (Lichen, build 19 Ubuntu): off Windows nothing says "this PC"."""
    QApplication.instance() or QApplication([])
    from sprigcast import plugin_store
    from sprigcast.app import chat_bot_window

    settings = QSettings()
    old = settings.value(tikfinity.ON_SETTING)
    try:
        settings.setValue(tikfinity.ON_SETTING, True)
        monkeypatch.setattr(tikfinity, "SUPPORTED", False)
        assert not tikfinity.enabled() and not tikfinity.linked()
        assert plugin_store.needs_sign_in(("tiktok",)) == "TikTok needs the TikFinity app, which runs on Windows only"
        assert plugin_store.needs_sign_in(("twitch", "tiktok")) == "Sign in to Twitch"
        assert "tiktok" not in dict(chat_bot_window._say_places())
    finally:
        settings.setValue(tikfinity.ON_SETTING, old if old is not None else False)


def test_a_lost_send_link_is_logged(sending, caplog):
    """Dew 2026-12-18: a drop of the send link showed only as a second "connected" in the log."""
    import logging

    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWebSockets import QWebSocket

    sending.sync()
    server = sending._SERVER[0]
    sock = QWebSocket()
    loop = QEventLoop()
    sock.textMessageReceived.connect(lambda _t: loop.quit())
    QTimer.singleShot(3000, loop.quit)
    sock.open(QUrl(f"ws://127.0.0.1:{server.server.serverPort()}/"))
    loop.exec()
    assert server.clients
    with caplog.at_level(logging.INFO, logger=sending.__name__):
        server._gone(server.clients[0])
    assert any("let go of the link after" in r.getMessage() for r in caplog.records)
    assert sending.STATUS[0] == "waiting"
    sending._SERVER[0] = None
    server.stop()
    sock.close()


def test_tiktok_counts_as_live_only_while_its_events_come(monkeypatch):
    """(Dew, build 21) a timed message went to TikTok while only TikFinity's app was open: an open link isn't a
    LIVE. TikTok's own events through it are; streamEnd stops it."""
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(tikfinity, "STATUS", ["live"])
    monkeypatch.setattr(tikfinity, "LAST_EVENT", [0.0])
    r = tikfinity.TikFinityChat()
    r.handle_text(json.dumps({"event": "config", "data": {}}))
    assert not tikfinity.tiktok_live()  # connected, nothing from TikTok
    r.handle_text(json.dumps({"event": "chat", "data": {"comment": "hi", "user": PERSON}}))
    assert tikfinity.tiktok_live()
    # a second past the quiet time (exactly at it, (t + q) - t can round to just under q on a big monotonic t)
    assert not tikfinity.tiktok_live(now=tikfinity.LAST_EVENT[0] + tikfinity.LIVE_QUIET_S + 1)
    r.handle_text(json.dumps({"event": "streamEnd", "data": {}}))
    assert not tikfinity.tiktok_live()


def test_a_closed_tikfinity_is_logged_once_not_every_retry(caplog):
    """Dew 2026-12-23: an idle night wrote "chat tiktok: offline ... isn't open" 367 times, once per 30 s retry."""
    import logging

    from sprigcast.chat import hub as hub_module

    QApplication.instance() or QApplication([])
    hub = hub_module.ChatHub(dict)
    hub.readers["tiktok"] = object()
    with caplog.at_level(logging.INFO, logger=hub_module.__name__):
        for _ in range(20):
            hub._state("tiktok", "connecting")
            hub._state("tiktok", "offline: TikFinity isn't open")
        offline = [r for r in caplog.records if "isn't open" in r.getMessage()]
        assert len(offline) == 1
        hub._state("tiktok", "live")
        hub._state("tiktok", "offline: TikFinity closed the link")
    words = [r.getMessage() for r in caplog.records]
    assert any("closed the link" in w for w in words)  # a real change is still written every time


def test_tiktok_emotes_come_in_as_pictures_in_chat_and_alone():
    """(user 2026-12-27 "allow emote wall to pull from tiktok too") subscriber emotes inside a line and sent alone."""
    from sprigcast.chat.tikfinity import EMOTE_WORD, message_from

    url = "https://p19-webcast.tiktokcdn.com/emote/a.image"
    line = message_from("chat", {"uniqueId": "moss", "comment": "hi there 🔥",
                                 "emotes": [{"emoteId": "7", "emoteImageUrl": url, "placeInComment": 2}]})
    assert line.text == f"hi {EMOTE_WORD} there 🔥"
    start, end, key = line.emotes[0]
    assert line.text[start:end + 1] == EMOTE_WORD and line.images[key] == url
    alone = message_from("emote", {"uniqueId": "moss", "emoteId": "9", "emoteImageUrl": url})
    assert alone.text.strip() == EMOTE_WORD and alone.images == {"tt9": url}
    assert message_from("emote", {"uniqueId": "moss", "emoteImageUrl": "http://not-safe"}) is None
    assert message_from("chat", {"uniqueId": "moss", "comment": "plain"}).emotes == []


def test_gifts_heard_join_the_gift_list(reader):
    """(user 2026-12-30) a Punishments card picks its TikTok gift from TikTok's usual gifts and those heard live."""
    QSettings().remove(tikfinity.GIFTS_SEEN)
    tikfinity._REMEMBERED.clear()
    names = [name for name, _coins in tikfinity.gift_choices()]
    assert names[0] == "GG" and "Rose" in names and "Space Dog" not in names
    tikfinity.event_from("gift", {"giftName": "Space Dog", "diamondCount": 7, "repeatCount": 3, "repeatEnd": True,
                                  "giftType": 1, "uniqueId": "a"})
    tikfinity.event_from("gift", {"giftName": "Rose", "diamondCount": 1, "uniqueId": "a"})  # already listed
    assert ("Space Dog", 7) in tikfinity.gift_choices()
    assert str(QSettings().value(tikfinity.GIFTS_SEEN)) == "Space Dog=7"
    QSettings().remove(tikfinity.GIFTS_SEEN)


def test_a_closed_tikfinity_is_tried_less_often_and_at_once_when_looked_at(reader, monkeypatch):
    """(Dew 12-31) closed all day it was tried every minute: the wait grows to a few minutes, and opening Tools →
    TikFinity or going live tries again at once."""
    from sprigcast import plugin_hooks

    r, _got, _lines = reader
    opened = []
    monkeypatch.setattr(r, "_open", lambda: opened.append(1))
    r._wanted = True
    for _ in range(12):
        r._retry.stop()
        r._failed("TikFinity isn't open")
    assert r._retry.interval() == 180_000 and max(tikfinity.BACKOFF) <= 300
    plugin_hooks.output_changed("stream", 5.0)
    plugin_hooks.output_changed("stream", None)
    assert opened == [1] and r._tries == 0 and not r._retry.isActive()
    r._reading = True  # reading already: nothing to try
    tikfinity.poke()
    assert opened == [1]


def test_a_gift_picked_under_an_old_name_still_plays():
    """(Canopy Climb thread 12-31) TikTok calls the 100-coin gift "Hand Heart"; the list said "Hand Hearts"."""
    assert ("Hand Heart", 100) in tikfinity.GIFTS and all(name != "Hand Hearts" for name, _c in tikfinity.GIFTS)
    assert tikfinity.gift_key("Hand Hearts") == tikfinity.gift_key("Hand Heart ×3") == "hand heart"
    assert tikfinity.gift_key("  Money   Gun ") == "money gun"
