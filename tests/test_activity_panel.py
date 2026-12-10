"""The Activity tab: which chat lines become events, newest first, and the platform filter."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import activity_panel  # noqa: E402
from sprigcast.chat import ChatMessage  # noqa: E402
from sprigcast.chat.kick import message_from_event  # noqa: E402


def test_plain_chat_is_not_an_event():
    assert activity_panel.event_from(ChatMessage(platform="twitch", user="a", text="hi")) is None


def test_cheer_and_super_chat_details():
    cheer = activity_panel.event_from(ChatMessage(platform="twitch", user="sam", text="Cheer100 gg",
                                                  kind="Cheer", amount="100 bits"))
    assert (cheer.kind, cheer.detail) == ("Cheer", "sam · 100 bits")
    sc = activity_panel.event_from(ChatMessage(platform="youtube", user="ana", text="ana sent $5.00: great stream",
                                               notice=True, kind="Super Chat", amount="$5.00"))
    assert sc.detail == "ana · $5.00 “great stream”"


def test_kick_gift_subs_kind():
    m = message_from_event("channel.subscription.gifts", {"gifter": {"username": "zed"}, "giftees": [{}, {}]})
    assert (m.kind, m.text) == ("Gift Subs", "zed gifted 2 subs")


def test_ages():
    assert activity_panel.age(5) == "now"
    assert activity_panel.age(125) == "2m"
    assert activity_panel.age(7300) == "2h"


def test_add_filter_and_clear():
    app = QApplication.instance() or QApplication([])
    panel = activity_panel.ActivityPanel()
    panel.add(ChatMessage(platform="twitch", user="a", text="hi"))
    assert panel._cards() == []
    panel.add(ChatMessage(platform="twitch", user="", text="a subscribed", notice=True, kind="Sub"))
    panel.add(ChatMessage(platform="kick", user="", text="b subscribed", notice=True, kind="Sub"))
    cards = panel._cards()
    assert [c.item.platform for c in cards] == ["kick", "twitch"]  # newest on top
    panel.show_only("twitch")
    app.processEvents()
    live = [c for c in panel._cards() if c.item.platform == "twitch"]
    assert len(live) == 1
    panel.add(ChatMessage(platform="kick", user="", text="c subscribed", notice=True, kind="Sub"))
    assert len(panel.events) == 3
    panel.clear()
    assert panel.events == [] and not panel.empty.isHidden()
    panel.deleteLater()
    app.processEvents()


def test_kick_follow_comes_through_as_a_follow():
    m = message_from_event("channel.followed", {"follower": {"username": "moss", "user_id": 9}})
    assert (m.kind, m.text, m.notice) == ("Follow", "moss followed", True)


def test_follows_skip_who_already_followed_and_add_new_ones_oldest_first():
    from sprigcast.chat import follows

    QApplication.instance() or QApplication([])
    watch = follows.FollowWatch()
    got = []
    watch.message.connect(got.append)
    watch.on = {"twitch"}
    watch._take("twitch", [("2", "b"), ("1", "a")], "")  # the first look: already following
    assert got == []
    watch._take("twitch", [("4", "d"), ("3", "c"), ("2", "b")], "")
    assert [m.text for m in got] == ["c followed", "d followed"]
    watch._take("twitch", [("4", "d"), ("3", "c")], "")
    assert len(got) == 2
    notes = []
    watch.note.connect(lambda p, t: notes.append((p, t)))
    watch._take("twitch", [], "Connect Twitch again once to see follows.")
    assert notes == [("twitch", "Connect Twitch again once to see follows.")]


def test_youtube_follows_read_as_subscribers():
    e = activity_panel.event_from(ChatMessage(platform="youtube", user="", text="ana subscribed", notice=True,
                                              kind="Follow"))
    assert (e.kind, e.detail) == ("Subscriber", "ana subscribed")


def test_follows_go_to_activity_not_chat():
    from sprigcast.chat.hub import ChatHub

    QApplication.instance() or QApplication([])
    hub = ChatHub(lambda: {})
    chat, activity = [], []
    hub.message.connect(chat.append)
    hub.activity.connect(activity.append)
    hub._message(ChatMessage(platform="kick", user="", text="moss followed", notice=True, kind="Follow"))
    hub._message(ChatMessage(platform="kick", user="", text="moss subscribed", notice=True, kind="Sub"))
    assert [m.kind for m in activity] == ["Follow"] and [m.kind for m in chat] == ["Sub"]


def test_only_your_own_signed_in_channel_is_watched(monkeypatch):
    from sprigcast.chat import follows
    from sprigcast.output import stream_details

    monkeypatch.setattr(stream_details, "account", lambda p: {"twitch": "Fern", "youtube": "Fern TV"}.get(p, ""))
    assert follows.own_channels({"twitch": "fern", "youtube": "@fern", "kick": "fern"}) == {"twitch", "youtube"}
    assert follows.own_channels({"twitch": "someoneelse"}) == set()
    monkeypatch.setattr(stream_details, "account", lambda p: "")
    assert follows.own_channels({"twitch": "fern", "youtube": "@fern"}) == set()


def test_follows_stop_asking_until_twitch_is_connected_again(monkeypatch):
    """A sign-in without the follower permission logged "couldn't look: MissingScope" every 45 s (Mac, build 41)."""
    from sprigcast.chat import follows

    QApplication.instance() or QApplication([])
    watch = follows.FollowWatch()
    looked = []
    monkeypatch.setattr(watch, "_look", looked.append)
    watch.watch({"twitch"})
    assert looked == ["twitch"] and watch._timers["twitch"].isActive()
    watch._take("twitch", [], "Connect Twitch again once to see follows.")
    assert not watch._timers["twitch"].isActive()
    watch._account_changed("")  # signed out: still waiting
    assert not watch._timers["twitch"].isActive()
    watch._account_changed("someone")
    assert watch._timers["twitch"].isActive() and looked == ["twitch", "twitch"]


def test_a_failing_follows_look_waits_longer_each_time_and_logs_rarely(monkeypatch, caplog):
    """Signed out of Twitch: a log line every 45 s (14 in 20 min, PC build 6). Now each failed look waits twice as
    long, up to 10 minutes, and a look that works goes back to every 45 s."""
    import logging

    from sprigcast.chat import follows

    QApplication.instance() or QApplication([])
    watch = follows.FollowWatch()
    monkeypatch.setattr(watch, "_look", lambda p: None)
    watch.watch({"twitch"})
    timer = watch._timers["twitch"]
    with caplog.at_level(logging.INFO, logger="sprigcast.chat.follows"):
        for _ in range(10):
            watch._take("twitch", [], "\nTwitchAuthError")
    assert timer.interval() == follows.BACK_OFF_MS and timer.isActive()
    lines = [r.getMessage() for r in caplog.records if "couldn't look" in r.getMessage()]
    assert len(lines) == 2  # the first failure, and reaching the longest wait
    watch._take("twitch", [("1", "a")], "")
    assert timer.interval() == follows.EVERY_MS["twitch"]
    watch.watch(set())


def test_an_old_twitch_sign_in_gets_a_connect_again_button(monkeypatch):
    """Mikedog151's export 2026-12-09-1754: follows failed with MissingScope and the note said so, but nothing
    did it. The button opens Twitch's sign-in over the old one."""
    QApplication.instance() or QApplication([])
    panel = activity_panel.ActivityPanel()
    opened = []
    monkeypatch.setattr("sprigcast.app.modal.modal", lambda dialog: opened.append(type(dialog).__name__))
    monkeypatch.setattr("sprigcast.app.twitch_connect.TwitchConnectDialog",
                        type("TwitchConnectDialog", (), {"__init__": lambda self, parent=None: None}))
    panel.set_note("twitch", "Connect Twitch again once to see follows.")
    assert not panel.reconnect.isHidden()
    panel.reconnect.click()
    assert opened == ["TwitchConnectDialog"]
    panel.set_note("twitch", "")
    assert panel.reconnect.isHidden()
