"""YouTube and Kick stream events (user 2026-12-06 "youtube and kick should go next"): members, milestones, gifted
memberships, Super Chats and new subscribers from YouTube; follows, subs, gifted subs and Kicks from Kick. They reach
the same EVENTS bus as Twitch's, so Alerts and the other event plugins fire for them live."""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")

pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication

from sprigcast.chat import kick, youtube
from sprigcast.events import EVENTS, StreamEvent


@pytest.fixture
def heard():
    QApplication.instance() or QApplication([])
    got = []
    EVENTS.listen(got.append)
    yield got
    EVENTS.unlisten(got.append)


def _member(id_, header="", months_text=""):
    body = {"id": id_, "authorName": {"simpleText": "@Fern"}, "authorExternalChannelId": "UCfern",
            "headerSubtext": {"simpleText": header or "Welcome to Sloth Club!"}}
    if months_text:
        body["headerPrimaryText"] = {"runs": [{"text": months_text}]}
        body["message"] = {"runs": [{"text": "still here"}]}
    return {"liveChatMembershipItemRenderer": body}


def test_youtube_chat_items_become_stream_events():
    sub = youtube.event_from_item(_member("a1"))
    assert (sub.kind, sub.platform, sub.user, sub.user_id, sub.id) == ("sub", "youtube", "Fern", "UCfern", "yt-a1")
    resub = youtube.event_from_item(_member("a2", months_text="Member for 6 months"))
    assert (resub.kind, resub.amount, resub.text) == ("resub", 6, "still here")
    assert youtube.event_from_item(_member("a3", months_text="Member for 2 years")).amount == 24
    gift = youtube.event_from_item({"liveChatSponsorshipsGiftPurchaseAnnouncementRenderer": {
        "id": "g1", "authorExternalChannelId": "UCmoss",
        "header": {"liveChatSponsorshipsHeaderRenderer": {
            "authorName": {"simpleText": "@Moss"}, "primaryText": {"runs": [{"text": "Gifted "}, {"text": "5"},
                                                                            {"text": " Sloth Club memberships"}]}}}}})
    assert (gift.kind, gift.user, gift.amount) == ("gift", "Moss", 5)
    paid = youtube.event_from_item({"liveChatPaidMessageRenderer": {
        "id": "p1", "authorName": {"simpleText": "Moss"}, "purchaseAmountText": {"simpleText": "$1,234.50"},
        "message": {"runs": [{"text": "love it"}]}}})
    assert (paid.kind, paid.amount, paid.money, paid.text) == ("cheer", 1234, "$1,234.50", "love it")
    sticker = youtube.event_from_item({"liveChatPaidStickerRenderer": {
        "id": "s1", "authorName": {"simpleText": "Moss"}, "purchaseAmountText": {"simpleText": "€2.00"}}})
    assert (sticker.kind, sticker.money) == ("cheer", "€2.00")
    assert youtube.event_from_item({"liveChatTextMessageRenderer": {"id": "t1", "message": {"runs": []}}}) is None
    assert youtube.event_from_item({"liveChatSponsorshipsGiftRedemptionAnnouncementRenderer": {"id": "r1"}}) is None


def test_youtube_reader_sends_new_events_once_and_none_for_what_chat_already_held(heard):
    reader = youtube.YouTubeChat()
    old = [{"addChatItemAction": {"item": _member("old-1")}}]
    reader._handle(old, fresh=False)  # opening chat: an old Super Chat or member gets no alert
    assert not [e for e in heard if e.id == "yt-old-1"]
    new = [{"addChatItemAction": {"item": _member("new-1")}}]
    reader._handle(new)
    reader._handle(new)  # read again after a reconnect: once
    assert [e.id for e in heard if e.id.startswith("yt-new")] == ["yt-new-1"]


