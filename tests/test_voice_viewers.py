"""Viewers' voices from the Twitch extension's Face & Voice page (voice_viewers.py): free picks, Bits, the view."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast import chat_actions, voice_actions, voice_viewers  # noqa: E402
from sprigcast.core import voices  # noqa: E402


@pytest.fixture
def asked(monkeypatch):
    """voice.set's calls, in place of the window's API; the line of voices is voice_actions' own."""
    QApplication.instance() or QApplication([])
    QSettings().remove("voices")
    calls: list[dict] = []

    def run(name, data):
        assert name == "voice.set"
        if data["voice"] == "cave" and data.get("fail"):
            raise chat_actions.ActionError("Too many voices are waiting already.")
        calls.append(dict(data))
        voice_actions._line.append({"run": len(calls), "voice": voices.BY_ID[data["voice"]],
                                    "seconds": data["seconds"], "targets": [], "starts": voice_actions._clock(),
                                    "by": data.get("by", "")})
        return {"startsIn": 0.0 if len(voice_actions._line) == 1 else 30.0}

    monkeypatch.setattr(chat_actions, "_api_run", run)
    voice_actions._line.clear()
    yield calls
    voice_actions._line.clear()
    QSettings().remove("voices")


def test_it_is_off_until_the_streamer_turns_it_on(asked):
    assert voice_viewers.load() == {"on": False, "seconds": 30, "bits": {}, "gifts": {}}
    assert voice_viewers.extension_view(1000.0) is None and voice_viewers.extension_boosts() == []
    assert voice_viewers.extension_pick("k", "ana", "deep") == (False, "Voices aren't on right now.")
    assert voice_viewers.extension_boost("k", "ana", "robot") == (False, "Voices aren't on right now.")
    assert not asked


def test_plain_voices_are_free_and_the_rest_cost_bits(asked):
    voice_viewers.save({"on": True, "seconds": 20, "bits": {"robot": 100, "deep": 25, "cave": 0, "nothing": 50}})
    view = voice_viewers.extension_view(1000.0)
    rows = {row[0]: row for row in view["voices"]}
    assert "clear" not in rows and len(rows) == 66
    assert rows["high"] == ["high", "High Voice", "Basics", "high", "amber", 0]
    assert rows["robot"][5] == 100 and rows["deep"][5] == 25 and rows["cave"][5] == 0 and rows["ghost"][5] == 50
    assert view["on"] is None and view["waiting"] == 0 and view["seconds"] == 20
    boosts = {b[0]: b for b in voice_viewers.extension_boosts()}
    assert boosts["robot"] == ["robot", "Robot · 20s", 100] and "high" not in boosts and "cave" not in boosts
    assert voice_viewers.extension_pick("k", "ana", "robot") == (False, "That voice is for Bits.")
    assert voice_viewers.extension_pick("k", "ana", "clear") == (False, "That voice isn't here.")
    assert not asked


def test_a_pick_plays_and_shows_who_asked(asked):
    voice_viewers.save({"on": True, "seconds": 20, "bits": {}})
    assert voice_viewers.extension_pick("k", "ana", "high") == (True, "High Voice is on!")
    assert asked == [{"voice": "high", "seconds": 20.0, "by": "ana"}]
    view = voice_viewers.extension_view(1000.0)
    assert view["on"][:2] == ["high", "ana"] and 1019 <= view["on"][2] <= 1020 and view["waiting"] == 0
    assert voice_viewers.extension_pick("k", "ana", "deep") == (False, "Yours is still waiting.")  # one each
    assert voice_viewers.extension_boost("k", "ben", "robot") == (True, "Robot is on in 30 s.")
    assert voice_viewers.extension_view(1000.0)["waiting"] == 1


def test_bits_for_a_voice_that_cant_run_arent_spent(asked, monkeypatch):
    voice_viewers.save({"on": True, "seconds": 20, "bits": {}})

    def busy(name, data):
        raise chat_actions.ActionError("Too many voices are waiting already.")

    monkeypatch.setattr(chat_actions, "_api_run", busy)
    assert voice_viewers.extension_boost("k", "ana", "robot") == (False, "Too many voices are waiting already.")
    assert voice_viewers.extension_boost("k", "ana", "no_such_voice") == (False, "That voice isn't here.")


def test_a_price_twitch_cant_sell_becomes_the_nearest_one_it_can(asked):
    """(Heather 2026-12-29) Bits are sold as products of 25, 50, 100, 250 and 500: any other price left the voice
    off the extension's page with no reason given."""
    voice_viewers.save({"on": True, "seconds": 30, "bits": {"robot": 75, "cave": 1000, "ghost": 10, "deep": 30}})
    assert voice_viewers.load()["bits"] == {"robot": 50, "cave": 500, "ghost": 0, "deep": 25}
    assert {b[2] for b in voice_viewers.extension_boosts()} <= {25, 50, 100, 250, 500}


def test_a_tiktok_gift_puts_its_voice_on(asked, monkeypatch):
    """(user 2026-12-30) a voice can name a TikTok gift (TikFinity, Windows): sending it puts that voice on, with the
    Viewers Change Your Voice on (off stops gifts too); one that can't go on is thanked in TikTok chat; only where TikFinity runs."""
    from types import SimpleNamespace

    from sprigcast import chat_bot, community

    monkeypatch.setattr(voice_viewers, "GIFTS_ON", True)
    monkeypatch.setattr(community, "ignored_event", lambda event: False)
    said = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=None: said.append((text, places)))
    voice_viewers._GIFTS_SEEN.clear()
    voice_viewers.save({"on": True, "seconds": 20, "bits": {}, "gifts": {"robot": "Rose", "clear": "galaxy",
                                                                           "nope": "rose"}})
    s = voice_viewers.load()
    assert s["gifts"] == {"robot": "rose"}  # (small letters; Clear Voice and unknown ids left out)

    def sent(reward, who="Fern", ref=""):
        return SimpleNamespace(kind="cheer", platform="tiktok", reward=reward, user=who, user_id=who, id=ref)

    assert voice_viewers.gift(sent("Rose ×10", ref="a")) == "robot"
    assert asked[-1] == {"voice": "robot", "seconds": 20.0, "by": "Fern"}
    assert said[-1] == (f"Fern gave the streamer {voices.BY_ID['robot'].name}!", ("tiktok",))
    assert voice_viewers.gift(sent("Rose ×10", ref="a")) is None and len(asked) == 1  # heard twice
    assert voice_viewers.gift(sent("Galaxy")) is None  # no voice names it
    assert voice_viewers.gift(sent("Rose", ref="b")) is None and "thanks for the Rose" in said[-1][0]  # still waiting
    assert voice_viewers.gift(sent("Rose", "Moss", "c"), {**s, "on": False}) is None and len(asked) == 1
    two = {**s, "gifts": {"tiny": "lion", "deep": "lion"}}  # (Peony) never by chance: the first on the page
    assert voice_viewers.gift(sent("Lion", "Oak", "l1"), two) == "deep"
    monkeypatch.setattr(voice_viewers, "GIFTS_ON", False)
    assert voice_viewers.gift(sent("Rose", "Moss", "d")) is None and len(asked) == 2
