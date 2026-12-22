"""Quick looks (quick_looks.py): Brightness, Shake, Blur and Color Tint on one leaf or sprig, off by themselves."""

import json
import time

import numpy as np
import pytest

from sprigcast import quick_looks
from sprigcast.control.native import ApiError, NativeApi
from sprigcast.core.filters import (
    LOOK_KINDS,
    VideoEffects,
    filter_kinds,
    flash_share,
    shaken,
    veil,
    video_effects,
    with_item,
)
from sprigcast.core.scene import Filter

pytest.importorskip("PySide6.QtWidgets")

from test_control_api import FakeHost, _collection  # noqa: E402


@pytest.fixture
def clock(monkeypatch):
    """Time that only moves when told to: later(seconds) runs what is due on the way."""
    class Clock:
        now = 1000.0
        due = []

        def later(self, seconds):
            end = self.now + seconds
            while self.due and min(self.due, key=lambda d: d[0])[0] <= end:
                job = min(self.due, key=lambda d: d[0])
                self.due.remove(job)
                self.now = max(self.now, job[0])
                job[1]()
            self.now = end

    c = Clock()
    c.due = []
    monkeypatch.setattr(quick_looks, "_clock", lambda: c.now)
    monkeypatch.setattr(quick_looks, "_later", lambda seconds, run: c.due.append((c.now + max(0.0, seconds), run)))
    monkeypatch.setattr(time, "time", lambda: 1_800_000_000 + c.now)
    quick_looks._flashes.clear()
    quick_looks._newest.clear()
    yield c
    quick_looks._flashes.clear()
    quick_looks._newest.clear()


@pytest.fixture
def api(clock):
    from sprigcast.control.native import unregister_actions

    quick_looks.register_actions()
    yield NativeApi(FakeHost(_collection()))
    unregister_actions("sprigcast.quick_looks")


def _item(api, scene, source):
    return next(i for s in api.col.scenes if s.id == scene for i in s.items if i.source == source)


def _fx(filters):
    return video_effects(filters)


def test_a_look_goes_on_one_leaf_in_one_bloom_and_comes_off(api, clock):
    out = api.run("look.shake", {"source": "Cam", "in": "Chatting", "seconds": 2, "strength": "strong"})
    assert out["seconds"] == 2 and out["startsIn"] == 0
    here = _item(api, "chat-h", "cam")
    assert _fx(here.effects).shake[:2] == (0.04, 2.0)
    assert not api.col.source("cam").filters and not _item(api, "p-frame", "cam").effects  # the same camera elsewhere
    clock.later(2.2)
    assert not here.effects


def test_without_in_it_goes_everywhere_the_source_or_sprig_shows(api, clock):
    api.run("look.blur", {"source": "Cam", "seconds": 5, "size": 20})
    assert _fx(api.col.source("cam").filters).blur == 20
    api.run("look.tint", {"sprig": "Frame", "seconds": 5, "color": "#ff0000", "strength": 50})
    for source in ("frame-h", "frame-v"):
        assert _fx(api.col.source(source).filters).tint == pytest.approx((1.0, 0.5, 0.5))
    assert api.run("look.stop", {"source": "Cam"}) == {"stopped": ["blur"]}
    assert not api.col.source("cam").filters and api.col.source("frame-h").filters


def test_started_again_it_runs_from_then(api, clock):
    cam = api.col.source("cam")
    api.run("look.blur", {"source": "Cam", "seconds": 5})
    clock.later(4)
    api.run("look.blur", {"source": "Cam", "seconds": 5})
    clock.later(4)
    assert len(cam.filters) == 1 and _fx(cam.filters).blur
    clock.later(1.2)
    assert not cam.filters


def test_one_flash_at_a_time_over_everything(api, clock):
    cam, alert = api.col.source("cam"), api.col.source("alert")
    assert api.run("look.flash", {"source": "Cam", "seconds": 3})["startsIn"] == 0
    assert api.run("look.flash", {"source": "Alert", "seconds": 0.5})["startsIn"] == 3
    assert api.run("look.flash", {"source": "Cam", "seconds": 0.5})["startsIn"] == 4  # a second after the one before
    assert cam.filters and not alert.filters
    clock.later(3.05)
    assert _fx(alert.filters).flash[:4] == (0.8, 0.3, 0.5, 1.0)
    clock.later(0.75)
    assert not cam.filters and not alert.filters
    clock.later(0.3)
    assert _fx(cam.filters).flash[2] == 0.5


def test_full_flashes_are_spaced_too_and_too_many_are_refused(api, clock):
    for n in range(1 + quick_looks.FLASHES_WAITING):
        got = api.run("look.flash", {"source": "Cam", "seconds": 0.5, "soft": False})
        assert got["startsIn"] == n
    with pytest.raises(ApiError) as said:
        api.run("look.flash", {"source": "Cam"})
    assert said.value.code == "busy"
    assert _fx(api.col.source("cam").filters).flash[0] == 1.0


def test_stop_drops_a_waiting_flash_and_the_next_still_keeps_its_distance(api, clock):
    api.run("look.flash", {"source": "Alert", "seconds": 0.5})
    api.run("look.flash", {"source": "Cam", "seconds": 0.5})
    assert api.run("look.stop", {"source": "Cam", "look": "flash"}) == {"stopped": ["flash"]}
    assert api.run("look.stop", {"source": "Alert"}) == {"stopped": ["flash"]}  # the one playing
    assert api.run("look.flash", {"source": "Cam", "seconds": 0.5})["startsIn"] == 1  # not at once
    clock.later(0.9)
    assert not api.col.source("cam").filters
    clock.later(0.2)
    assert api.col.source("cam").filters


