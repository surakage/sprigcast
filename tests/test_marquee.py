"""The engine slides a marquee's words itself (native/core/src/marquee.h, sc_engine_source_marquee): Python sends
Ticker's list once, the frame thread works out where each picture is. The sliding math is built alone with g++;
the engine call is checked where the engine is built."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest

from sprigcast import sprigcore
from sprigcast.core.scene import Scene, SceneItem
from sprigcast.render import native_snapshot

CORE = Path(__file__).resolve().parent.parent / "native" / "core" / "src"
INCLUDE = CORE.parent / "include"

DRIVER = r"""
#include "marquee.h"
#include <cstdio>
static sc_item item(float x, float scale) {
    sc_item it{};
    it.x = x; it.y = 0; it.scale = scale; it.scale_y = scale; it.rotation = 7.0f; it.align = 4; it.effects = -1;
    return it;
}
static void show(const char *name, const std::vector<sc_item> &in, const sc::Marquee &m, double clock) {
    std::vector<sc_item> out;
    sc::marquee_items(in, m, sc::marquee_shift(m, clock), out);
    std::printf("%s %zu", name, out.size());
    for (const auto &it : out) std::printf(" [%.1f %d %d %.0f]", it.x, it.crop[0], it.crop[2], it.rotation);
    std::printf("\n");
}
int main() {
    // A bar (still) and two words 40 and 20 wide (scale 2: pictures 20 and 10 px), repeating every 100 px,
    // shown between x 10 and 110, sliding 50 px a second from t 1.
    std::vector<sc_item> in = {item(0, 1), item(10, 2), item(60, 2)};
    sc::Marquee m;
    m.moving_from = 1; m.px_per_s = 50; m.clip_x0 = 10; m.clip_x1 = 110; m.period = 100; m.t0 = 1.0;
    m.widths = {200, 40, 20};
    show("start", in, m, 1.0);     // as sent: the words where they are, nothing cut
    show("half", in, m, 1.1);      // 5 px on: the first word's left 5 px (2.5 picture px: 3) cut at the edge
    show("wrap", in, m, 3.0);      // 100 px on: one period, back where it started
    show("late", in, m, 2.8);      // 90 px on: the first word's next copy comes in on the right
    std::printf("shift %.1f %.1f\n", sc::marquee_shift(m, 3.2), sc::marquee_shift(m, 0.9));
    sc::Marquee once = m;
    once.period = 0;
    show("once", in, once, 4.0);   // no repeat: slid out of the clip, only the bar is left
    // 30 frames a second at 120 px/s: 4 px each. Frame 5 is missed, later the engine rests for 2 s.
    sc::SlideClock slide;
    double was = 0;
    std::printf("steps");
    for (int f : {30, 31, 32, 33, 34, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 105, 106}) {
        const double at = 120 * slide.step(f / 30.0, 1 / 30.0);
        if (was > 0) std::printf(" %.2f", at - was);
        was = at;
    }
    std::printf("\n");
    return 0;
}
"""


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict[str, str]:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    where = tmp_path_factory.mktemp("marquee")
    (where / "driver.cpp").write_text(DRIVER)
    exe = where / "driver"
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(CORE), "-I", str(INCLUDE),
                    str(where / "driver.cpp"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.splitlines()
    return {line.split(" ", 1)[0]: line.split(" ", 1)[1] for line in out}


def test_words_move_the_same_every_frame_and_make_up_a_missed_one_a_little_at_a_time(runs):
    """The 24/7 Mac's news stuck and jumped (user, 2026-12-31): a missed frame was one double step."""
    steps = [float(x) for x in runs["steps"].split()]
    assert steps[:4] == [4.0] * 4
    assert steps[4:12] == [4.5] * 8  # one frame's 4 px, made up over eight
    assert steps[12:14] == [4.0] * 2
    assert steps[14] == 240.0 and steps[15] == 4.0  # after a rest: where they belong, at once


def test_the_list_as_sent_is_drawn_as_it_is_with_moving_words_unturned(runs):
    assert runs["start"] == "3 [0.0 0 0 7] [10.0 0 0 0] [60.0 0 0 0]"  # the bar keeps its turn


def test_words_leaving_the_clip_are_cropped_and_moved_by_what_was_cut(runs):
    # 5 px slid: the first word starts at 5, 5 px (3 picture px at scale 2 = 6 px) cut, so it starts at 11; its
    # next copy (at 105) shows its first 5 px: 35 px (18 picture px) cut off its right
    assert runs["half"] == "4 [0.0 0 0 7] [11.0 3 0 0] [105.0 0 18 0] [55.0 0 0 0]"


def test_a_whole_period_on_is_where_it_started_and_the_next_copy_comes_in_on_the_right(runs):
    assert runs["wrap"] == runs["start"]
    # 90 px on: word 1 at -80 (gone), its next copy at 20; word 2 at -30 (gone), next copy at 70
    assert runs["late"] == "3 [0.0 0 0 7] [20.0 0 0 0] [70.0 0 0 0]"
    assert runs["shift"] == "10.0 95.0"  # wrapped into [0, period), before t0 too


def test_without_a_period_the_words_slide_out_once(runs):
    assert runs["once"] == "1 [0.0 0 0 7]"


# ---- the engine call -----------------------------------------------------------------------------------------------

needs_engine = pytest.mark.skipif(not sprigcore.available(), reason="the native engine isn't built here")


def _canvas(eng) -> np.ndarray:
    return np.frombuffer(eng.read_bgra(0), np.uint8).reshape(16, 64, 4)


@needs_engine
def test_the_engine_slides_the_words_itself_and_drops_a_bad_slide():
    word = np.zeros((8, 8, 4), np.uint8)
    word[...] = (255, 255, 255, 255)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="ticker", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (64, 16))], {})
    with sprigcore.Engine(warp=True, fps=(60, 1)) as eng:
        eng.upload("ticker/art/word", word, "RGBA", keep=True)
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 64, 16)
        eng.show(0, "b")
        items = [("ticker/art/word", 56, 0, 8, 8, 0, (0, 0, 0, 0), 1.0, 8, 8)]
        eng.source_marquee("ticker", 64, 16, items, 0, 20.0, 0, 64, 0, time.perf_counter())
        first = np.nonzero(_canvas(eng)[0, :, 3])[0]
        time.sleep(0.3)  # 6 px further on, at least
        second = np.nonzero(_canvas(eng)[0, :, 3])[0]
        assert first.size and second.size and second.max() <= first.max() - 5  # slid left on its own
        assert first.max() <= 63
        with pytest.raises(sprigcore.NativeError):
            eng.source_marquee("ticker", 64, 16, items, 2, 200.0, 0, 64, 64, 0.0)  # moving_from past the list
        with pytest.raises(sprigcore.NativeError):
            eng.source_marquee("ticker", 64, 16, items, 0, 200.0, 0, 64, -1, 0.0)  # a negative period
