"""A phone that says which way it is turned (native/core/src/phone_turn.h): the note's bytes, pictures turned in
memory for Python's drawing, the item the engine draws a turned picture with, and the ease round after a turn.
Built alone with g++. The player and the engine with a real stream: tests/test_native_phone_stream.py."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from sprigcast.app import phone_server

CORE = Path(__file__).resolve().parent.parent / "native" / "core" / "src"
INCLUDE = CORE.parent / "include"

DRIVER = r"""
#include "phone_turn.h"
#include <cstdio>
#include <vector>
int main() {
    const uint8_t bytes[8] = {1, 3, 0, 0, 0, 0, 1, 2};
    sc::TurnNote n;
    const bool ok = sc::read_turn_note(bytes, 8, n);
    const uint8_t v2[8] = {2, 1, 0, 0, 0, 0, 0, 1};
    std::printf("note %d %d %d %u %d %d\n", ok, n.turns, n.mirrored, n.count, sc::read_turn_note(v2, 8, n),
                sc::read_turn_note(bytes, 7, n));
    // RGBA 3 x 2: cells numbered 0..5 in reading order (red channel)
    std::vector<uint8_t> rgba(3 * 2 * 4), out(rgba.size());
    for (int i = 0; i < 6; ++i) rgba[i * 4] = static_cast<uint8_t>(i);
    for (int t = 1; t <= 3; ++t) {
        int w, rows, stride;
        sc::turn_picture(rgba.data(), SC_FMT_RGBA, 3, 2, 12, t, out.data(), w, rows, stride);
        std::printf("rgba%d %d %d", t, w, rows);
        for (int i = 0; i < 6; ++i) std::printf(" %d", out[i * 4]);
        std::printf("\n");
    }
    // I420 4 x 2: Y 0..7, one row of U (2) | V (2)
    std::vector<uint8_t> yuv = {0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 20, 21}, turned(yuv.size());
    int w, rows, stride;
    const bool did = sc::turn_picture(yuv.data(), SC_FMT_I420, 4, 3, 4, 1, turned.data(), w, rows, stride);
    std::printf("i420 %d %d %d %d", did, w, rows, stride);
    for (uint8_t b : turned) std::printf(" %d", b);
    std::printf("\n");
    std::printf("odd %d\n", sc::turn_picture(yuv.data(), SC_FMT_I420, 3, 3, 3, 1, turned.data(), w, rows, stride));
    // a tall 100 x 200 picture a quarter turn into a 200 x 100 box: fills it, turned about its middle
    const sc_item it = sc::turn_item(42, 100, 200, 200, 100, 90.0);
    std::printf("item %g %g %g %g %g\n", it.bounds_size[0], it.bounds_size[1], it.x, it.y, it.rotation);
    const sc_item half = sc::turn_item(42, 100, 200, 200, 100, 45.0);  // halfway round: smaller, still inside
    std::printf("half %.1f %.1f\n", half.bounds_size[0], half.bounds_size[1]);
    sc::TurnDraw d;
    d.take(0, 0.0, true);
    std::printf("first %g %d\n", d.angle(0.0), d.spinning(0.0));
    d.take(1, 1.0, true);
    std::printf("turn %g %.1f %g %d\n", d.angle(1.0), d.angle(1.0 + sc::TURN_SPIN_S / 2), d.angle(2.0), d.spinning(2.0));
    d.take(0, 3.0, true);  // back: the short way (90 -> 0), not round through 270
    std::printf("back %g %.1f %g\n", d.angle(3.0), d.angle(3.0 + sc::TURN_SPIN_S / 2), d.angle(4.0));
    d.take(3, 5.0, true);  // 0 -> 270 is a quarter turn the other way
    std::printf("left %.1f\n", d.angle(5.0 + sc::TURN_SPIN_S / 2));
    std::printf("raw %d\n", sc::turn_raw_id(sc::turn_raw_id(77)) == 77 && sc::turn_raw_id(77) != 77);
    return 0;
}
"""


def _run(tmp_path) -> dict[str, str]:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    exe = tmp_path / "driver"
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(CORE), "-I", str(INCLUDE),
                    str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.splitlines()
    return {line.split(" ", 1)[0]: line.split(" ", 1)[1] for line in out}


def test_notes_pictures_and_the_turned_item(tmp_path):
    got = _run(tmp_path)
    assert got["note"] == "1 3 0 258 0 0"  # version 1 only, 8 bytes at least
    # 0 1 2 / 3 4 5 a quarter turn clockwise: 3 0 / 4 1 / 5 2; half: 5 4 3 / 2 1 0; three quarters: 2 5 / 1 4 / 0 3
    assert got["rgba1"] == "2 3 3 0 4 1 5 2"
    assert got["rgba2"] == "3 2 5 4 3 2 1 0"
    assert got["rgba3"] == "2 3 2 5 1 4 0 3"
    # Y 0 1 2 3 / 4 5 6 7 turned: 4 0 / 5 1 / 6 2 / 7 3; U 10 11 -> 10 / 11 and V likewise, rows of U | V
    assert got["i420"] == "1 2 6 2 4 0 5 1 6 2 7 3 10 20 11 21"
    assert got["odd"] == "0"  # an odd size isn't turned (copied as it is)
    assert got["item"] == "100 200 50 -50 90"
    w, h = map(float, got["half"].split())
    assert w < 100 and abs(w * 2 - h) < 0.2  # its own shape, smaller so its corners stay in the box
    assert got["first"] == "0 0"  # the first picture: no easing round
    a0, mid, end, spinning = got["turn"].split()
    assert a0 == "0" and 0 < float(mid) < 90 and end == "90" and spinning == "0"
    b0, bmid, bend = got["back"].split()
    assert b0 == "90" and 0 < float(bmid) < 90 and bend == "0"
    assert -90 < float(got["left"]) < 0 or 270 < float(got["left"]) < 360
    assert got["raw"] == "1"


def test_the_phone_is_told_sprigcast_reads_turn_notes_unless_switched_off(monkeypatch):
    monkeypatch.delenv("SPRIGCAST_NO_PHONE_TURN_NOTES", raising=False)
    assert phone_server.stream_caps()["rotation"] == ["sprg1"]
    assert phone_server.stream_caps()["stream"] == phone_server.STREAM_CAPS["stream"]
    monkeypatch.setenv("SPRIGCAST_NO_PHONE_TURN_NOTES", "1")
    assert "rotation" not in phone_server.stream_caps()
