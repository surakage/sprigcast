"""Points Games Card (user 2026-12-23 "implement all", "make sure it is lightweight"): the points games' big moments
on stream, drawn only when its words change."""

import sys

import pytest

from sprigcast import chat_games, plugin_hooks, plugin_store
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def card(tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    assert plugin_store.install(tmp_path / "plugins", next(p for p in plugin_store.catalog()
                                                           if p.id == "points_games")) is None
    chat_games.show("", "")
    yield sys.modules["sprigcast_plugin_points_games"]
    chat_games.show("", "")
    plugin_hooks.output_changed("stream", None)
    plugin_store.remove(tmp_path / "plugins", "points_games")
    assert "points_games" not in known_kinds()


def test_it_shows_a_moment_for_its_seconds_then_hides_and_skips_redraws(card, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(card.time, "monotonic", lambda: clock[0])
    source = create_source("points_games", "g", {"card_seconds": 5})
    assert not source.video_frame()[..., 3].any()  # nothing on: clear once
    assert source.video_frame() is None  # and then no work at all
    chat_games.show("jackpot", "Fern wins 1,500 Leaves!", "Three Sloths!", 1000.0)
    assert source.video_frame()[..., 3].any()
    painted = []
    real = card.paint_fitted
    monkeypatch.setattr(card, "paint_fitted", lambda *a, **k: painted.append(1) or real(*a, **k))
    clock[0] = 1002.0
    source.video_frame()
    assert painted == []  # the same words: the picture is kept, not painted again
    clock[0] = 1006.0
    assert not source.video_frame()[..., 3].any()  # its seconds are up
    assert card.showing({"show_wins": False}, 1001.0) is None  # Show Big Wins off


def test_an_open_pot_counts_down_with_its_vine():
    pot = chat_games.Pot("twitch", 1060.0)
    chat_games.show("pot", "Pot: 300 Leaves", "2 in · !pot <bet> to join", 1000.0, pot)
    from sprigcast.store import points_games as card

    eyebrow, big, small, share, pals = card.showing({}, 1030.0)
    assert (eyebrow, big) == ("Pot Open", "Pot: 300 Leaves") and small.endswith("· 30s") and share == 0.5
    assert card.showing({}, 1060.0) is None and card.showing({"show_pots": False}, 1030.0) is None
    chat_games.show("", "")


def test_a_partner_hops_beside_a_win_then_rests_and_a_duel_loser_droops(card):
    cheer = {"critter": "moplet", "move": "cheer", "level": 9, "touch": "sparkle"}
    droop = {"critter": "pilfurr", "move": "droop", "level": 7, "touch": None}
    chat_games.show("duel", "Fern beats Moss!", "Duel for 250 Leaves", 1000.0, partners=(cheer, None, droop))
    pals = card.showing({}, 1000.5)[4]
    assert pals == (("moplet", "cheer", "sparkle", 5), ("pilfurr", "droop", "", 0))  # no partner: left out
    assert card.showing({}, 1000.0 + card.HOP_S + 0.1)[4][0][3] == 0  # the hop is over: one still picture
    assert card.showing({"show_partners": False}, 1000.5)[4] == ()
    plain = card.paint_fitted("Duel", "Fern beats Moss!", "Duel for 250 Leaves", None, {})
    both = card.paint_fitted("Duel", "Fern beats Moss!", "Duel for 250 Leaves", None, {}, 1.0, pals)
    assert both.width() == plain.width() + 2 * plain.height() and both.height() == plain.height()
    assert card.paint_fitted("Duel", "x", "y", None, {}, 1.0, (("no-such-critter", "cheer", "", 0),)).width() \
        == card.paint_fitted("Duel", "x", "y", None, {}).width()  # no picture: no space kept for it
