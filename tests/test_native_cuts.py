"""Draw only what moves (native/core/src/redraw.h): a canvas drawn again only where something on it changed must come
out exactly as one drawn whole, whatever changes, and it must really be cut when most of it stood still."""

from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys

import numpy as np
import pytest
from test_frame_budget import CORE

from sprigcast import sprigcore
from sprigcast.core.filters import Halo, VideoEffects
from sprigcast.core.scene import SceneItem, Transition
from sprigcast.render import native_snapshot
from tests import native_cases as nc
from tests.test_native_compositor import device, needs_drawing  # noqa: F401 (device: the fixture)

W, H = 480, 270


def _picture(rng: random.Random, w: int, h: int, alpha: bool = True) -> np.ndarray:
    return nc.picture(w, h, seed=rng.randrange(1 << 30), alpha=alpha)


class Bloom:
    """A bloom with one of everything that matters here, and what can happen to it from one frame to the next."""

    SIZES = {"back": (W, H), "camera": (120, 68), "badge": (40, 40), "turned": (60, 30), "inside": (50, 30),
             "laid": (70, 40), "scroll": (90, 20), "tilted": (44, 44), "art": (40, 40)}

    def __init__(self, device, seed: int):  # noqa: F811
        self.device, self.rng = device, random.Random(seed)
        self.changed: set[str] = set()
        self.x = 20
        self.scrolls = False
        for name in self.SIZES:
            self.new_picture(name)
        self.list_size, self.list_at = (100, 24), 0
        self.new_list()
        self.place()

    def new_picture(self, name: str, size: tuple[int, int] | None = None) -> None:
        self.device.upload(name, _picture(self.rng, *(size or self.SIZES[name]), alpha=name not in ("back", "camera")))
        self.changed.add(name)

    def new_list(self) -> None:
        self.list_at = (self.list_at + 7) % 60
        self.device.draws("list", *self.list_size, [("art", self.list_at, 2, 20, 20, 0.0, (0, 0, 0, 0), 1.0, 40, 40)])
        self.changed.add("list")

    def place(self) -> None:
        """A new snapshot: everything counts as changed."""
        def at(source, x, y, **more):
            return SceneItem(source=source, x=x, y=y, align="top_left", **more)

        sprig = native_snapshot.SceneDraw("sprig", nc.scene("sprig", [at("inside", 5, 4)]), (64, 40))
        over = native_snapshot.SceneDraw("over", nc.scene("over", [at("laid", 380, 20)]), (W, H))
        bloom = native_snapshot.SceneDraw("main", nc.scene("main", [
            at("back", 0, 0), at("camera", self.x, 180), at("p_over", 0, 0), at("badge", 200, 60),
            at("turned", 260, 150, rotation=31), at("p_sprig", 30, 20, scale=1.5), at("scroll", 150, 235),
            at("list", 330, 200), at("tilted", 400, 120)]), (W, H))
        effects = {"badge": VideoEffects(halos=(Halo(1, (0.0, 0.0, 0.0), 0.8, 90.0, (12.0, 9.0)),
                                               Halo(2, (1.0, 0.5, 0.0), 1.0, 5.0))),
                   "scroll": VideoEffects(scroll=(40.0 if self.scrolls else 0.0, 0.0)), "tilted": VideoEffects(tilt=(25.0, 10.0, 0.0, 50.0, 0.0)),
                   "camera": VideoEffects(roundness=0.3, opacity=0.9)}
        built = native_snapshot.build([sprig, over, bloom], effects, {("p_sprig", "main"): "sprig",
                                                                 ("p_over", "main"): "over"})
        native_snapshot.hand_over(self.device, built, native_snapshot.Resources())
        self.everything = True

    def frame(self) -> int:
        cut = self.device.frame(sorted(self.changed), self.everything)
        self.changed, self.everything = set(), False
        return cut


def _shown(canvas) -> np.ndarray:
    return np.frombuffer(canvas.read_bgra(), dtype=np.uint8).reshape(H, W, 4)


def _apart(got: np.ndarray, want: np.ndarray) -> str:
    """What sets two drawings apart, "" for nothing."""
    off = np.abs(got.astype(np.int16) - want.astype(np.int16)).max(axis=-1)
    if not off.any():
        return ""
    ys, xs = np.nonzero(off)
    return f"{len(ys)} pixels differ by up to {off.max()}, in x {xs.min()}-{xs.max()} y {ys.min()}-{ys.max()}"


def _always_whole(device) -> bool:  # noqa: F811
    """Apple's own renderers don't draw a cut picture right, so nothing is cut there (cuts_right_here)."""
    return device.info()["name"].startswith("Apple")


@pytest.fixture
def counted(device):  # noqa: F811
    yield device
    for name in (*Bloom.SIZES, "list"):
        device.forget(name)
    device.frame(everything=True)


