"""A camera read through FFmpeg's input: pictures that waited in the device's buffer while SprigCast was busy are
skipped to the newest, so the picture stays with its sound (native/core/src/camera_backlog.h; Mikedog151's VOD,
build 19: "sometimes the sound is ahead of the video"). Built alone with g++."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from test_turn_hold import CORE

DRIVER = r"""
#include "camera_backlog.h"
#include <cstdio>
int main() {
    const double f = 1.0 / 30.0;
    {   // steady, with a little jitter: nothing skipped
        sc::CameraBacklog b(f);
        int skipped = 0;
        for (int i = 0; i < 900; ++i) skipped += b.stale(10.0 + i * f + (i % 3) * 0.004, i * f);
        uint64_t n = 0; double w = 0;
        std::printf("steady %d %d\n", skipped, b.take_run(n, w));
    }
    {   // busy for 300 ms: 8 pictures waited in the buffer, then all came at once
        sc::CameraBacklog b(f);
        int i = 0;
        for (; i < 60; ++i) b.stale(i * f, i * f);
        const double busy_until = i * f + 0.3;
        int skipped = 0, kept = 0;
        for (int k = 0; k < 9; ++k) (b.stale(busy_until + k * 0.001, (i + k) * f) ? skipped : kept)++;
        i += 9;
        const int after = b.stale(busy_until + 0.02, i * f);  // the next one comes on time
        uint64_t n = 0; double w = 0;
        const bool run = b.take_run(n, w);
        std::printf("busy %d %d %d %d %llu %d\n", skipped, kept, after, run, (unsigned long long)n, int(w * 1000));
    }
    {   // the clocks drift apart 1 ms a second for 10 minutes: never skipped
        sc::CameraBacklog b(f);
        int skipped = 0;
        for (int i = 0; i < 18000; ++i) skipped += b.stale(i * f * 1.001, i * f);
        std::printf("drift %d\n", skipped);
    }
    {   // every picture suddenly 400 ms later for good: skipped for 2 s at most, then that is the steady lateness
        sc::CameraBacklog b(f);
        int skipped = 0;
        for (int i = 0; i < 30; ++i) b.stale(i * f, i * f);
        for (int i = 30; i < 300; ++i) skipped += b.stale(i * f + 0.4, i * f);
        std::printf("shifted %d\n", skipped <= 61 && skipped > 0);
    }
    {   // the camera's clock jumped: starts over, nothing skipped
        sc::CameraBacklog b(f);
        int skipped = 0;
        for (int i = 0; i < 30; ++i) b.stale(i * f, i * f);
        for (int i = 30; i < 90; ++i) skipped += b.stale(i * f, 1000.0 + i * f);
        std::printf("jump %d\n", skipped);
    }
    return 0;
}
"""


def _run(tmp_path) -> dict[str, list[str]]:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    exe = tmp_path / "driver"
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(CORE),
                    str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.splitlines()
    return {line.split()[0]: line.split()[1:] for line in out}


def test_pictures_that_waited_in_the_buffer_are_skipped_to_the_newest(tmp_path):
    got = _run(tmp_path)
    assert got["steady"] == ["0", "0"]
    skipped, kept, after, run, count, worst_ms = map(int, got["busy"])
    assert skipped >= 4 and kept >= 1 and skipped + kept == 9  # the oldest ones go, the newest stay
    assert after == 0 and run == 1 and count == skipped and worst_ms >= 200
    assert got["drift"] == ["0"]
    assert got["shifted"] == ["1"]
    assert got["jump"] == ["0"]
