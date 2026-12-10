"""Next-level engine item 13: a native thread whose work can wait (the engine's shaders made ahead) runs calm,
below the frame, sound and writer threads (native/core/src/thread_calm.h). Built alone with g++: on Linux the
calmed thread is nicer and no other thread is touched."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest
from test_frame_budget import CORE

DRIVER = r"""
#include "thread_calm.h"
#include <cstdio>
#include <thread>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
int nice_of_this_thread() { return getpriority(PRIO_PROCESS, static_cast<id_t>(syscall(SYS_gettid))); }
int main() {
    int calmed = -100, other = -100;
    bool took = false;
    std::thread([&] { took = sc::calm_this_thread(); calmed = nice_of_this_thread(); }).join();
    std::thread([&] { other = nice_of_this_thread(); }).join();
    std::printf("%d %d %d %d\n", took ? 1 : 0, calmed, other, nice_of_this_thread());
    return 0;
}
"""


def _run(tmp_path, off: bool) -> list[int]:
    compiler = shutil.which("g++")
    if compiler is None or not sys.platform.startswith("linux"):
        pytest.skip("g++ on Linux")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    exe = tmp_path / "driver"
    subprocess.run([compiler, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror", "-pthread", "-I", str(CORE),
                    str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    env = {k: v for k, v in os.environ.items() if k != "SPRIGCAST_NO_CALM_THREADS"}
    if off:
        env["SPRIGCAST_NO_CALM_THREADS"] = "1"
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.split()
    return [int(x) for x in out]


def test_a_calm_thread_is_nicer_and_nothing_else_is(tmp_path):
    took, calmed, other, main = _run(tmp_path, off=False)
    assert took == 1
    assert calmed == main + 10 or calmed == 19  # (19: the nicest there is)
    assert other == main  # a thread started after it isn't calmed too


def test_calm_threads_have_an_off_switch(tmp_path):
    took, calmed, _other, main = _run(tmp_path, off=True)
    assert took == 0 and calmed == main
