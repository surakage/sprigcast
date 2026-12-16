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
