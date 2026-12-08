"""(user 2026-12-08) Overlay cards: Stay On Screen, or Hide After a few seconds, fading in and out (core/showing.py)."""
import numpy as np

from sprigcast.core import showing


def _clock(monkeypatch, start=100.0):
    now = [start]
    monkeypatch.setattr(showing.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(showing, "FADE_IN", 0.3)
    monkeypatch.setattr(showing, "FADE_OUT", 0.6)
    monkeypatch.setattr(showing, "PLACED", True)
    return now


def test_a_placed_card_shows_for_its_seconds_then_fades(monkeypatch):
    now = _clock(monkeypatch)
    show = showing.Showing(placed_for=5)
    full = np.full((4, 8, 4), 200, np.uint8)
    for _ in range(4):
        now[0] += 0.1
        show.step(show.placing())
    assert show.out(full) is full  # faded in fully: the picture as it came
    now[0] += 5
    assert not show.placing()
    show.step(False)
    faded = show.out(None)
    assert faded is not None and 0 < faded[0, 0, 3] < 200  # fading: a dimmer copy
    for _ in range(4):
        now[0] += 0.2
        show.step(False)
    assert show.hidden


def test_a_still_card_hands_over_nothing_new(monkeypatch):
    now = _clock(monkeypatch)
    show = showing.Showing()
    full = np.full((2, 2, 4), 255, np.uint8)
    for _ in range(4):
        now[0] += 0.1
        show.step(True)
    assert show.out(full) is full
    now[0] += 0.1
    show.step(True)
    assert show.out(None) is None


def test_stays():
    assert showing.stays({"on_screen": "stay"})
    assert not showing.stays({}) and not showing.stays({"on_screen": "hide"})
