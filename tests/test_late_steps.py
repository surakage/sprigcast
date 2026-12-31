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
    for (int i = 0; i < 3700; ++i) frame(4, 1, false);
    // Minute 6: two cameras' pictures uploaded each frame; the one with id 42 takes 9 of the 10 ms on late frames.
    for (int i = 0; i < 3700; ++i) {
        const bool late = i % 20 == 0;
        l.begin(t, 0.0);
        l.step("uploading a video's picture", t, 7);
        t += 1;
        l.step("uploading a video's picture", t, 42);
        t += late ? 9 : 1;
        l.step("drawing a canvas", t);
        t += 3;
        l.step("between frames", t);
        const double took = late ? 13 : 5;
        if (l.end(t, took, late, t / 1000.0)) std::printf("%s\n", l.line().c_str());
        t += 16.7 - took > 0 ? 16.7 - took : 0;
    }
    // Minutes 7 and 8: the same picture's 10 ms: 0.3 copying, 1.2 waiting for another thread, the rest the driver's.
    for (int i = 0; i < 7400; ++i) {
        const bool late = i % 20 == 0;
        l.begin(t, 0.0);
        l.step("uploading a video's picture", t, 42);
        if (late) sc::card_time().copy_ms += 0.3;
        if (late) sc::card_time().turn_ms += 1.2;
        t += late ? 10 : 1;
        l.step("drawing a canvas", t);
        t += 3;
        l.step("between frames", t);
        const double took = late ? 13 : 4;
        if (l.end(t, took, late, t / 1000.0)) std::printf("%s\n", l.line().c_str());
        t += 16.7 - took > 0 ? 16.7 - took : 0;
    }
    // Words that slide, with one late frame in every 1,000 (under four a minute) until told; then 31 minutes without.
    std::printf("words\n");
    l = sc::LateSteps();
    for (int words = 1; words >= 0; --words) {
        for (int i = 0; i < 31 * 3600; ++i) {
            const bool late = i % 1000 == 999;
            l.begin(t, 0.0);
            if (words) l.words_slide();
            l.step("drawing a canvas", t);
            const double took = late ? 20 : 4;
            t += took;
            l.step("between frames", t);
            const bool told = l.end(t, took, late, t / 1000.0);
            if (told) std::printf("%s\n", l.line().c_str());
            t += late ? 13.4 : 12.7;
            if (words && told) break;
        }
        std::printf("%s\n", words ? "no words" : "end");
    }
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
    said = [line for line in lines[:lines.index("words")] if "frames ran late" in line]
    assert said, lines
    last = said[1]
    assert "the frame thread woke 3.0 ms late for them on average" in last
    assert "most of it reading the canvases back for the previews 15.0 ms, drawing a canvas 3.0 ms" in last
    assert "18.0 ms each on average, longest 18.0 ms" in last


def test_a_quiet_minute_says_nothing_and_the_line_comes_once_a_minute(lines):
    said = [line for line in lines[:lines.index("words")] if "frames ran late" in line]
    # Minute 1: 36 late (SAY_FROM is 30), said. Minute 2: none late, nothing. Minute 3: 1 in 20, said. Minutes 6 to 8: said.
    assert len(said) == 5, said
    assert said[0].startswith("engine: 36 of ") and "in the last 60 s" in said[0]


def test_a_step_done_for_one_source_names_the_source_that_took_most_of_it(lines):
    """Dew, the owner's 0.7 build 2 stream: "uploading a video's picture 11.0 ms" with two cameras live, and no word on
    which one."""
    last = [line for line in lines[:lines.index("words")] if "frames ran late" in line][2]
    assert "[source 42]" in last, last
    assert "most of it uploading a video's picture 10.0 ms (90% of it [source 42]), drawing a canvas 3.0 ms" in last
    assert "[source 7]" not in last


def test_a_picture_for_the_card_says_what_was_copying_and_what_was_waiting(lines):
    """Dew, the owner's 0.7 build 2 stream: 10-12 ms a late frame in a step whose copy takes well under one."""
    last = [line for line in lines[:lines.index("words")] if "frames ran late" in line][-1]
    assert ("uploading a video's picture 10.0 ms (100% of it [source 42]) (0.3 ms copying, 1.2 ms waiting for the "
            "engine's other threads, the rest the graphics driver), drawing a canvas 3.0 ms") in last
    assert last.count("copying") == 1  # only the step that sent pictures


def test_a_few_late_frames_are_told_every_half_hour_while_words_slide(lines):
    """The 24/7 Mac's news ticker stuck at 63 late frames in half an hour (user, 2026-12-31): too few a minute for the
    line above, so the log named none of them."""
    said = lines[lines.index("words") + 1:lines.index("no words")]
    assert len(said) == 1 and "words that slide" in said[0], said
    assert "stood still for each late frame: 107 of " in said[0] and "in the last 1800 s" in said[0]
    assert "longest 20.0 ms" in said[0] and "most of it drawing a canvas 20.0 ms" in said[0]
    assert not lines[lines.index("no words") + 1:lines.index("end")]  # nothing slides: nothing said


def test_the_log_puts_the_sources_name_there(monkeypatch):
    from types import SimpleNamespace

    from sprigcast import sprigcore

    garden = SimpleNamespace(sources=[SimpleNamespace(id="cam-2", name="Facecam MK.2")])
    monkeypatch.setattr(sprigcore, "sources_named_by", garden)
    said = f"uploading a video's picture 10.0 ms (90% of it [source {sprigcore.key('cam-2')}])"
    assert sprigcore.named_sources(said) == "uploading a video's picture 10.0 ms (90% of it \"Facecam MK.2\")"
    assert sprigcore.named_sources("x (90% of it [source 12345])") == "x (90% of it a source)"
    assert sprigcore.named_sources("no source here") == "no source here"
