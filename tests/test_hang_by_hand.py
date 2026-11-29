"""Hang switched on by hand in the Filters window flips back after its time (Dew's row 105)."""

from sprigcast.core import filters
from sprigcast.core.scene import Filter as SourceFilter


def test_a_hang_switched_on_by_hand_flips_back(monkeypatch):
    import sprigcast.store.hang  # noqa: F401  (registers the filter)

    now = [1000.0]
    monkeypatch.setattr(filters.time, "time", lambda: now[0])
    flt = SourceFilter(id="h1", kind="hang", name="Hang", settings={"how": "upside_down", "seconds": 30.0})
    assert filters.video_effects([flt]).tilt[0] == 180.0  # upside down
    now[0] += 31
    assert filters.video_effects([flt]).tilt[0] == 0.0  # flipped back by itself
    flt.enabled = False
    filters.video_effects([flt])
    flt.enabled = True  # switched on again: hangs again for its time
    assert filters.video_effects([flt]).tilt[0] == 180.0
    forever = SourceFilter(id="h2", kind="hang", name="Hang", settings={"how": "upside_down", "seconds": 0.0})
    now[0] += 10_000
    assert filters.video_effects([forever]).tilt[0] == 180.0  # 0 s: until switched off
