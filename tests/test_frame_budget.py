"""The engine's frame budget keeper (native/core/src/frame_budget.h): previews are held back step by step while
frames come close to running late, and given back after a calm while that grows when a PC keeps bouncing. Built
alone with g++ (the header has no other parts)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parent.parent / "native" / "core" / "src"

DRIVER = r"""
#include "frame_budget.h"
#include <cstdio>
int main() {
    sc::FrameBudget b;
    double t = 0;
    auto run = [&](double ms, double seconds, unsigned late_every = 0) {
        for (int i = 0; t < seconds; ++i, t += 1.0 / 60) {
            if (b.feed(ms, 16.7, late_every && i % late_every == 0 ? 1 : 0, t))
                std::printf("%.2f step %d cap %d | %s\n", t, b.step(), b.cap_fps(), b.what().c_str());
        }
    };
    run(5, 5);           // quick: nothing changes
    run(15, 9);          // 90% of the frame: up, up, up (one a second), never past 3
    run(15, 12);
    run(5, 40);          // calm: down one step each 10 s
    run(15, 43);         // back up within a minute of stepping down: the calm while doubles
    run(5, 100);
    std::printf("cap %d %d %d\n", b.cap(60), b.cap(0), b.cap(5));
    return 0;
}
"""


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> list[str]:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    where = tmp_path_factory.mktemp("budget")
    (where / "driver.cpp").write_text(DRIVER)
    exe = where / "driver"
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(CORE), str(where / "driver.cpp"),
                    "-o", str(exe)], check=True)
    return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.splitlines()


def test_previews_are_held_back_a_step_a_second_while_frames_take_most_of_their_time(runs):
    ups = [line for line in runs if "previews now show at most" in line]
    assert [line.split(" | ")[0].split(" step ")[1] for line in ups[:3]] == ["1 cap 30", "2 cap 15", "3 cap 10"]
    assert "frames take 15.0 ms of their 16.7 ms" in ups[0]
    assert not any(line.startswith(("0.", "1.", "2.", "3.", "4.")) for line in runs)  # quick frames: nothing


def test_calm_gives_previews_back_and_a_bounce_makes_the_calm_longer(runs):
    downs = [line for line in runs if "previews up to" in line or "back to full speed" in line]
    times = [float(line.split()[0]) for line in downs]
    assert len(times) >= 3
    assert times[1] - times[0] == pytest.approx(10.5, abs=1.5)  # one step each 10 s of calm
    later = [t for t in times if t > 43]
    assert later and later[0] - 43 >= 19  # bounced back up within a minute: 20 s of calm now
    assert runs[-1].startswith("cap ")


def test_the_off_switch_keeps_previews_as_they_are(tmp_path):
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    subprocess.run([compiler, "-std=c++17", "-I", str(CORE), str(tmp_path / "driver.cpp"), "-o", str(tmp_path / "d")],
                   check=True)
    out = subprocess.run([str(tmp_path / "d")], check=True, capture_output=True, text=True,
                         env={"SPRIGCAST_NO_FRAME_BUDGET": "1"}).stdout.splitlines()
    assert out == ["cap 60 0 5"]
