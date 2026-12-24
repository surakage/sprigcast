"""Right-click > Preview: each overlay plugin's own set (core/moments.py), shown on the leaf itself."""

import sys

import numpy as np
import pytest

pytest.importorskip("PySide6")

from sprigcast.core import painted, showing
from sprigcast.core.source import create_source, source_class
from sprigcast.plugins import load_plugin_file

from pathlib import Path

STORE = Path(__file__).parents[1] / "src" / "sprigcast" / "store"
SETS = {"ad_break": 3, "break_guard": 4, "hydration": 1, "pinned": 2, "live_count": 2, "playing_now": 2, "cover_art": 2,
        "now_playing": 2, "countdown": 3, "stream_timer": 2, "socials": 1, "name_tag": 1, "video_requests": 2,
        "text_to_speech": 2, "ending_cards": 5, "live_captions": 2, "word_bloom": 1, "instant_replay": 1,
        "death_count": 2, "snap": 1, "clip_player": 2, "next_stream": 2, "word_count": 2, "wheel_puzzle": 2}


@pytest.fixture(scope="module", autouse=True)
def _put_away(tmp_path_factory):
    """The store plugins loaded here leave with the file: other tests expect none added."""
    had = {n for n in sys.modules if n.startswith("sprigcast_plugin_")}
    yield
    from sprigcast import plugin_store

    for name in [n for n in sys.modules if n.startswith("sprigcast_plugin_") and n not in had]:
        plugin_store.remove(tmp_path_factory.getbasetemp(), name.removeprefix("sprigcast_plugin_"))


@pytest.fixture
def clock(monkeypatch):
    """The time as the leaf sees it, moved by hand; cards painted at once."""
    import time

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    now = [time.monotonic() + 1000]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    monkeypatch.setattr(showing, "EDITING", False)
    return now


def _load(name):
    if f"sprigcast_plugin_{name}" not in sys.modules:
        assert load_plugin_file(STORE / f"{name}.py") is None


@pytest.mark.parametrize("name", sorted(SETS))
def test_each_plugin_has_its_own_set_and_a_picture_for_each(name, clock):
    _load(name)
    cls = source_class("snap" if name == "snap" else name)
    settings = {**cls.defaults, **({"show_card": True} if name == "text_to_speech" else {})}
    sims = cls.simulations(settings)
    assert len(sims) >= SETS[name]
    assert len({label for _i, label, _p in sims}) == len(sims)
    for sim, _label, _place in sims:
        assert cls.sample(settings, simulation=sim) is not None


CARDS = sorted(set(SETS) - {"death_count", "snap", "name_tag", "clip_player"})  # (those play their real animation)


@pytest.mark.parametrize("name", CARDS)
def test_a_preview_shows_on_the_leaf_then_the_leaf_goes_back(name, clock):
    _load(name)
    cls = source_class(name)
    settings = {**cls.defaults, **({"show_card": True} if name == "text_to_speech" else {})}
    for sim, label, _place in cls.simulations(settings):
        leaf = create_source(name, "leaf", dict(settings))
        before = leaf.size
        assert leaf.simulate(sim)
        frame = leaf.video_frame()
        assert frame is not None and np.asarray(frame)[..., 3].any(), label
        w, h = leaf.size
        assert abs((frame.shape[1] / frame.shape[0]) / (w / h) - 1) < 0.03, label  # never stretched to its box
        clock[0] += 60
        frame = leaf.video_frame()
        assert frame is not None  # its own picture, or a clear one: never left up
        assert leaf.size[1] == before[1]
        assert not leaf.simulate("moment:nothing-like-it")


def test_nothing_is_painted_while_no_preview_runs(clock, monkeypatch):
    _load("ad_break")
    leaf = create_source("ad_break", "leaf", {})
    leaf.video_frame()
    assert leaf.video_frame() is None


def test_a_vertical_replay_and_captions_keep_the_leafs_shape(clock):
    for name in ("instant_replay", "live_captions"):
        _load(name)
        leaf = create_source(name, "leaf", {**source_class(name).defaults, "follows": "other"})
        assert leaf.simulate(source_class(name).simulations({})[0][0])
        frame = leaf.video_frame()
        assert abs(frame.shape[1] / frame.shape[0] / (leaf.size[0] / leaf.size[1]) - 1) < 0.03, name
