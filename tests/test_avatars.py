"""Viewers' profile pictures on alert cards (user 2026-12-08, as Streamer.bot does): Kick's and YouTube's from the
event, Twitch's from Helix; once per viewer, in memory; the critter until then."""

import dataclasses

import pytest


@pytest.fixture
def qt():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_kick_and_youtube_events_carry_the_picture():
    from sprigcast.chat import kick, youtube

    follow = kick.event_from_kick("channel.followed", {"follower": {"username": "Fern", "user_id": 5,
                                                                     "profile_picture": "https://kick.example/f.png"}})
    assert follow.picture == "https://kick.example/f.png" and follow.user == "Fern"
    hidden = kick.event_from_kick("channel.subscription.gifts", {"gifter": {"is_anonymous": True,
                                                                            "profile_picture": "https://x/y.png"},
                                                                 "giftees": [{}]})
    assert hidden.picture == ""
    item = {"liveChatPaidMessageRenderer": {"id": "a1", "authorName": {"simpleText": "@Moss"},
                                            "authorExternalChannelId": "UC1", "purchaseAmountText": {"simpleText": "$5.00"},
                                            "authorPhoto": {"thumbnails": [{"url": "//yt.example/s32.jpg"},
                                                                           {"url": "//yt.example/s64.jpg"}]}}}
    event = youtube.event_from_item(item)
    assert event is not None and event.picture == "https://yt.example/s64.jpg"


def test_the_alert_card_shows_the_picture_once_it_is_here(qt, monkeypatch):
    from PySide6.QtGui import QColor, QImage

    from sprigcast.core import avatars
    from sprigcast.events import simulated
    from sprigcast.store import alerts

    event = dataclasses.replace(simulated("kick:follow"), test=False, user_id="5", picture="https://kick.example/f.png")
    s = dict(alerts.AlertsSource.defaults)
    assert alerts.alert_card(event, s).photo is None  # not asked yet: the critter
    red = QImage(8, 8, QImage.Format.Format_ARGB32)
    red.fill(QColor("#ff0000"))
    fetched = []
    monkeypatch.setattr(avatars, "ON", [True])

    def run(job, *args, name=""):
        fetched.append(args)
        with avatars._LOCK:
            avatars._PICTURES[args[1]] = red

    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", run)
    avatars.want(event)
    avatars.want(event)  # once per viewer
    assert len(fetched) == 1
    card = alerts.alert_card(event, s)
    assert card.photo is red
    image = alerts.paint_alert(event, alerts.event_settings(s, event))
    assert image.width() > 0
