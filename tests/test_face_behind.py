"""A camera's pictures wait a moment for their faces (native/core/src/face_behind.h): one player shown twice, once
straight and once behind. Its video gets lighter with every picture, so a canvas says which picture each half shows."""

from __future__ import annotations

import ctypes
import logging
import shutil
import subprocess
import time
from pathlib import Path

import av
import numpy as np
import pytest

from sprigcast import sprigcore

CORE = Path(__file__).resolve().parent.parent / "native" / "core"

DRIVER = r"""
#include "face_behind.h"
#include <cstdio>
// A camera at `fps` on an engine at 60: every picture shown is at least `wait` old and is the one said a frame before.
static void run(double fps, double wait) {
    sc::face::Behind b;
    b.seconds = wait;
    double next_in = 0, least = 9, most = 0;
    int shown = 0, wrong = 0, full = 0;
    for (int f = 0; f < 600; ++f) {
        const double now = f / 60.0, said = b.next_came();
        if (b.take(now) >= 0) {
            ++shown;
            if (b.shown_came != said) ++wrong;
            if (f > 60) { least = std::min(least, now - b.shown_came); most = std::max(most, now - b.shown_came); }
        }
        if (now + 1e-9 >= next_in) {
            const int slot = b.room();
            if (slot < 0) ++full; else b.put(slot, now);
            next_in += 1 / fps;
        }
        b.plan(now + 1 / 60.0);
    }
    std::printf("%.0f %d %.0f %.0f %d %d\n", fps, shown, least * 1000, most * 1000, wrong, full);
}
int main() {
    run(60, 0.05); run(30, 0.05); run(60, 0.25);
    std::printf("ids %d\n", sc::face::behind_id(7, 0) != sc::face::behind_id(7, 3) && sc::face::behind_id(7, 0) != 7);
}
"""


