"""When the Windows engine asks the graphics driver for its memory back (native/core/src/card_tidy.h): on the tester's
PC the driver kept about 185 MB after a plugin bloom (0.7 test build 5, 2026-12-27). Built alone with g++."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parent.parent / "native" / "core" / "src"

DRIVER = r"""
#include "card_tidy.h"
#include <cstdio>
int main() {
    const uint64_t MB = 1024 * 1024, drop = sc::card_tidy_drop(nullptr);
    sc::CardTidy t;
    auto look = [&](uint64_t mb, bool busy = false) { std::printf("%d", t.look(mb * MB, busy, drop) ? 1 : 0); };
    for (int mb : {10, 200, 200, 180, 10, 10, 10, 10}) look(mb);  // asked once, on the second low look
    std::printf(" ");
    for (int mb : {200, 10, 200, 10, 200}) look(mb);  // switching to and fro: never
    std::printf(" ");
    look(10, true); look(10, true); look(10, true); look(10); look(10); look(10);  // live: once it has ended
    std::printf(" ");
    look(200); t.forget(); look(10); look(10);  // a new device: nothing kept
    std::printf(" %d %d", sc::card_tidy_drop("2") == 2 * MB, sc::card_tidy_drop("") == 32 * MB);
    sc::CardTidy never;
    never.look(4000 * MB, false, sc::card_tidy_drop("999999"));
    std::printf(" %d%d\n", never.look(0, false, sc::card_tidy_drop("999999")), never.look(0, false, sc::card_tidy_drop("999999")));
}
"""


def test_asks_once_when_much_less_is_held_and_never_while_live(tmp_path):
    compiler = shutil.which("g++") or shutil.which("c++")
    if compiler is None:
        pytest.skip("no C++ compiler here")
    source, program = tmp_path / "tidy.cpp", tmp_path / "tidy"
    source.write_text(DRIVER)
    subprocess.run([compiler, "-std=c++20", f"-I{CORE}", str(source), "-o", str(program)], check=True, capture_output=True)
    said = subprocess.run([str(program)], check=True, capture_output=True, text=True).stdout
    assert said.split() == ["00000100", "00000", "000010", "000", "1", "1", "00"]
