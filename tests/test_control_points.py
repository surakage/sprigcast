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


def test_giveaway_and_bet(api, monkeypatch):
    """giveaway.* and bet.* (build 7): deck keys for the Chat Bot's !giveaway and !bet."""
    import random as _random

    from sprigcast import chat_draws

    book = chat_draws.Draws(None, rnd=_random.Random(1))
    monkeypatch.setattr(chat_draws, "one", lambda: book)
    monkeypatch.setattr(chat_bot, "load", lambda: {"points": {"enabled": True, "name": "acorns"}})
    paid = []
    monkeypatch.setattr(chat_bot, "spend", lambda key, amount, why="": True)
    monkeypatch.setattr(chat_bot, "add_points", lambda key, amount, name="", earned=True: paid.append((key, amount)))
    assert api.run("giveaway.get", {}) == {"giveaway": None}
    assert api.run("giveaway.open", {"cost": 5, "most": 3})["giveaway"]["cost"] == 5
    wallet = chat_bot._draws_wallet(chat_bot.load())
    book.buy({"key": "twitch:42", "name": "Fern", "place": "twitch"}, 2, wallet)
    assert api.run("giveaway.close", {})["giveaway"]["open"] is False
    won = api.run("giveaway.draw", {})
    assert won["winner"] == {"user": "Fern", "platform": "twitch", "tickets": 2} and "twitch:42" not in str(won)
    assert api.run("giveaway.draw", {})["winner"] is None
    assert api.run("giveaway.end", {"refund": True}) == {"people": 0, "refunded": True}
    with pytest.raises(ApiError) as caught:
        api.run("giveaway.close", {})
    assert caught.value.code == "not_found"

    assert api.run("bet.open", {"title": "Win?", "choices": ["Yes", "No"]})["bet"]["title"] == "Win?"
    with pytest.raises(ApiError) as caught:
        api.run("bet.open", {"title": "Again?", "choices": ["Yes", "No"]})
    assert caught.value.code == "busy"
    book.place({"key": "kick:7", "name": "Moss", "place": "kick"}, 1, 50, wallet)
    assert api.run("bet.lock", {})["bet"]["locked"] is True
    with pytest.raises(ApiError):
        api.run("bet.settle", {"choice": 3})
    out = api.run("bet.settle", {"choice": 1})
    assert out["top"] == {"user": "Moss", "points": 50} and out["winners"] == 1 and ("kick:7", 50) in paid
    assert api.run("bet.get", {}) == {"bet": None}
    with pytest.raises(ApiError):
        api.run("bet.open", {"title": "One?", "choices": ["Only"]})

    monkeypatch.setattr(chat_bot, "load", lambda: {"points": {"enabled": False, "name": "acorns"}})
    with pytest.raises(ApiError) as caught:
        api.run("giveaway.open", {})
    assert caught.value.code == "not_allowed" and "chatbot.draws" in FEATURES


def test_camel_case_spellings_of_plugin_actions():
    from sprigcast.control.native import ACTION_ALIASES

    assert ACTION_ALIASES["voiceChanger.switch"] == "voice_changer.switch"
    assert ACTION_ALIASES["doodles.takeDown"] == "doodles.take_down"