def test_every_picture_waits_its_turn_and_is_said_a_frame_ahead(tmp_path):
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text("#include <algorithm>\n" + DRIVER)
    exe = tmp_path / "driver"
    subprocess.run([compiler, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-I", str(CORE / "src"),
                    "-I", str(CORE / "include"), str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    sixty, thirty, long, ids = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.splitlines()
    assert sixty.split() == ["60", "597", "50", "50", "0", "0"]  # every picture, 50 ms after it came
    fps, shown, least, most, wrong, full = map(int, thirty.split())
    assert shown >= 297 and 50 <= least <= most <= 67 and not wrong and not full
    # Four pictures don't span 250 ms at 60 a second: the oldest shows early, and none is lost or refused.
    assert int(long.split()[1]) >= 595 and long.split()[4:] == ["0", "0"]
    assert ids == "ids 1"


@pytest.fixture(scope="module")
def ramp(tmp_path_factory):
    path = tmp_path_factory.mktemp("behind") / "ramp.mp4"
    with av.open(str(path), "w") as c:
        v = c.add_stream("libx264", rate=30)
        v.width, v.height, v.pix_fmt = 64, 48, "yuv420p"
        v.options = {"bf": "0", "qp": "0"}
        for i in range(400):
            frame = av.VideoFrame.from_ndarray(np.full((48, 64, 3), 20 + i % 200, np.uint8), format="rgb24")
            frame.pts = i
            c.mux(v.encode(frame))
        c.mux(v.encode())
    return str(path)


@pytest.mark.skipif(not sprigcore.available(), reason="the engine isn't built here")
def test_one_half_waits_and_the_other_shows_pictures_as_they_come(ramp, caplog):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render import native_bridge

    lib = sprigcore._need()
    if not hasattr(lib, "sc_engine_source_behind"):
        pytest.skip("an engine from before this")
    lib.sc_faces_shown.restype, lib.sc_faces_shown.argtypes = ctypes.c_int, [ctypes.c_uint64,
                                                                            ctypes.POINTER(ctypes.c_double)]
    col = SceneCollection(
        canvases=[Canvas(id="h", width=128, height=48)],
        sources=[SourceConfig(id=i, kind="media", name=i, settings={"path": ramp}) for i in ("waits", "straight")],
        scenes=[Scene(id="a", name="A", canvas="h", items=[
            SceneItem(source="waits", x=0, y=0, align="top_left"),
            SceneItem(source="straight", x=64, y=0, align="top_left")])],
        active_scenes={"h": "a"},
    )
    player = sprigcore.MediaPlayer(playing=True)
    player.set_file(ramp, True, True)
    player.control(sprigcore.MEDIA_START)
    bridge = native_bridge.NativeCanvases(col, warp=True)
    when = ctypes.c_double()

    def gaps(seconds: float, ask: bool) -> list[int]:
        """How many pictures the left half is behind the right one, look after look."""
        got, end = [], time.monotonic() + seconds
        while time.monotonic() < end:
            if ask:
                bridge.behind("waits", 0.05)
            pic = bridge.take("h")
            if pic is not None:
                img = np.frombuffer(pic[0], np.uint8).reshape(48, 128, 4)
                if img[..., 3].min() == 255:
                    got.append((int(img[24, 96, 1]) - int(img[24, 32, 1])) % 200)
            time.sleep(0.004)
        assert not bridge.failed
        return got

    try:
        with caplog.at_level(logging.INFO):
            assert bridge.attach_media("waits", player) and bridge.attach_media("straight", player)
            bridge.sync(col, {}, lambda collection, layout: (layout, None), False)
            bridge.watch("h", (128, 48), 0)
            assert set(gaps(1.2, ask=False)[-10:]) <= {0, 1}
            waiting = gaps(1.5, ask=True)[-30:]
            # (30 a second, 50 to 67 ms: one or two pictures; a busy machine may hold the player itself up now and then)
            assert 1 <= np.median(waiting) <= 2 and sum(1 <= n <= 3 for n in waiting) >= 24, waiting
            assert lib.sc_faces_shown(sprigcore.key("waits"), ctypes.byref(when)) == 1
            assert 0.03 < lib_clock(lib) - when.value < 0.25
            # The finder looks at the newest picture: its looks are at times the left half shows later, exactly.
            lib.sc_faces_get.argtypes = [ctypes.c_uint64, ctypes.c_uint64, ctypes.c_double, ctypes.c_void_p,
                                         ctypes.c_int, ctypes.POINTER(ctypes.c_double)]
            scene = (ctypes.c_uint64 * 1)(sprigcore.key(native_bridge.canvas_key("h")))
            lib.sc_faces_live(scene, 1)
            looks, shown, late, look_at, end = set(), set(), [], ctypes.c_double(), time.monotonic() + 2
            while time.monotonic() < end:
                lib.sc_faces_want(ctypes.c_uint64(sprigcore.key("waits")), ctypes.c_double(1.0), 30, 1, 0)
                bridge.behind("waits", 0.05)
                bridge.take("h")
                lib.sc_faces_shown(sprigcore.key("waits"), ctypes.byref(when))
                shown.add(when.value)
                look_at.value = 0
                lib.sc_faces_get(sprigcore.key("waits"), 0, 1.0, None, 0, ctypes.byref(look_at))
                if look_at.value and look_at.value not in looks:
                    looks.add(look_at.value)
                    late.append(look_at.value > when.value)
                time.sleep(0.002)
            lib.sc_faces_stop()
            assert len(looks) > 5 and len(looks & shown) >= len(looks) * 0.7, (len(looks), len(looks & shown))
            print("looks known before their picture shows:", sum(late), "of", len(late))
            bridge.behind("waits", 0)
            after = gaps(0.8, ask=False)[-10:]
            assert set(after) <= {0, 1}, after
            bridge.behind("waits", 0.05)  # asked once and never again: over after a second and a half
            assert np.median(gaps(2.2, ask=False)[-10:]) == 0
            sprigcore.drain_log()
    finally:
        player.close()
        bridge.close()
    said = [r.getMessage() for r in caplog.records if "wait" in r.getMessage() and "faces" in r.getMessage()]
    assert any("50 ms for their faces" in line for line in said), said
    assert any("no longer wait" in line and "ms after they came, 50 wanted" in line for line in said), said


def lib_clock(lib) -> float:
    lib.sc_faces_clock.restype = ctypes.c_double
    return lib.sc_faces_clock()
