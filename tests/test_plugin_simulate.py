"""Simulate (user 2026-12-06): each plugin that reacts to Twitch, YouTube or Kick offers made-up events; its Preview
paints one (sample(simulation=...)) and its leaf shows one (simulate) without anything reaching a platform or chat."""

import importlib
import time

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast import community, events  # noqa: E402
from sprigcast.core.source import Source  # noqa: E402

PLUGINS = ("alerts", "chat_walkers", "critter_battles", "critter_catch", "emote_wall", "fan_crown", "first_five", "punishments",
           "roll_call")


def _cls(name):
    mod = importlib.import_module(f"sprigcast.store.{name}")
    return next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
                and c.__module__ == mod.__name__ and c.simulations({}))


@pytest.fixture(autouse=True)
def _nothing_sent(monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("a simulation reached chat or a platform")
    monkeypatch.setattr(community, "say", refuse)
    monkeypatch.setattr(community, "twitch_call", refuse)
    QApplication.instance() or QApplication([])


def test_the_made_up_events_cover_each_platform():
    found = events.simulations_for(("follow", "sub"))
    assert {p for _, _, p in found} == {"twitch", "youtube", "kick"}
    assert ("youtube:sub", "Member", "youtube") in found
    event = events.simulated("kick:follow")
    assert event.test and event.platform == "kick" and event.kind == "follow" and event.user
    with pytest.raises(ValueError):
        events.simulated("myspace:poke")


@pytest.mark.parametrize("name", PLUGINS)
def test_each_simulation_paints_and_shows_on_the_leaf(name):
    cls = _cls(name)
    offered = cls.simulations(dict(cls.defaults))
    assert offered and all(p in ("twitch", "youtube", "kick", "tiktok") for _, _, p in offered)
    for sid, label, _ in offered:
        assert label and cls.sample(dict(cls.defaults), simulation=sid) is not None, sid
    source = cls(f"{name}-sim", dict(cls.defaults))
    try:
        assert not source.simulate("nowhere:nothing")
        version = events.EVENTS.version
        assert source.simulate(offered[0][0])
        assert events.EVENTS.version == version  # nothing on the event bus: other plugins never hear it
        frame = None
        for _ in range(30):
            frame = source.video_frame()
            if frame is not None and not hasattr(frame, "ndim"):
                frame = frame.picture()  # the engine's list of pictures (core/drawn.py), painted
            if frame is not None and frame.shape[0] > 2 and frame[..., 3].max() > 0:
                break
            time.sleep(0.07)
        assert frame is not None and frame[..., 3].max() > 0  # something shows
    finally:
        source.stop()


def test_alerts_offers_only_the_kinds_switched_on():
    """Each place has its own switch (Twitch keeps follow_on; Kick has kick_follow_on)."""
    cls = _cls("alerts")
    ids = {sid for sid, _, _ in cls.simulations({"follow_on": False, "kick_follow_on": False})}
    assert "twitch:follow" not in ids and "kick:follow" not in ids and "twitch:raid" in ids
