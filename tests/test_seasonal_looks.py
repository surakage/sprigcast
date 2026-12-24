"""Seasonal and holiday card looks (user 2026-12-08): generic, one per season/holiday, auto by the calendar."""
import datetime as dt

import pytest

from sprigcast.core import cards, family, seasons, style


@pytest.fixture(scope="module")
def qt():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_every_season_is_a_look_and_parses():
    for s in seasons.SEASONS.values():
        look = style.LOOKS[s.name]
        assert not style.look_problems(look["custom_look"])
        parsed = cards.look_of(style.apply_look({}, look))
        assert parsed.season == s.id
        assert family.kind_of(parsed) == "season"
    import datetime

    # (2026-12-09) the card shows today's season: Seasonal (Auto) is read by the date
    assert cards.look_of(style.apply_look({}, style.LOOKS["Seasonal (Auto)"])).season in (
        "auto", __import__("sprigcast.core.seasons", fromlist=["for_date"]).for_date(datetime.date.today()))


def test_no_birthday_and_no_names():
    words = " ".join(seasons.LOOK_NAMES.values()).lower()
    assert "birthday" not in words and "sloth" not in words and "village" not in words
    for path in seasons.FOLDER.glob("*.svg"):
        text = path.read_text().lower()
        assert "sloth" not in text and "<metadata" not in text and "<image" not in text


def test_calendar():
    pick = lambda s: seasons.for_date(dt.date.fromisoformat(s))  # noqa: E731
    assert pick("2026-12-09") == "christmas"
    assert pick("2026-12-28") == "winter" and pick("2027-01-15") == "winter"
    assert pick("2026-12-31") == "new-year" and pick("2027-01-02") == "new-year" and pick("2027-01-03") == "winter"
    assert pick("2027-02-12") == "valentines" and pick("2027-02-20") == "black-history"
    assert pick("2026-04-02") == "easter" and seasons.easter(2026) == dt.date(2026, 4, 5)
    assert pick("2026-05-10") == "spring" and pick("2026-07-04") == "summer"
    assert pick("2026-10-24") == "fall" and pick("2026-10-31") == "halloween" and pick("2026-11-11") == "veterans"
    assert seasons.thanksgiving(2026) == dt.date(2026, 11, 26)
    assert pick("2026-11-20") == "thanksgiving" and pick("2026-11-26") == "thanksgiving" and pick("2026-11-27") == "fall"


def test_painted_at_the_same_size(qt):
    plain = cards.look_of({})
    card = family.Card(480, 160, family.AMBER, "Ad Break", big="1:30", time=True, foot=("bar", 0.5))
    base = family.paint(card, plain, 160)
    for s in seasons.SEASONS.values():
        look = cards.look_of(style.apply_look({}, style.LOOKS[s.name]))
        img = family.paint(card, look, 160)
        assert (img.width(), img.height()) == (base.width(), base.height())
    drawn = {"halloween", "new-year", "thanksgiving"}  # (2026-12-24) these came with the medallion card: no old art
    assert all(seasons.renderer(f"{s}-{part}") for s in seasons.IDS if s not in drawn for part in ("cap", "corner"))
