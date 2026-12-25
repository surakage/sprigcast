"""Alerts and the viewer's partner critter (plan part 5, user 2026-12-25): it cheers in the medal with its level on a
chip, and a viewer with a partner gets a Partner Hello on their first chat line of the day."""

import pytest

from sprigcast import partners
from sprigcast.chat import ChatMessage
from sprigcast.chat.feed import FEED
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def al(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.store import alerts

    board = partners.Partners(tmp_path / "critter-partners.json")
    monkeypatch.setattr(partners, "PARTNERS", board)
    monkeypatch.setattr(partners, "_BY_NAME", {"version": -1, "names": {}})  # (an earlier test's board had this version)
    board.choose_starter("twitch:42", "Fern", 1)
    monkeypatch.setattr(alerts, "_HELLOS", {"version": -1, "seen_at": None, "day": "", "greeted": set()})
    FEED.clear()
    yield alerts
    FEED.clear()


def test_a_viewer_with_a_partner_has_it_on_their_alert(al):
    got = al.partner_of(StreamEvent("follow", "twitch", user="Fern", user_id="42"))
    assert got["critter"] == "moplet" and got["move"] == "cheer" and got["level"] == partners.START_LEVEL
    assert al.partner_of(StreamEvent("follow", "twitch", user="Fern")) == got  # a platform that sends no id
    assert al.partner_of(StreamEvent("follow", "twitch", user="Moss", user_id="7")) is None  # none: never a random one
    assert al.partner_of(StreamEvent("follow", "twitch")) is None


def test_the_partner_cheers_in_the_medal_then_stands(al):
    from PySide6.QtGui import QImage

    event = StreamEvent("follow", "twitch", user="Fern", user_id="42")
    partner = al.partner_of(event)
    cheering = al.cheer_picture(partner["critter"], 3, 150)
    assert isinstance(cheering, QImage) and cheering.width() == 150
    assert cheering.pixelColor(75, 120).alpha() > 0 and cheering.pixelColor(2, 2).alpha() == 0  # feet low, in the middle
    first = al.paint_alert(event, {}, 1.0, 1.0, 1.0, 0, partner)
    later = al.paint_alert(event, {}, 1.0, 1.0, 1.0, 8, partner)
    still = al.paint_alert(event, {}, 1.0, 1.0, 1.0, -1, partner)
    assert first.width() == later.width() == still.width() == al.W
    assert first != later and later != still  # it moves, then stands as its picture


def test_partner_hello_on_a_first_line_of_the_day_only(al):
    assert al.hellos(True) == []  # what chat said before is never greeted
    FEED.push(ChatMessage("twitch", "Fern", "good morning!", user_id="42"))
    FEED.push(ChatMessage("twitch", "Moss", "hi", user_id="7"))  # no partner: no hello
    got = al.hellos(True)
    assert [(e.kind, e.user, e.text) for e in got] == [("hello", "Fern", "good morning!")]
    FEED.push(ChatMessage("twitch", "Fern", "second line", user_id="42"))
    assert al.hellos(True) == []
    assert al.hellos(True) == []  # (a quiet chat: nothing looked at)


def test_no_hello_off_air_or_for_your_own_lines(al):
    al.hellos(True)
    FEED.push(ChatMessage("twitch", "Fern", "testing", user_id="42"))
    assert al.hellos(False) == []
    partners.PARTNERS.choose_starter("twitch:9", "Me", 4)
    FEED.push(ChatMessage("twitch", "Me", "hello chat", user_id="9", badges=("broadcaster",)))
    assert al.hellos(True) == []


def test_partner_hello_is_an_alert_of_its_own_on_every_place(al):
    for place in al.PLACE_KINDS:
        assert al.HELLO in al.PLACE_KINDS[place]
        assert al.wanted(StreamEvent("hello", place, user="Fern"), {})
        assert not al.wanted(StreamEvent("hello", place, user="Fern"), {al.place_key(place, "hello", "on"): False})
    card = al.alert_card(StreamEvent("hello", "twitch", user="Fern", user_id="42", text="hi"), {})
    assert card.top == "Partner Hello" and card.line == "Stopped by with Moplet" and card.say == "hi"
