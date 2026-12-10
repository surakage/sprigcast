"""Next-level engine item 6: the CPU's row work for every NV12 picture (native/core/src/simd_rows.h) gives exactly
what the plain loop gives, at every length (the sixteen-at-a-time part and what is left), and is faster. Built alone
with g++."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from test_frame_budget import CORE

DRIVER = r"""
#include "simd_rows.h"
#include <chrono>
#include <cstdio>
#include <vector>
int main() {
    unsigned seed = 7;
    auto next = [&seed] { seed = seed * 1103515245u + 12345u; return static_cast<uint8_t>(seed >> 16); };
    for (int count = 0; count < 100; ++count) {
        std::vector<uint8_t> from(2 * count + 1), u(count + 1, 0), v(count + 1, 0);
        for (auto &b : from) b = next();
        sc::split_uv(from.data(), u.data(), v.data(), count);
        for (int x = 0; x < count; ++x) {
            if (u[x] != from[2 * x] || v[x] != from[2 * x + 1]) { std::printf("wrong at %d of %d\n", x, count); return 1; }
        }
        if (u[count] != 0 || v[count] != 0) { std::printf("wrote past %d\n", count); return 1; }
    }
    std::vector<uint8_t> row(1920), u(960), v(960);
    for (auto &b : row) b = next();
    const auto start = std::chrono::steady_clock::now();
    unsigned sum = 0;
    for (int i = 0; i < 20000; ++i) {
        sc::split_uv(row.data(), u.data(), v.data(), 960);
        sum += u[i % 960] + v[(i * 7) % 960];
    }
    const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
    std::printf("ok %.3f %u\n", ms, sum);
    return 0;
}
"""


def _run(tmp_path, off: bool) -> float:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    exe = tmp_path / "driver"
    subprocess.run([compiler, "-std=c++17", "-O2", "-fno-tree-vectorize", "-Wall", "-Wextra", "-Werror", "-I",
                    str(CORE), str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    env = dict(os.environ, SPRIGCAST_NO_FAST_ROWS="1" if off else "0")
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.split()
    assert out[0] == "ok", out
    return float(out[1])


def test_nv12_chroma_split_is_exact_and_quicker_than_byte_by_byte(tmp_path):
    fast = min(_run(tmp_path, off=False) for _ in range(3))
    plain = min(_run(tmp_path, off=True) for _ in range(3))
    assert fast < plain, (fast, plain)  # (exact at every length: checked inside the driver, both ways)
