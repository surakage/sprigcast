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


def test_build_keeps_hidden_cards_up_for_editing(monkeypatch):
    """User 2026-12-08: in Build (nothing going out) a Hide After card stays shown; on air it hides as set."""
    import numpy as np

    from sprigcast.core import showing

    monkeypatch.setattr(showing, "FADE_IN", 0)
    monkeypatch.setattr(showing, "FADE_OUT", 0)
    monkeypatch.setattr(showing, "EDITING", True)
    show = showing.Showing()
    show.step(False)
    assert not show.hidden
    card = np.full((4, 4, 4), 255, np.uint8)
    assert show.out(card) is card
    monkeypatch.setattr(showing, "EDITING", False)
    show.step(False)
    assert show.hidden


def test_a_hide_after_card_stays_hidden_on_live_when_placed_or_changed():
    """(user 2026-12-09) Roll Call showed on Live, then faded: placed or changed, it stays hidden until set off."""
    show = showing.Showing(placed_for=20)
    show.placed(20)
    assert not show.placing()
    show.step(show.placing())
    assert show.hidden


def test_a_card_up_only_for_editing_goes_at_once_when_build_closes(monkeypatch):
    """(Dew 2026-12-09) Build to Live: a card held up for editing faded on Live; it goes at once, and a real one fades."""
    now = _clock(monkeypatch)
    monkeypatch.setattr(showing, "PLACED", False)
    show = showing.Showing()
    monkeypatch.setattr(showing, "EDITING", True)
    for _ in range(4):
        now[0] += 0.1
        show.step(False)
    assert show.level == 1.0
    monkeypatch.setattr(showing, "EDITING", False)
    now[0] += 0.1
    show.step(False)
    assert show.hidden
    show.step(True)  # set off by a viewer on Live: fades in, and out again as usual
    now[0] += 0.3
    show.step(True)
    now[0] += 0.1
    show.step(False)
    assert 0 < show.level < 1
