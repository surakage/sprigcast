"""New Year live, 2026-12-31: a plugin wrote to Kick's chat after Kick had ended while Twitch went on, and 18 TikTok
lines were dropped after two minutes each with TikFinity closed, without a word to the streamer."""

import logging

import pytest

from sprigcast import chat_bot, chat_extras, community
from sprigcast.chat import moderation, tikfinity, tikfinity_send


@pytest.fixture
def live(monkeypatch):
    now = {"places": {"twitch"}, "tiktok": False}
    monkeypatch.setattr(chat_extras, "live_places", lambda: now["places"])
    monkeypatch.setattr(tikfinity, "tiktok_live", lambda now_=None: now["tiktok"])
    return now


def test_a_plugins_own_line_skips_a_place_that_ended(live, caplog):
    with caplog.at_level(logging.INFO, logger=chat_extras.log.name):
        assert chat_extras.still_live(("twitch", "kick"), "the winner") == ("twitch",)
    assert "the winner not said on kick (not live there)" in caplog.text
    live["tiktok"] = True  # TikTok LIVE Studio or the phone: SprigCast doesn't send it
    assert chat_extras.still_live(["twitch", "tiktok"]) == ("twitch", "tiktok")


@pytest.mark.parametrize("places", [None, set(), {"twitch", "custom"}])
def test_it_goes_everywhere_when_the_places_cant_be_told(live, places):
    """No window yet, live from another app, or a custom place that may be a restream to any of them."""
    live["places"] = places
    assert chat_extras.still_live(("twitch", "kick")) == ("twitch", "kick")


def test_tell_says_it_only_where_youre_live(live, monkeypatch):
    said = []
    monkeypatch.setattr(community, "say_on", lambda place, text: said.append(place))
    community.tell(("twitch", "kick"), "Fern won the month!")
    community.tell(("twitch", "kick"), "")
    assert said == ["twitch"]


def test_critter_bingo_answers_a_viewer_anywhere_but_calls_only_where_live(live, monkeypatch):
    from sprigcast.store import critter_bingo

    said = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=(), **k: said.append((text, tuple(places))))
    monkeypatch.setattr(critter_bingo, "_SETTINGS", {})
    critter_bingo._say("Critter Bingo is starting!")
    critter_bingo._say("Your card", ("kick",))
    assert said == [("Critter Bingo is starting!", ("twitch",)), ("Your card", ("kick",))]


@pytest.fixture
def closed(monkeypatch):
    """Sending on, TikFinity's app closed."""
    told = []
    monkeypatch.setattr(tikfinity_send, "ready", lambda: True)
    monkeypatch.setattr(tikfinity, "STATUS", [f"offline: {tikfinity.NOT_OPEN}"])
    monkeypatch.setattr(tikfinity_send, "STATUS", ["waiting"])
    monkeypatch.setattr(tikfinity_send, "_SERVER", [None])
    monkeypatch.setattr(tikfinity_send, "ON_LOST", [told.append])
    monkeypatch.setattr(tikfinity_send, "_TRY", [False])
    tikfinity_send._TOLD.clear()
    tikfinity_send._QUEUE.clear()
    yield told
    tikfinity_send._TOLD.clear()
    tikfinity_send._QUEUE.clear()


def test_a_tiktok_line_with_tikfinity_closed_is_refused_and_you_are_told_once(closed, monkeypatch, caplog):
    monkeypatch.setattr(chat_bot, "_targets", lambda place: [(place, "TikFinity")])
    with caplog.at_level(logging.INFO):
        for _ in range(3):
            chat_bot._send_now("Hello there", ("tiktok",), True, "timer:t1")
    assert closed == [tikfinity_send.CLOSED] and not tikfinity_send._QUEUE
    assert chat_bot.refusals()["timer:t1"]["tiktok"] == tikfinity_send.CLOSED
    assert "line sent" not in caplog.text and "Hello" not in caplog.text
    assert "the streamer is told lines aren't getting out (TikFinity isn't open)" in caplog.text
    monkeypatch.setattr(tikfinity, "STATUS", ["live"])  # open again: it goes, and the row is clear
    with caplog.at_level(logging.INFO):
        chat_bot._send_now("Hello there", ("tiktok",), True, "timer:t1")
    assert len(tikfinity_send._QUEUE) == 1 and "timer:t1" not in chat_bot.refusals()
    assert "chat bot: line queued for tiktok (timer:t1)" in caplog.text


def test_a_taken_port_is_said(closed, monkeypatch):
    monkeypatch.setattr(tikfinity_send, "STATUS", ["error: port 8080 is taken (is Streamer.bot open?)"])
    with pytest.raises(moderation.ModerationError, match="port is taken"):
        moderation.say("tiktok", "", "hi")
    assert closed == [tikfinity_send.PORT_TAKEN]


def test_a_dropped_line_says_tikfinity_never_linked(closed, monkeypatch):
    monkeypatch.setattr(tikfinity, "STATUS", ["live"])  # the app is open, its Streamer.bot link isn't
    sender = tikfinity_send.TikFinitySender()
    assert tikfinity_send.say("one")
    sender.drain(now=tikfinity_send._QUEUE[0][1] + tikfinity_send.WAIT_S + 1)
    assert closed == [tikfinity_send.UNLINKED]


def test_going_live_on_tiktok_with_tikfinity_closed_is_said_before_any_line(closed, live, monkeypatch):
    tries = []
    monkeypatch.setattr(tikfinity, "poke", lambda: tries.append(1))
    sender = tikfinity_send.TikFinitySender()
    sender.drain(now=100.0)
    assert closed == [] and tries == []  # not live on TikTok: nothing to say
    live["places"] = {"twitch", "tiktok"}
    sender.drain(now=105.0)
    assert closed == []  # looked at every LOOK_S
    sender.drain(now=100.0 + tikfinity_send.LOOK_S)
    assert closed == [tikfinity_send.CLOSED] and tries == [1]


def test_an_app_isnt_told_a_tiktok_line_went_while_tikfinity_is_closed(closed, monkeypatch):
    monkeypatch.setattr(chat_bot, "_targets", lambda place: [(place, "TikFinity")])
    assert not chat_bot.can_say("tiktok") and chat_bot.can_say("twitch")
    monkeypatch.setattr(tikfinity, "STATUS", ["live"])
    assert chat_bot.can_say("tiktok")
