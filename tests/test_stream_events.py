"""Stream events shared by plugins (sprigcast/events.py) and the Twitch EventSub link (chat/twitch_events.py)."""

import pytest

from sprigcast import events
from sprigcast.events import StreamEvent, from_twitch, sample


@pytest.fixture
def bus(monkeypatch):
    fresh = events.Events()
    monkeypatch.setattr(events, "EVENTS", fresh)
    return fresh


def test_each_twitch_kind_becomes_an_event():
    f = from_twitch("channel.follow", {"user_name": "Leafy", "user_id": "7"}, "m1")
    assert (f.kind, f.user, f.user_id, f.id, f.platform) == ("follow", "Leafy", "7", "m1", "twitch")
    assert from_twitch("channel.subscribe", {"user_name": "A", "tier": "1000", "is_gift": False}).tier == "1"
    assert from_twitch("channel.subscribe", {"user_name": "A", "tier": "1000", "is_gift": True}) is None
    r = from_twitch("channel.subscription.message", {"user_name": "A", "tier": "2000", "cumulative_months": 9,
                                                     "message": {"text": "hi"}})
    assert (r.kind, r.tier, r.amount, r.text) == ("resub", "2", 9, "hi")
    g = from_twitch("channel.subscription.gift", {"user_name": "A", "user_id": "1", "total": 5, "tier": "1000",
                                                  "is_anonymous": True})
    assert (g.kind, g.user, g.user_id, g.amount) == ("gift", "", "", 5)
    c = from_twitch("channel.cheer", {"user_name": "B", "bits": 250, "message": "Cheer250 gg"})
    assert (c.kind, c.amount, c.text) == ("cheer", 250, "Cheer250 gg")
    raid = from_twitch("channel.raid", {"from_broadcaster_user_name": "Sloth", "from_broadcaster_user_id": "3",
                                        "viewers": 42})
    assert (raid.kind, raid.user, raid.amount) == ("raid", "Sloth", 42)
    red = from_twitch("channel.channel_points_custom_reward_redemption.add",
                      {"id": "x9", "user_name": "C", "user_input": "pick me",
                       "reward": {"title": "Hydrate", "id": "r1", "cost": 500}})
    assert red.ref == "x9"
    assert (red.kind, red.reward, red.reward_id, red.amount, red.text) == ("redeem", "Hydrate", "r1", 500, "pick me")
    assert from_twitch("stream.online", {}).kind == "online"
    assert from_twitch("stream.offline", {}).kind == "offline"
    assert from_twitch("channel.update", {}) is None


def test_listeners_hear_each_event_once_and_one_failing_doesnt_stop_others(bus):
    heard = []

    def bad(event):
        raise RuntimeError("oops")

    bus.listen(bad)
    bus.listen(heard.append)
    assert bus.push(StreamEvent("follow", "twitch", user="A", id="x"))
    assert not bus.push(StreamEvent("follow", "twitch", user="A", id="x"))  # a reconnect sent it again
    assert [e.user for e in heard] == ["A"]
    version, recent = bus.snapshot()
    assert version == 1 and recent[0].at > 0


def test_wanting_events_asks_the_app_to_look_again(bus):
    looks = []
    bus.on_want_changed = lambda: looks.append(bus.wanted())
    bus.want("alerts", True)
    bus.want("emotes", True)
    bus.want("alerts", False)
    bus.want("emotes", False)
    assert looks == [True, False]


def test_test_events(bus, monkeypatch):
    from sprigcast.control.native import ApiError

    monkeypatch.setattr(events, "EVENTS", bus)
    assert events.test_action(None, {"kind": "raid"}) == {"sent": "raid"}
    assert bus.snapshot()[1][-1].test
    with pytest.raises(ApiError):
        events.test_action(None, {"kind": "nope"})
    for kind in events.KINDS:
        assert sample(kind).kind == kind


def test_only_what_the_sign_in_allows_is_asked_for():
    from sprigcast.chat import twitch_events as te

    bodies, missing = te.subscriptions("42", {"channel:manage:redemptions"})
    kinds = [b["type"] for b in bodies]
    assert "channel.raid" in kinds and "stream.online" in kinds
    assert "channel.channel_points_custom_reward_redemption.add" in kinds
    assert "channel.follow" in missing and "channel.cheer" in missing
    follow = te.subscriptions("42", {"moderator:read:followers"})[0]
    assert {"type": "channel.follow", "version": "2",
            "condition": {"broadcaster_user_id": "42", "moderator_user_id": "42"}} in follow
    raid = next(b for b in bodies if b["type"] == "channel.raid")
    assert raid["condition"] == {"to_broadcaster_user_id": "42"}
    assert te.missing_words(missing) == "follows, subs and bits"
    assert te.missing_words(["channel.cheer"]) == "bits"


def test_the_new_permissions_are_asked_for_at_connect():
    from sprigcast.output import twitch_auth

    assert set(twitch_auth.EVENT_SCOPES) <= set(twitch_auth.SCOPES.split())


