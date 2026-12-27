"""The Control API for Chat Bot Points and the points games (2026-12-27 deck update), Critter Battles' clear and Goal
Tracker's Raise Target By."""

import pytest
from test_control_api import FakeHost, _collection

from sprigcast import chat_bot, chat_games
from sprigcast.control.native import FEATURES, ApiError, NativeApi


@pytest.fixture
def api(monkeypatch):
    ledger = {"viewers": {"twitch:42": {"name": "Fern", "points": 300, "earned": 900, "month": 120}}, "owners": {}}
    monkeypatch.setattr(chat_bot, "_ledger", lambda: ledger)
    monkeypatch.setattr(chat_bot, "_owned", lambda key: True)
    monkeypatch.setattr(chat_bot, "save_points", lambda: None)
    monkeypatch.setattr(chat_bot, "rank_of", lambda key, period="month": 1)
    return NativeApi(FakeHost(_collection()))


def test_points_get_and_give(api):
    out = api.run("points.get", {"platform": "twitch", "user": "@fern"})
    assert out == {"user": "Fern", "platform": "twitch", "points": 300, "month": 120, "earned": 900, "rank": 1}
    assert api.run("points.give", {"platform": "twitch", "user": "Fern", "amount": -50})["points"] == 250
    for bad, code in (({"platform": "twitch", "user": "Nobody", "amount": 5}, "not_found"),
                      ({"platform": "mars", "user": "Fern", "amount": 5}, "bad_request"),
                      ({"platform": "twitch", "user": "Fern", "amount": 0}, "bad_request")):
        with pytest.raises(ApiError) as caught:
            api.run("points.give", bad)
        assert caught.value.code == code


def test_points_top_and_big_wins(api, monkeypatch):
    monkeypatch.setattr(chat_bot, "leaders", lambda period, count: [
        {"key": "kick:7", "name": "Moss", "score": 80, "points": 10}])
    assert api.run("points.top", {"period": "all"}) == {
        "period": "all", "top": [{"user": "Moss", "platform": "kick", "score": 80, "points": 10}]}
    monkeypatch.setattr(chat_bot, "games_board", lambda key, count: {
        "wins": [{"key": "twitch:42", "name": "Fern", "best": 900}], "streak": None, "mine": None})
    out = api.run("points.bigWins", {})
    assert out == {"wins": [{"user": "Fern", "platform": "twitch", "best": 900}], "streak": None}
    assert "twitch:42" not in str(out)
    with pytest.raises(ApiError):
        api.run("points.top", {"period": "year"})


def test_points_games_toggle(api, monkeypatch):
    kept = {"games": chat_games.clean({"enabled": False})}
    monkeypatch.setattr(chat_bot, "load", lambda: {"games": dict(kept["games"], on=dict(kept["games"]["on"]))})
    monkeypatch.setattr(chat_bot, "save", lambda data: kept.update(games=data["games"]) or data)
    assert api.run("points.games", {})["on"] is True
    out = api.run("points.games", {"game": "slots", "on": False})
    assert out["on"] is True and out["games"]["slots"] is False and out["games"]["pot"] is True
    with pytest.raises(ApiError):
        api.run("points.games", {"game": "wins"})


def test_battles_clear():
    from sprigcast import team_battle
    from sprigcast.store import critter_battles

    team_battle.BATTLES.line.append(object())
    out = critter_battles._clear(None, {})
    assert out == {"ended": False, "dropped": 1} and not team_battle.BATTLES.line


def test_feature():
    assert "points" in FEATURES