@needs_drawing
@pytest.mark.parametrize("seed", range(6))
def test_a_canvas_drawn_only_where_it_changed_is_the_whole_picture(counted, seed):
    bloom = Bloom(counted, seed)
    rng, before = random.Random(seed + 100), counted.frame()
    spec = sprigcore.transition_spec(Transition(kind="fade"), None)
    with sprigcore.Canvas(counted, W, H) as kept:
        for n in range(90):
            for _ in range(rng.choice((0, 1, 1, 1, 2, 3))):
                what = rng.random()
                if what < 0.55:
                    bloom.new_picture(rng.choice(["camera", "badge", "turned", "inside", "laid", "scroll", "tilted"]))
                elif what < 0.75:
                    bloom.new_list()
                elif what < 0.82:  # the picture itself grows or shrinks, on its own
                    bloom.new_picture("turned", rng.choice([(60, 30), (90, 50), (20, 20)]))
                elif what < 0.88:
                    bloom.list_size = rng.choice([(100, 24), (60, 50)])
                    bloom.new_list()
                elif what < 0.92:
                    counted.forget("laid")
                    bloom.changed.add("laid")
                elif what < 0.96:
                    bloom.x, bloom.scrolls = rng.randrange(0, 200), rng.random() < 0.5
                    bloom.place()
                else:
                    kept.render_transition("over", "main", spec, 0.5, n / 60)
            bloom.frame()
            if rng.random() < 0.15:
                continue  # a frame nobody takes: what changed on it isn't lost
            kept.render("main", n / 60)
            with sprigcore.Canvas(counted, W, H) as fresh:
                fresh.render("main", n / 60)
                want = _shown(fresh)
            got = _shown(kept)
            apart = _apart(got, want)
            assert not apart, f"frame {n}: {apart}"
    cut = counted.frame() - before
    assert cut == 0 if _always_whole(counted) else cut > 20  # and it really was cut most of the time


@needs_drawing
def test_a_still_part_isnt_drawn_and_a_moving_one_is(counted):
    """Cut drawings happen for a small change, not for one over most of the canvas; once a second it is drawn whole."""
    if _always_whole(counted):
        pytest.skip("Apple's renderer: always drawn whole")
    bloom = Bloom(counted, 7)
    with sprigcore.Canvas(counted, W, H) as canvas:
        def drawn(t: float) -> int:
            before = bloom.frame()
            canvas.render("main", t)
            return counted.frame() - before

        assert drawn(0.0) == 0  # the first one
        bloom.new_picture("badge")
        assert drawn(0.1) == 1
        bloom.new_picture("back")
        assert drawn(0.2) == 0  # all of it changed
        bloom.new_picture("badge")
        assert drawn(0.3) == 1
        bloom.new_picture("badge")
        assert drawn(1.3) == 0  # a second since it was drawn whole
        bloom.new_picture("badge")
        bloom.place()
        assert drawn(1.4) == 0  # a new snapshot


@needs_drawing
def test_whole_redraws_can_be_asked_for(counted):
    code = ("import sys; sys.path.insert(0, 'tests')\n"
            "from sprigcast import sprigcore\n"
            "from tests.test_native_cuts import Bloom, W, H\n"
            "with sprigcore.Device(warp=sys.platform == 'win32') as d:\n"
            "    b = Bloom(d, 1)\n"
            "    c = sprigcore.Canvas(d, W, H)\n"
            "    for n in range(5):\n"
            "        b.new_picture('badge'); b.frame(); c.render('main', n / 60)\n"
            "    print('cut', d.frame())\n")
    for off, want in (("", "cut 0" if _always_whole(counted) else "cut 4"), ("0", "cut 4"), ("1", "cut 0")):
        env = {**os.environ, "SPRIGCAST_WHOLE_REDRAWS": off}
        ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)
        assert want in ran.stdout, ran.stdout + ran.stderr


DRIVER = r"""
#include "redraw.h"
#include <cstdio>
#include <cstdlib>
int main() {
    std::srand(4);
    for (int round = 0; round < 3000; ++round) {
        std::vector<float> boxes;
        const int count = std::rand() % 33;
        for (int i = 0; i < count; ++i) {
            const float x = (std::rand() % 1000) / 1000.0f, y = (std::rand() % 1000) / 1000.0f;
            boxes.insert(boxes.end(), {x, y, std::min(1.0f, x + (std::rand() % 90) / 1000.0f),
                                       std::min(1.0f, y + (std::rand() % 90) / 1000.0f)});
        }
        std::vector<sc::Cut> cuts;
        sc::cuts_from(boxes, 1920, 1080, cuts);
        if (cuts.size() > sc::CUTS_MAX) return 1;
        for (size_t i = 0; i < cuts.size(); ++i) {
            if (cuts[i].x0 < 0 || cuts[i].y0 < 0 || cuts[i].x1 > 1920 || cuts[i].y1 > 1080) return 2;
            for (size_t j = i + 1; j < cuts.size(); ++j) if (cuts[i].meets(cuts[j])) return 3;
        }
        for (size_t b = 0; b + 3 < boxes.size(); b += 4) {
            if (boxes[b + 2] <= boxes[b] || boxes[b + 3] <= boxes[b + 1]) continue;
            bool in = false;
            for (const sc::Cut &c : cuts)
                in = in || (c.x0 <= boxes[b] * 1920 && c.y0 <= boxes[b + 1] * 1080 && c.x1 >= boxes[b + 2] * 1920 &&
                            c.y1 >= boxes[b + 3] * 1080);
            if (!in) return 4;
        }
    }
    std::vector<sc::Cut> cuts;
    if (sc::cuts_from({0, 0, 0.9f, 0.9f}, 1920, 1080, cuts)) return 5;     // most of the canvas: drawn whole
    if (!sc::cuts_from({}, 1920, 1080, cuts) || !cuts.empty()) return 6;  // nothing changed: nothing drawn
    return 0;
}
"""


def test_the_boxes_never_overlap_and_cover_every_change(tmp_path):
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    subprocess.run([compiler, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(CORE),
                    str(tmp_path / "driver.cpp"), "-o", str(tmp_path / "driver")], check=True)
    assert subprocess.run([str(tmp_path / "driver")]).returncode == 0