@pytest.fixture
def link(monkeypatch, bus):
    pytest.importorskip("PySide6.QtWebSockets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.chat import twitch_events as te

    monkeypatch.setattr(te, "EVENTS", bus)
    asked = []
    monkeypatch.setattr(te, "_subscribe", lambda session, done: (asked.append(session), done(["channel.cheer"], "")))
    t = te.TwitchEvents()
    t.asked = asked
    t._wanted = True
    t.socket = object()
    yield t
    t._wanted = False
    t.socket = None
    t._quiet.stop()


def test_welcome_subscribes_and_notifications_are_pushed(link, bus):
    import time

    from PySide6.QtCore import QCoreApplication

    link.handle({"metadata": {"message_type": "session_welcome"}, "payload": {"session": {"id": "S1"}}}, link.socket)
    for _ in range(50):
        QCoreApplication.processEvents()
        if link.state.startswith("live"):
            break
        time.sleep(0.01)
    assert link.asked == ["S1"] and link.state == "live (connect Twitch again once for bits)"
    note = {"metadata": {"message_type": "notification", "message_id": "n1"},
            "payload": {"subscription": {"type": "channel.follow"}, "event": {"user_name": "Fern"}}}
    link.handle(note, link.socket)
    link.handle(note, link.socket)
    assert [e.user for e in bus.snapshot()[1]] == ["Fern"]
    link.handle(note, object())  # a socket that isn't ours any more: ignored
    assert len(bus.snapshot()[1]) == 1


def test_a_reconnect_keeps_the_subscriptions(link, monkeypatch):
    opened = []
    monkeypatch.setattr(link, "_open", lambda: opened.append(link._url))
    closed = []
    monkeypatch.setattr(link, "_close", lambda s: closed.append(s))
    old = link.socket
    link.handle({"metadata": {"message_type": "session_reconnect"},
                 "payload": {"session": {"reconnect_url": "wss://eventsub.wss.twitch.tv/ws?x=1"}}}, old)
    assert opened == ["wss://eventsub.wss.twitch.tv/ws?x=1"] and link._old is old
    new = object()
    link.socket = new
    link.handle({"metadata": {"message_type": "session_welcome"}, "payload": {"session": {"id": "S2"}}}, new)
    assert link.asked == [] and closed == [old] and link._old is None  # no new subscriptions


def test_a_lost_sign_in_backs_off_instead_of_retrying_every_12_seconds(link, monkeypatch):
    """Dew's PC, 2026-12-10: with the sign-in lost, every welcome reset the back-off, nothing subscribed, Twitch
    closed the link ~10 s later, and it retried every 12 s all night (2,230 times)."""
    from sprigcast.chat import twitch_events as te

    monkeypatch.setattr(te, "_subscribe", lambda session, done: done([], "Twitch sign-in expired"))
    waits = []
    monkeypatch.setattr(link._retry, "start", lambda ms: waits.append(ms // 1000))
    monkeypatch.setattr(link, "_close", lambda s: None)
    monkeypatch.setattr(link, "_dropped", lambda why, real=link._dropped: (setattr(link, "socket", None), real(why)))
    for _ in range(5):
        link.socket = object()
        link.handle({"metadata": {"message_type": "session_welcome"}, "payload": {"session": {"id": "S"}}},
                    link.socket)
        link._on_subscribed([], "Twitch sign-in expired")  # (the thread's answer, delivered here directly)
        link._dropped("disconnected")
    assert waits == list(te.BACKOFF[:5])
    link.socket = object()
    link._on_subscribed([], "")  # subscribed at last: a later drop starts over
    link._dropped("disconnected")
    assert waits[-1] == te.BACKOFF[0]


def test_a_dropped_links_late_subscribe_answer_is_ignored(link, monkeypatch):
    """A link that dropped while it subscribed: its "subscribed" answer, arriving after a new link opened, said
    "live" and reset the back-off for a link that hadn't subscribed yet."""
    from sprigcast.chat import twitch_events as te

    held = []
    monkeypatch.setattr(te, "_subscribe", lambda session, done: held.append(done))
    monkeypatch.setattr(link, "_close", lambda s: None)
    link.socket = object()
    link.handle({"metadata": {"message_type": "session_welcome"}, "payload": {"session": {"id": "OLD"}}}, link.socket)
    link._session = "NEW"  # dropped, and a new link was welcomed meanwhile
    link._tries, link.state = 3, "connecting"
    link._on_subscribed([], "", "OLD")
    assert link._tries == 3 and link.state == "connecting"
    link._on_subscribed([], "", "NEW")
    assert link._tries == 0 and link.state == "live"
    link.stop()


def test_an_expired_sign_in_waits_for_twitch_to_be_connected_again(link, monkeypatch):
    """Owner's PC, build 18: with the sign-in expired the link reconnected about once a minute all night, and 3,386
    of the day's 8,390 log lines were "not followed (Twitch sign-in expired...)"."""
    from sprigcast.chat import twitch_events as te
    from sprigcast.output import twitch_auth

    waits = []
    monkeypatch.setattr(link._retry, "start", lambda ms: waits.append(ms // 1000))
    monkeypatch.setattr(link, "_close", lambda s: None)
    link._on_subscribed([], te.EXPIRED)
    assert link.socket is None and link.state == f"offline: {te.EXPIRED}" and waits == [te.EXPIRED_LOOK_S]
    monkeypatch.setattr(twitch_auth, "renew_refused", lambda: True)
    link._open()  # still expired: no link, just another look later
    assert link.socket is None and waits == [te.EXPIRED_LOOK_S] * 2
    monkeypatch.setattr(twitch_auth, "renew_refused", lambda: False)
    link._open()  # connected again: the link opens
    assert link.socket is not None and link.state == "connecting"
    link.stop()


def test_subscribing_stops_at_the_first_expired_answer(monkeypatch):
    from sprigcast.chat import twitch_events as te
    from sprigcast.output import twitch_auth

    sent = []
    monkeypatch.setattr(twitch_auth, "_load", lambda: {"user_id": "1", "scope": ["bits:read"]})
    monkeypatch.setattr(twitch_auth, "renew_refused", lambda: True)

    def refuse(*a):
        sent.append(a)
        raise twitch_auth.TwitchAuthError("Twitch sign-in expired. Reconnect in Settings → Stream.")

    monkeypatch.setattr(twitch_auth, "helix_send", refuse)
    answers = []
    te._subscribe("S", lambda missing, error: answers.append(error))
    assert len(sent) == 1 and answers == [te.EXPIRED]