def test_no_two_plays_share_a_number(api, clock):
    api.run("look.shake", {"source": "Cam", "in": "Chatting"})
    first = _item(api, "chat-h", "cam").effects[0].settings["run"]
    api.run("look.shake", {"source": "Cam", "in": "Frame"})
    assert _item(api, "p-frame", "cam").effects[0].settings["run"] != first


def test_a_leaf_taken_out_while_its_flash_waited_is_left_alone(api, clock):
    api.run("look.flash", {"source": "Alert", "seconds": 1})
    api.run("look.flash", {"source": "Cam", "in": "Chatting", "seconds": 1})
    for scene in api.col.scenes:
        scene.items = [i for i in scene.items if i.source != "cam"]
    clock.later(5)
    assert not api.col.source("cam").filters and not api.col.source("alert").filters


@pytest.mark.parametrize("name, data", [
    ("look.flash", {"source": "Cam", "seconds": 60}), ("look.flash", {"source": "Cam", "soft": "yes"}),
    ("look.shake", {"source": "Cam", "strength": "wild"}), ("look.shake", {"source": "Cam", "strength": [1]}),
    ("look.blur", {"source": "Cam", "size": 0}),
    ("look.tint", {"source": "Cam", "color": "red"}), ("look.tint", {"source": "Cam", "seconds": True}),
    ("look.stop", {"source": "Cam", "look": ["flash"]}), ("look.blur", {})])
def test_bad_values_are_refused(api, name, data):
    with pytest.raises(ApiError) as said:
        api.run(name, data)
    assert said.value.code == "bad_request" and not api.col.source("cam").filters


def test_the_streamers_own_filters_are_left_as_they_were(api, clock):
    cam = api.col.source("cam")
    cam.filters = [Filter(id="m", name="Mist", kind="blur", settings={"mode": "frosted", "size": 4.0}),
                   Filter(id="t", name="Tone", kind="color_correction", settings={"color": "#80ffff"})]
    before = json.dumps([f.model_dump() for f in cam.filters])
    api.run("look.blur", {"source": "Cam", "size": 30})
    api.run("look.tint", {"source": "Cam", "color": "#ff0000"})
    fx = _fx(cam.filters)
    assert fx.blur == 30 and fx.blur_kind == 0 and fx.tint == pytest.approx((128 / 255, 0, 0))
    clock.later(11)
    assert json.dumps([f.model_dump() for f in cam.filters]) == before


def test_one_saved_half_way_is_over(clock):
    past = {"seconds": 9.0, "until": time.time() - 1}
    old = [Filter(id="f", name="x", kind=kind, settings=past) for kind in LOOK_KINDS]
    assert not _fx(old).active


def test_they_are_not_offered_as_filters():
    assert not set(LOOK_KINDS) & {k.kind for k in filter_kinds()}


def test_an_items_own_blur_and_tint_are_drawn():
    """Only a whole source's were (Oak 2026-12-22)."""
    until = time.time() + 60
    own = _fx([Filter(id="b", name="x", kind="look_blur", settings={"size": 12, "until": until}),
               Filter(id="t", name="x", kind="look_tint", settings={"color": "#00ff00", "until": until})])
    base = VideoEffects(blur=30.0, blur_kind=2, blur_area=(1.0, 0.5, 0.5, 0.1, 0.1, 0.0), tint=(0.5, 0.5, 0.5))
    fx = with_item(base, own)
    assert fx.blur == 30 and fx.blur_kind == 0 and fx.blur_area[0] == 0 and fx.tint == (0.0, 0.5, 0.0)
    assert with_item(base, VideoEffects(pixelate=4.0)).blur_area == base.blur_area


def test_a_flash_fades_in_holds_fades_out_and_ends():
    flash = (0.8, 0.3, 3.0, 1.0, 1)
    shares = [flash_share(flash, t) for t in np.arange(0, 3.2, 1 / 60)]
    assert shares[0] == 0 and max(shares) == 1 and shares[-1] == 0
    top = shares.index(1.0)
    assert shares[:top] == sorted(shares[:top])
    down = shares[len(shares) - shares[::-1].index(1.0):]
    assert down == sorted(down, reverse=True)  # up once and down once: one flash, never a flicker
    assert veil(1.0, 0.8, 0.0) == (0.8, 1.0)
    assert veil(1.0, 1.0, 1.0) == (0.0, 1.0)  # Hide It's black stays black under a flash
    assert veil(0.0, 0.8, 0.0) == (0.0, 0.0)


def test_a_shake_never_shows_what_is_behind_and_ends_where_it_was():
    quad = [(100, 50, 0, 0), (740, 50, 1, 0), (100, 410, 0, 1), (740, 410, 1, 1)]
    shake = (0.04, 1.0, 1)
    moved = 0.0
    for t in np.arange(0, 1.0, 1 / 120):
        (x0, y0, *_), (x1, _y, *_), (_x, y2, *_), _ = shaken(quad, shake, float(t))
        assert x0 <= 100 + 1e-6 and y0 <= 50 + 1e-6 and x1 >= 740 - 1e-6 and y2 >= 410 - 1e-6
        moved = max(moved, abs((x0 + x1) / 2 - 420))
    assert moved > 5
    assert shaken(quad, shake, 0.0) == quad and shaken(quad, shake, 1.0) == quad
