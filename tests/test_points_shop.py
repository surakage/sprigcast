"""The Points Shop (viewer_requests.py): Viewer Requests grown into a shop, bought from any chat with the Chat
Bot's one points ledger."""

import time
from types import SimpleNamespace

import pytest

from sprigcast import viewer_requests as vr


@pytest.fixture
def shop(monkeypatch):
    points = {"twitch:1": 1000, "kick:2": 50}
    said, ran = [], []
    vr.forget()
    monkeypatch.setattr(vr, "load", lambda: data)
    monkeypatch.setattr(vr, "save", lambda: None)
    data = {"enabled": True, "list": "Sing a song, 100", "say": True, "waiting": [], "next": 1, "shop": []}
    monkeypatch.setattr(vr, "_points", lambda place="twitch": (True, "Leaves"))
    monkeypatch.setattr(vr, "_say", said.append)

    def spend(key, cost, why=""):
        if points.get(key, 0) < cost:
            return False
        points[key] -= cost
        return True

    import sprigcast.chat_actions  # noqa: F401  (registers the real runners first; the test's replace them)
    from sprigcast import chat_bot, ignored, needs_you

    monkeypatch.setattr(chat_bot, "spend", spend)
    monkeypatch.setattr(chat_bot, "points_of", lambda key: points.get(key, 0))
    monkeypatch.setattr(chat_bot, "save_points", lambda: None)
    monkeypatch.setattr(chat_bot, "refund", lambda key, cost, name="": points.__setitem__(key, points[key] + cost))
    monkeypatch.setattr(chat_bot, "level_of", lambda key, data=None: 3)
    monkeypatch.setattr(chat_bot, "ACTION_RUNNERS", {"sound": lambda m, args, target="": ran.append(target)})
    monkeypatch.setattr(needs_you, "ping", lambda *a, **k: None)
    monkeypatch.setattr(ignored, "skip", lambda m, commands=False: m.user == "ignored")
    monkeypatch.setattr("sprigcast.core.workers.run", lambda job, *a, name="": job())
    vr.new_stream()
    vr._LAST.clear()
    return SimpleNamespace(data=data, points=points, said=said, ran=ran)


def msg(platform, user, uid):
    return SimpleNamespace(platform=platform, user=user, user_id=uid, text="", badges=(), id="", room="")


def test_typed_list_is_the_shop_until_items_are_made(shop):
    assert [i["name"] for i in vr.items()] == ["Sing a song"]
    assert vr.items()[0]["ok"] == "ask"
    told = vr.request("twitch:1", "Pip", "sing-a-song")
    assert "Sent" in told and shop.points["twitch:1"] == 900 and len(shop.data["waiting"]) == 1


def test_items_are_tidied():
    item = vr.tidy_item({"name": "  Air   horn ", "cost": "-5", "ok": "maybe", "stock": "x", "places": ["mars", "kick"],
                         "also": [{"kind": "sound", "target": "Horn"}, "junk"]})
    assert item["id"] == "air-horn" and item["cost"] == 0 and item["ok"] == "ask" and item["stock"] == -1
    assert item["places"] == ["kick"] and item["also"] == [{"kind": "sound", "target": "Horn"}]
    assert vr.tidy_item({"name": ""}) is None


def test_buying_at_once_runs_its_also_does(shop):
    shop.data["shop"] = vr.tidy_shop([{"name": "Air Horn", "cost": 200, "ok": "now", "stock": 2, "each": 1,
                                       "also": [{"kind": "sound", "target": "Horn"}]},
                                      {"name": "Hydrate", "cost": 10, "ok": "ask"}])
    assert vr.buy("twitch:1", "Pip", "1", "twitch") == "@Pip got Air Horn!"
    assert shop.ran == ["Horn"] and shop.points["twitch:1"] == 800 and shop.data["shop"][0]["stock"] == 1
    assert "this stream" in vr.buy("twitch:1", "Pip", "air horn", "twitch")  # each: 1
    assert "has 50" in vr.buy("kick:2", "Moss", "air", "kick").replace("you have", "has")  # not enough points
    vr.new_stream()
    vr._LAST.clear()
    shop.points["twitch:1"] = 1000
    vr.buy("twitch:1", "Pip", "air horn", "twitch")
    assert shop.data["shop"][0]["stock"] == 0
    assert [i["name"] for i in vr.items()] == ["Hydrate"]  # sold out leaves the shop


def test_limits(shop):
    shop.data["shop"] = vr.tidy_shop([{"name": "Big", "cost": 1, "ok": "now", "level": 5},
                                      {"name": "Slow", "cost": 1, "ok": "now", "cooldown_s": 120},
                                      {"name": "Kick only", "cost": 1, "ok": "now", "places": ["kick"]}])
    assert "level 5" in vr.buy("twitch:1", "Pip", "big", "twitch")
    assert vr.buy("twitch:1", "Pip", "slow", "twitch").endswith("got Slow!")
    assert "ready again in 2 min" in vr.buy("twitch:1", "Pip", "slow", "twitch")
    assert "isn't in the shop" in vr.buy("twitch:1", "Pip", "kick only", "twitch")


def test_a_refused_also_gives_the_points_back(shop, monkeypatch):
    from sprigcast import chat_bot

    def broken(m, args, target=""):
        raise ValueError("no such sound")

    monkeypatch.setattr(chat_bot, "ACTION_RUNNERS", {"sound": broken})
    shop.data["shop"] = vr.tidy_shop([{"name": "Horn", "cost": 300, "ok": "now",
                                       "also": [{"kind": "sound", "target": "Gone"}]}])
    vr.buy("twitch:1", "Pip", "horn", "twitch")
    assert shop.points["twitch:1"] == 1000


def test_chat_commands(shop):
    shop.data["shop"] = vr.tidy_shop([{"name": "Horn", "cost": 1500, "ok": "now"},
                                      {"name": "Hello", "cost": 0, "ok": "now"}])
    words = vr.chat_command("shop", [], msg("twitch", "Pip", "1"))
    assert words.startswith("Shop (Leaves): 1. Horn (1,500) · 2. Hello (free)")
    assert vr.chat_command("buy", ["2"], msg("twitch", "Pip", "1")) == "@Pip got Hello!"
    assert vr.chat_command("buy", ["2"], msg("twitch", "ignored", "9")) == ""
    assert vr.chat_command("buy", [], msg("twitch", "Pip", "1")).startswith("Type !buy")
    assert vr.chat_command("hello", [], msg("twitch", "Pip", "1")) is None
    shop.data["enabled"] = False
    assert vr.chat_command("shop", [], msg("twitch", "Pip", "1")) is None


def test_cooldown_words_in_seconds(shop):
    item = vr.tidy_item({"name": "Ping", "cooldown_s": 30})
    vr._LAST[item["id"]] = time.time()
    assert "s." in vr.why_not(item, "twitch:1", "twitch")
