"""Sponsors (store/sponsors.py): banners of any size in one box, a fade between them, resting between rounds."""

import sys
import time

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core.source import create_source

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def sp(tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "sponsors")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    yield sys.modules["sprigcast_plugin_sponsors"]
    plugin_store.remove(tmp_path / "plugins", "sponsors")


@pytest.fixture
def banners(tmp_path):
    from PIL import Image

    folder = tmp_path / "banners"
    folder.mkdir()
    for name, size, colour in (("a gfuel.png", (1200, 300), (40, 200, 40, 255)),
                               ("b regiment.png", (800, 260), (200, 30, 30, 255)),
                               ("c crowned.jpg", (600, 400), (200, 160, 40))):
        Image.new("RGBA" if len(colour) == 4 else "RGB", size, colour).save(folder / name)
    return folder


def frames(source, seconds: float, step: float = 0.02):
    out = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        frame = source.video_frame()
        if frame is not None:
            out.append(frame)
        time.sleep(step)
    return out


def test_every_banner_fills_the_same_box(sp, banners):
    source = create_source("sponsors", "s1", {"folder": str(banners), "seconds": 1.0, "transition": "cut",
                                              "width": 900, "height": 240})
    shown = frames(source, 3.6)
    assert shown and all(f.shape == (240, 900, 4) for f in shown)
    colours = {tuple(f[120, 450, :3]) for f in shown if f[120, 450, 3]}
    assert len(colours) >= 3  # went through all three
    tall = next(f for f in shown if f[120, 450, 0] > 150 and f[120, 450, 1] > 120)  # the 600x400 one
    assert tall[120, 10, 3] == 0  # narrower than the box: see-through at the sides, never stretched


def test_a_fade_blends_from_one_to_the_next(sp, banners):
    source = create_source("sponsors", "s1", {"folder": str(banners), "seconds": 1.0, "transition": "fade"})
    shown = frames(source, 1.8, step=0.01)
    middle = [f for f in shown if 60 < f[120, 450, 0] < 180 and 60 < f[120, 450, 1] < 180]
    assert middle, "a frame between green and red"


def test_it_rests_between_rounds(sp, banners):
    source = create_source("sponsors", "s1", {"folder": str(banners), "seconds": 1.0, "transition": "cut",
                                              "every_minutes": 5})
    frames(source, 3.8)
    assert source._resting
    assert source.video_frame() is None  # resting: nothing drawn, nothing uploaded


def test_no_folder_says_so(sp):
    source = create_source("sponsors", "s1", {})
    assert source.video_frame().shape == (240, 900, 4)
    assert "folder" in source.status


def test_blend_and_slide(sp):
    a = np.full((4, 8, 4), 0, np.uint8)
    b = np.full((4, 8, 4), 200, np.uint8)
    assert sp.blend(a, b, 0.5, "fade")[0, 0, 0] == 100
    slid = sp.blend(a, b, 0.5, "slide")
    assert slid[0, 0, 0] == 0 and slid[0, 7, 0] == 200
