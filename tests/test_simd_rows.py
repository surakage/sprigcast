"""Next-level engine item 6: the CPU's row work for every NV12 picture and every mirrored camera
(native/core/src/simd_rows.h) gives exactly what the plain loop gives, at every length (the sixteen-at-a-time part
and what is left), and is faster. Built alone with g++."""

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
    for (int size : {1, 4}) {  // a mirrored camera's rows: planes, then pixels
        for (int count = 0; count < 100; ++count) {
            std::vector<uint8_t> from(size * count + 2);
            for (auto &b : from) b = next();
            auto to = from;  // (a byte before and after the row: never touched)
            if (size == 1) sc::flip_bytes(to.data() + 1, count); else sc::flip_pixels(to.data() + 1, count);
            bool same = to.front() == from.front() && to.back() == from.back();
            for (int x = 0; x < count * size; ++x)
                same = same && to[1 + x] == from[1 + (count - 1 - x / size) * size + x % size];
            if (!same) { std::printf("flipped wrong: %d of size %d\n", count, size); return 1; }
        }
    }
    std::vector<uint8_t> flipped(1920 * 4);
    double flip_ms[2] = {0, 0};
    for (int kind = 0; kind < 2; ++kind) {
        const auto from = std::chrono::steady_clock::now();
        for (int i = 0; i < 20000; ++i) {
            if (kind) sc::flip_pixels(flipped.data(), 1920); else sc::flip_bytes(flipped.data(), 1920);
            flipped[i % 1920] += 1;
        }
        flip_ms[kind] = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - from).count();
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
    std::printf("ok %.3f %.3f %.3f %u\n", ms, flip_ms[0], flip_ms[1], sum);
    return 0;
}
"""


def _run(tmp_path, off: bool) -> list[float]:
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
    return [float(ms) for ms in out[1:4]]  # NV12 split, a plane's rows flipped, pixels flipped


def test_nv12_split_and_mirrored_rows_are_exact_and_quicker_than_byte_by_byte(tmp_path):
    fast = [min(each) for each in zip(*(_run(tmp_path, off=False) for _ in range(3)), strict=True)]
    plain = [min(each) for each in zip(*(_run(tmp_path, off=True) for _ in range(3)), strict=True)]
    assert all(f < p for f, p in zip(fast, plain, strict=True)), (fast, plain)  # (exact: checked in the driver)