def test_kick_webhooks_become_stream_events():
    follow = kick.event_from_kick("channel.followed", {"follower": {"username": "Fern", "user_id": 5}}, "m1")
    assert (follow.kind, follow.platform, follow.user, follow.user_id, follow.id) == ("follow", "kick", "Fern", "5",
                                                                                     "kick-m1")
    sub = kick.event_from_kick("channel.subscription.new", {"subscriber": {"username": "Fern"}, "duration": 1})
    assert sub.kind == "sub"
    resub = kick.event_from_kick("channel.subscription.renewal", {"subscriber": {"username": "Fern"}, "duration": 7})
    assert (resub.kind, resub.amount) == ("resub", 7)
    gift = kick.event_from_kick("channel.subscription.gifts", {"gifter": {"is_anonymous": True},
                                                               "giftees": [{"username": "a"}, {"username": "b"}]})
    assert (gift.kind, gift.user, gift.amount) == ("gift", "", 2)
    kicks = kick.event_from_kick("kicks.gifted", {"sender": {"username": "Moss", "user_id": 9},
                                                  "gift": {"amount": 100, "name": "Full Send", "message": "gg"}})
    assert (kicks.kind, kicks.amount, kicks.money, kicks.text, kicks.reward) == ("cheer", 100, "100 Kicks", "gg",
                                                                                  "Full Send")
    assert kick.event_from_kick("kicks.gifted", {"gift": {}}) is None
    assert kick.event_from_kick("chat.message.sent", {"content": "hi"}) is None
    assert kick.message_from_event("kicks.gifted", {"sender": {"username": "Moss"},
                                                    "gift": {"amount": 100, "message": "gg"}}).text == \
        "Moss sent 100 Kicks: gg"


def test_kick_reader_sends_events_from_the_relay_once(heard, monkeypatch):
    monkeypatch.setattr(kick.KickChat, "_open", lambda self: None)
    reader = kick.KickChat()
    frame = json.dumps({"type": "event", "event": "channel.followed", "id": "follow-77",
                        "data": {"follower": {"username": "Fern", "user_id": 5}}})
    reader.handle_text(frame)
    reader.handle_text(frame)
    assert [e.kind for e in heard if e.id == "kick-follow-77"] == ["follow"]


def test_new_youtube_subscribers_after_the_first_read_only():
    from sprigcast.output.youtube_subscribers import new_subscribers

    def item(channel, title):
        return {"subscriberSnippet": {"channelId": channel, "title": title}}

    fresh, known = new_subscribers([item("UC1", "Fern"), item("UC2", "Moss")], None)
    assert fresh == [] and known == {"UC1", "UC2"}  # who was there when the stream started: no alerts
    fresh, _ = new_subscribers([item("UC4", "Bud"), item("UC3", "Pip"), item("UC1", "Fern")], known)
    assert [(e.kind, e.platform, e.user) for e in fresh] == [("follow", "youtube", "Pip"), ("follow", "youtube", "Bud")]


def test_alerts_read_money_and_keep_fewest_bits_for_twitch():
    from sprigcast.store import alerts

    s = dict(alerts.AlertsSource.defaults)
    paid = StreamEvent("cheer", "youtube", user="Moss", amount=5, money="$5.00")
    assert alerts.words(paid, s)[0] == "Moss sent a Super Chat of $5.00!"  # V1: YouTube has its own words
    assert alerts.words(StreamEvent("cheer", "twitch", user="Moss", amount=100), s)[0] == "Moss cheered 100 bits!"
    assert alerts.wanted(paid, {**s, "min_bits": 100})  # bits are Twitch's: a $5 Super Chat still shows
    assert not alerts.wanted(StreamEvent("cheer", "twitch", user="Moss", amount=50), {**s, "min_bits": 100})


def test_simulate_offers_super_chats_and_kicks():
    from sprigcast.events import simulated, simulations_for

    ids = [sid for sid, _label, _platform in simulations_for(["cheer"])]
    assert ids == ["twitch:cheer", "youtube:cheer", "kick:cheer"]
    assert simulated("youtube:cheer").money == "$5.00"
