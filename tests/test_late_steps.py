"""Where the Windows engine's late frames spent their time (native/core/src/late_steps.h), said once a minute: the
owner's build 20 stream had 2,432 frames run late and the log gave no cause (Dew, 2026-12-19). Built alone with g++
(the header has no other parts)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parent.parent / "native" / "core" / "src"

DRIVER = r"""
#include "late_steps.h"
#include <cstdio>
int main() {
    sc::LateSteps l;
    double t = 0;  // ms
    auto frame = [&](double draw, double read, bool late) {
        l.begin(t, late ? 3.0 : 0.0);
        l.step("drawing a canvas", t);
        t += draw;
        l.step("reading the canvases back for the previews", t);
        t += read;
        l.step("between frames", t);
        const bool said = l.end(t, draw + read, late, t / 1000.0);
        t += 16.7 - (draw + read) > 0 ? 16.7 - (draw + read) : 0;
        if (said) std::printf("%s\n", l.line().c_str());
    };
    for (int i = 0; i < 3700; ++i) frame(4, 1, i % 100 == 0);                // ~37 a minute, none late: quiet
    for (int i = 0; i < 3700; ++i) frame(4, 1, false);
    for (int i = 0; i < 3700; ++i) frame(i % 20 ? 4 : 3, i % 20 ? 1 : 15, i % 20 == 0);  // 1 in 20 late, read-back
    std::printf("end\n");
    return 0;
}
"""


@pytest.fixture(scope="module")
def lines(tmp_path_factory) -> list[str]:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    where = tmp_path_factory.mktemp("late")
    (where / "driver.cpp").write_text(DRIVER)
    exe = where / "driver"
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(CORE), str(where / "driver.cpp"),
                    "-o", str(exe)], check=True)
    return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.splitlines()


def test_a_minute_with_many_late_frames_names_the_steps_that_took_their_time(lines):
    said = [line for line in lines if "frames ran late" in line]
    assert said, lines
    last = said[-1]
    assert "the frame thread woke 3.0 ms late for them on average" in last
    assert "most of it reading the canvases back for the previews 15.0 ms, drawing a canvas 3.0 ms" in last
    assert "18.0 ms each on average, longest 18.0 ms" in last


def test_a_quiet_minute_says_nothing_and_the_line_comes_once_a_minute(lines):
    said = [line for line in lines if "frames ran late" in line]
    # Minute 1: 36 late (SAY_FROM is 30), said. Minute 2: none late, nothing. Minute 3: 1 in 20, said.
    assert len(said) == 2, said
    assert said[0].startswith("engine: 36 of ") and "in the last 60 s" in said[0]
