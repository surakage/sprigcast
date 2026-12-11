"""A phone turned while streaming to the engine: the old picture stays while its leaf's box is still the other way
round, and the new pictures show once the leaf has turned too, or after a second (native/core/src/turn_hold.h).
Built alone with g++."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parent.parent / "native" / "core" / "src"
INCLUDE = CORE.parent / "include"

DRIVER = r"""
#include "turn_hold.h"
#include <cstdio>
static sc_item boxed(uint64_t source, float w, float h, int bounds = 2) {
    sc_item it{};
    it.source = source; it.scale = 1; it.scale_y = 1; it.bounds = bounds; it.bounds_size[0] = w; it.bounds_size[1] = h;
    return it;
}
int main() {
    std::vector<sc_item> wide = {boxed(9, 1600, 900), boxed(7, 1080, 1920)};
    std::vector<sc_item> tall = {boxed(9, 900, 1600)};
    std::vector<sc_item> free_box = {sc_item{}};
    free_box[0].source = 9; free_box[0].scale = 1;
    std::printf("shapes %d %d %d %d\n", sc::turn_box_shape(wide, 9, {0, 0}), sc::turn_box_shape(tall, 9, {0, 0}),
                sc::turn_box_shape(free_box, 9, {0, 0}), sc::turn_box_shape(free_box, 9, {1920, 1080}));
    sc::TurnHold t;
    int wb = sc::turn_box_shape(wide, 9, {0, 0}), tb = sc::turn_box_shape(tall, 9, {0, 0});
    std::printf("first %d\n", t.feed(1920, 1080, wb, 0.0));          // the first picture: shown
    const int t1 = t.feed(1080, 1920, wb, 1.0), t2 = t.feed(1080, 1920, wb, 1.5);  // held (in this order)
    std::printf("turned %d %d\n", t1, t2);
    std::printf("refit %d\n", t.feed(1080, 1920, tb, 1.6));           // the leaf turned: shown
    const int b1 = t.feed(1920, 1080, tb, 2.0);
    const int b2 = t.feed(1920, 1080, tb, 3.1);  // held, then 1 s is up
    std::printf("back %d %d\n", b1, b2);
    std::printf("free %d\n", t.feed(1080, 1920, -2, 4.0));            // a box that follows the picture: never held
    std::printf("square %d\n", t.feed(1000, 1010, wb, 5.0));          // about square: never held
    std::vector<sc_item> fits = {boxed(9, 1920, 1080, 1), boxed(9, 1920, 1080, 4)};  // a phone's canvas-sized places
    std::printf("fits %d %d\n", sc::turn_box_shape(fits, 9, {0, 0}), sc::turn_box_shape(fits, 9, {590, 1280}));
    std::printf("on %d\n", sc::turn_hold_allowed());
    return 0;
}
"""


def _run(tmp_path, env=None) -> dict[str, str]:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    exe = tmp_path / "driver"
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(CORE), "-I", str(INCLUDE),
                    str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True,
                         env={**os.environ, **(env or {})}).stdout.splitlines()
    return {line.split(" ", 1)[0]: line.split(" ", 1)[1] for line in out}


def test_the_old_picture_stays_until_the_leaf_turns_too_or_a_second_is_up(tmp_path):
    got = _run(tmp_path)
    assert got["shapes"] == "1 -1 -2 1"  # wide box, tall box, follows the picture, laid out wide
    assert got["first"] == "0"
    assert got["turned"] == "1 1"
    assert got["refit"] == "0"
    assert got["back"] == "1 0"
    assert got["free"] == "0" and got["square"] == "0"
    assert got["on"] == "1"
    # fit / fill_same boxes fit a turned picture whole and never turn: nothing held (USB phone, build 8: a full
    # second each turn to portrait); the leaf's laid-out size still counts (a Wi-Fi phone's leaf refits)
    assert got["fits"] == "-2 -1"


def test_the_off_switch(tmp_path):
    assert _run(tmp_path, {"SPRIGCAST_NO_TURN_HOLD": "1"})["on"] == "0"
