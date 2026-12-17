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
