"""The Control API for the Chat Bot upgrades (2026-12-16): Command Stats, Test Chat and the raffle."""

import pytest
from test_control_api import FakeHost, _collection

from sprigcast import chat_bot, chat_extras
from sprigcast.control.native import FEATURES, ApiError, NativeApi


@pytest.fixture
def api():
    return NativeApi(FakeHost(_collection()))


def test_stats_and_try(api, monkeypatch):
    monkeypatch.setattr(chat_bot, "stats", lambda: {"commands": {}, "timers": {}, "never": ["uptime"], "last": {}})
    assert api.run("chatbot.stats", {})["never"] == ["uptime"]
    asked = []
    monkeypatch.setattr(chat_bot, "try_line", lambda *a: asked.append(a) or {"reply": "hi", "does": [], "why": ""})
    assert api.run("chatbot.try", {"text": "!hi", "who": "moderators"})["reply"] == "hi"
    assert asked == [("!hi", "twitch", "moderators", "Moplet")]
    with pytest.raises(ApiError) as caught:
        api.run("chatbot.try", {"text": "!hi", "who": "kings"})
    assert caught.value.code == "bad_request"


def test_raffle_counts_and_draws(api, monkeypatch):
    monkeypatch.setattr(chat_extras.STREAM, "entries", {"t:1": ("Fern", "kick")})
    assert api.run("chatbot.raffle", {}) == {"entries": 1}
    assert api.run("chatbot.raffle", {"draw": True}) == {"entries": 1, "winner": {"user": "Fern", "platform": "kick"}}
    assert api.run("chatbot.raffle", {"draw": True}) == {"entries": 0, "winner": None}


def test_feature():
    assert "chatbot.extras" in FEATURES


def test_bloom_and_sprig_rename(api):
    asked = []
    api.host.rename_scene = lambda scene, name: (asked.append((scene.id, name)), setattr(scene, "name", name))
    out = api.run("bloom.rename", {"bloom": "Chatting", "name": " Talk "})
    assert asked == [("chat-h", "Talk")] and out["bloom"] == "Talk" and out["bloomId"] == "chat-h"
    assert [t["bloomId"] for t in out["twins"]] == ["chat-v"]
    assert api.run("sprig.rename", {"sprig": "Frame", "name": "Border"})["sprig"] == "Border"
    with pytest.raises(ApiError) as caught:
        api.run("bloom.rename", {"bloom": "Talk", "name": "  "})
    assert caught.value.code == "bad_request"
    assert "bloom.rename" in FEATURES


def test_a_connected_apps_try_runs_on_a_helper(api, monkeypatch):
    """A Sap reads the web: an app's chatbot.try answers later, with the window things read on the window first."""
    from concurrent.futures import Future

    from sprigcast.control.native import Later

    asked = []
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {"!catch": "Critter Catch"})
    monkeypatch.setattr(chat_extras, "blooms_on_air", lambda: [("b1", "Main")])
    monkeypatch.setattr(chat_bot, "deaths_now", lambda api=None: "7")
    monkeypatch.setattr(chat_bot, "try_line", lambda *a, **k: asked.append((a, k)) or {"reply": "hi"})
    api.later_ok = True
    later = api.run("chatbot.try", {"text": "!hi"})
    assert isinstance(later, Later) and asked == []
    future = Future()
    future.set_result(later.job())
    assert later.then(future) == {"reply": "hi"}
    assert asked == [(("!hi", "twitch", "everyone", "Moplet"),
                      {"taken": {"!catch": "Critter Catch"}, "on_air": [("b1", "Main")], "deaths": "7"})]
