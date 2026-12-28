"""The engine's face finder (native/core/src/face_finder.cpp) and its hand-off (render/native_faces.py).

Runs against sprigcore.dll on Windows (SPRIGCAST_CORE_DLL in CI); elsewhere against the finder built alone with
g++ (its two models made into a header the way CMakeLists.txt does, then a few seconds of compiling, once a run).
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from sprigcast.render import native_faces

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "native" / "core"
PICTURE = Path(__file__).resolve().parent / "faces" / "astronaut-320.jpg"


def _header(out: Path) -> None:
    """face_models.h as CMakeLists.txt makes it."""
    text = ["#pragma once\n"]
    for part in ("detect", "mesh"):
        data = (CORE / "models" / f"face-{part}.scface").read_bytes()
        text.append(f"static const unsigned char FACE_{part.upper()}_MODEL[] = {{\n")
        text.append(",".join(str(b) for b in data))
        text.append("\n};\n")
    out.write_text("".join(text), encoding="ascii")


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    if sys.platform == "win32":
        path = os.environ.get("SPRIGCAST_CORE_DLL")
        if not path:
            pytest.skip("the engine isn't built here (SPRIGCAST_CORE_DLL)")
        loaded = native_faces.library(ctypes.CDLL(path))
        if loaded is None:
            pytest.fail("sprigcore.dll has no face finder")
        return loaded
    compiler = shutil.which("g++")
    if not compiler:
        pytest.skip("no g++ to build the face finder")
    work = tmp_path_factory.mktemp("faces")
    _header(work / "face_models.h")
    out = work / "libfaces.so"
    subprocess.run([compiler, "-std=c++20", "-O2", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
                    f"-I{CORE / 'include'}", f"-I{work}", "-o", str(out), str(CORE / "src" / "face_finder.cpp"),
                    str(CORE / "src" / "base.cpp"), "-pthread"], check=True)
    loaded = native_faces.library(ctypes.CDLL(str(out)))
    assert loaded is not None
    return loaded


def _rgba(picture) -> np.ndarray:
    rgb = np.asarray(picture.convert("RGB"), dtype=np.uint8)
    return np.ascontiguousarray(np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)]))


@pytest.fixture(scope="module")
def astronaut():
    from PIL import Image

    return _rgba(Image.open(PICTURE))


def _run(lib, rgba, looks=6, detail=False, source=1, start=0.0):
    faces = []
    for i in range(looks):
        faces = native_faces.look(rgba, detail=detail, source=source, at=start + i / 15, lib=lib)
    return faces


def test_the_models_match_their_maker():
    spec = importlib.util.spec_from_file_location("make_facefinder", CORE / "tools" / "make_facefinder.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    for part, size, outputs in (("detect", 128, [512 * 16, 384 * 16, 512, 384]), ("mesh", 192, [468 * 3, 1])):
        prog = tool.read(str(CORE / "models" / f"face-{part}.scface"))
        assert (prog["in_w"], prog["in_h"]) == (size, size)
        assert [n for _, n in prog["outputs"]] == outputs


def test_no_face_in_noise(lib):
    rng = np.random.default_rng(1)
    noise = rng.integers(0, 256, (240, 320, 4), dtype=np.uint8)
    assert _run(lib, noise, source=11) == []


def test_finds_the_face_and_its_parts(lib, astronaut):
    (face,) = _run(lib, astronaut, source=12)
    x, y, w, h = face["box"]
    assert face["score"] > 0.8
    # Eileen Collins's face sits in the upper middle of the picture, about a third of it wide.
    assert 0.3 < x + w / 2 < 0.6 and 0.15 < y + h / 2 < 0.45 and 0.15 < w < 0.4
    (lx, ly), (rx, ry) = face["eyes"]
    assert lx < rx and abs(ly - ry) < 0.05
    nose, mouth, top, chin = face["nose"], face["mouth"], face["top"], face["chin"]
    assert top[1] < min(ly, ry) < nose[1] < mouth[1] < chin[1]
    assert lx < nose[0] < rx
    assert abs(face["roll"]) < 15 and abs(face["yaw"]) < 30
    assert face["detail"] and face["ears_seen"]


def test_detail_gives_the_mesh_and_openness(lib, astronaut):
    lib.sc_faces_want(13, 1.0, 10, 1, 1)
    (face,) = _run(lib, astronaut, detail=True, source=13)
    mesh = (ctypes.c_float * (468 * 3))()
    assert lib.sc_faces_mesh(13, 0, 0, mesh, 468 * 3) == 468 * 3
    xs = np.array(mesh[0::3])
    assert (xs > face["box"][0] - 0.01).all() and (xs < face["box"][0] + face["box"][2] + 0.01).all()
    assert 0.0 <= face["mouth_open"] <= 1.0 and face["eye_open"][0] > 0.3  # her eyes are open
    assert 0.3 < face["skin"] < 0.9


def test_steady_on_a_still_face(lib, astronaut):
    rng = np.random.default_rng(2)
    eyes = []
    for i in range(20):
        noisy = astronaut.copy()
        noisy[..., :3] = np.clip(noisy[..., :3] + rng.normal(0, 4, noisy[..., :3].shape), 0, 255).astype(np.uint8)
        faces = native_faces.look(noisy, source=14, at=i / 15, lib=lib)
        if i == 0:  # a new face is shown from its second look on, once checked where its mesh is
            assert faces == []
            continue
        (face,) = faces
        if i >= 5:
            eyes.append([*face["eyes"][0], *face["eyes"][1]])
    e = np.array(eyes)
    span = np.hypot(e[:, 2] - e[:, 0], e[:, 3] - e[:, 1]).mean()
    assert np.sqrt(((e - e.mean(0)) ** 2).mean()) / span < 0.02  # under 2% of the eyes' distance


def test_found_in_a_dim_room(lib, astronaut):
    dim = astronaut.copy()
    dim[..., :3] = (dim[..., :3].astype(np.float32) * 0.15).astype(np.uint8)
    assert len(_run(lib, dim, source=15)) == 1


def test_follows_a_moving_face(lib, astronaut):
    ids = set()
    for i in range(8):
        moved = np.roll(astronaut, i * 4, axis=1)
        faces = native_faces.look(moved, source=16, at=i / 15, lib=lib)
        if i == 0:
            continue
        (face,) = faces
        ids.add(face["id"])
    assert len(ids) == 1, "the same face keeps its number"
    assert face["speed"][0] > 0, "moving right"


def test_on_canvas_places_through_the_corners():
    face = {"box": (0.25, 0.25, 0.5, 0.5), "eyes": ((0.4, 0.4), (0.6, 0.4)), "nose": (0.5, 0.5),
            "mouth": (0.5, 0.6), "ears": ((0.25, 0.5), (0.75, 0.5)), "top": (0.5, 0.2), "chin": (0.5, 0.75),
            "size": 0.5, "speed": (0.1, 0.0), "score": 0.9}
    # the leaf in the canvas's right half, flipped nothing: top left (0.5, 0), bottom right (1, 0.5)
    placed = native_faces.on_canvas(face, [(0.5, 0.0), (1.0, 0.0), (0.5, 0.5), (1.0, 0.5)])
    assert placed["box"] == pytest.approx((0.625, 0.125, 0.25, 0.25))
    assert placed["nose"] == pytest.approx((0.75, 0.25))
    assert placed["size"] == pytest.approx(0.25)
    assert placed["local"]["nose"] == (0.5, 0.5)
    assert placed["roll"] == pytest.approx(0.0)
    meshed = native_faces.on_canvas({**face, "eyes": face["eyes"], "mesh": [(0.5, 0.5, 0.1)]},
                                    [(0.5, 0.0), (1.0, 0.0), (0.5, 0.5), (1.0, 0.5)])
    assert meshed["mesh"][0] == pytest.approx((0.75, 0.25, 0.05))
    assert meshed["local"]["mesh"] == [(0.5, 0.5, 0.1)]


def test_off_switch(lib, astronaut):
    lib.sc_faces_want(17, 5.0, 10, 1, 0)
    assert lib.sc_faces_stop() == 0
    info = native_faces.status(lib)
    assert info is not None and not info["running"]


class _Lib:
    """The engine's face calls, faked: one camera shown on two canvases at two places (horizontal + vertical)."""

    def __init__(self, camera, places):
        self.camera = camera
        self.places = places  # scene key -> corners (8 floats)
        self.live = []
        self.calls = []

    def sc_faces_want(self, *a):
        self.calls.append(("want", a))
        return 0

    def sc_faces_live(self, scenes, count):
        self.live = [scenes[i] for i in range(count)]
        return 0

    def sc_faces_look(self, *a):
        return 0

    def sc_faces_get(self, source, scene, max_age, out, most, when):
        if scene not in self.places:
            return 0
        face = out[0]
        face.id, face.score = 1, 0.9
        for i, v in enumerate((0.25, 0.25, 0.5, 0.5)):
            face.box[i] = v
        for i, v in enumerate((0.4, 0.4, 0.6, 0.4)):
            face.eyes[i] = v
        face.nose[:] = (0.5, 0.5)
        face.mouth[:] = (0.5, 0.6)
        face.ears[:] = (0.25, 0.5, 0.75, 0.5)
        face.top[:] = (0.5, 0.2)
        face.chin[:] = (0.5, 0.75)
        face.size = 0.5
        face.time = 10.0
        return 1

    def sc_faces_where(self, source, scene, parent, corners):
        for i, v in enumerate(self.places[scene]):
            corners[i] = v
        return 2

    def sc_faces_sources(self, max_age, out, scenes, most):
        for i, scene in enumerate(self.places):
            out[i], scenes[i] = self.camera, scene
        return len(self.places)

    def sc_faces_mesh(self, *a):
        return 0

    def sc_faces_info(self, out):
        return 0

    def sc_faces_clock(self):
        return 10.0

    def sc_faces_stop(self):
        return 0


class _Reader:
    def __init__(self, per_canvas):
        self.got = []
        self.tall = {}
        if per_canvas:
            self.publish = self._publish_canvas

    def wanted(self):
        return True

    def publish(self, faces, now=None):
        self.got.append((None, faces))

    def _publish_canvas(self, faces, now=None, canvas=None, tall=False, order=0):
        self.got.append((canvas, faces))
        self.tall[canvas] = tall


def _two_canvases(per_canvas):
    from types import SimpleNamespace

    from sprigcast import sprigcore
    from sprigcast.render.native_bridge import canvas_key

    collection = SimpleNamespace(
        canvases=[SimpleNamespace(id="horizontal", enabled=True, width=1920, height=1080),
                  SimpleNamespace(id="vertical", enabled=True, width=1080, height=1920)],
        sources=[SimpleNamespace(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam"})])
    wide, tall = (sprigcore.key(canvas_key(c)) for c in ("horizontal", "vertical"))
    lib = _Lib(sprigcore.key("cam"), {wide: (0.5, 0.0, 1.0, 0.0, 0.5, 0.5, 1.0, 0.5),
                                      tall: (0.0, 0.5, 1.0, 0.5, 0.0, 1.0, 1.0, 1.0)})
    native_faces._typed[id(lib)] = True  # plain Python calls: nothing to type
    feed = native_faces.FaceFeed(lib)
    reader = _Reader(per_canvas)
    feed._faces = reader
    feed.tick(collection)
    return lib, reader


def test_one_camera_on_two_canvases():
    lib, reader = _two_canvases(per_canvas=True)
    assert len(lib.live) == 2
    got = dict(reader.got)
    wide, tall = got["horizontal"][0], got["vertical"][0]
    assert wide["canvas"] == "horizontal" and tall["canvas"] == "vertical"
    assert wide["nose"] == pytest.approx((0.75, 0.25))  # the camera in the wide canvas's top right quarter
    assert tall["nose"] == pytest.approx((0.5, 0.75))   # and across the tall one's bottom half
    assert wide["source"] == tall["source"] == "cam"
    assert reader.tall == {"horizontal": False, "vertical": True}  # a plugin's vertical twin reads the tall one's


def test_one_canvas_reader_gets_the_main_canvas():
    _, reader = _two_canvases(per_canvas=False)
    ((canvas, faces),) = reader.got
    assert canvas is None and [f["canvas"] for f in faces] == ["horizontal"]


def test_the_off_switch_for_testers(monkeypatch, lib):
    monkeypatch.setenv("SPRIGCAST_NO_FACES", "1")
    assert native_faces.library(lib) is None
    monkeypatch.delenv("SPRIGCAST_NO_FACES")
    assert native_faces.library(lib) is lib


def test_scene_zero_is_the_newest_look(lib, astronaut):
    _run(lib, astronaut, source=18)
    out = (native_faces.Face * 2)()
    when = ctypes.c_double()
    assert lib.sc_faces_get(18, 0, 1e9, out, 2, ctypes.byref(when)) == 1
    assert lib.sc_faces_get(18, 12345, 1e9, out, 2, ctypes.byref(when)) == 0  # never looked at on that canvas


def test_no_face_hangs_where_one_left(lib, astronaut):
    """User, 0.7 test build 4: moving off camera left the filter floating where the face was (a "mirage")."""
    gone = astronaut.copy()
    gone[20:170, 100:230, :3] = gone[20:170, 100:230, :3].mean(axis=(0, 1)).astype(np.uint8)  # the head covered
    for i in range(10):
        assert len(native_faces.look(astronaut, detail=True, source=19, at=i / 15, lib=lib)) == (i > 0)
    assert native_faces.look(gone, detail=True, source=19, at=10 / 15, lib=lib) == []  # gone on the first look


def test_walks_out_of_the_picture(lib, astronaut):
    h, w = astronaut.shape[:2]
    seen = []
    for i in range(30):
        moved = np.zeros_like(astronaut)
        dx = i * w // 20
        moved[:, dx:] = astronaut[:, :w - dx] if dx < w else 0
        seen.append(len(native_faces.look(moved, detail=True, source=20, at=i / 15, lib=lib)))
    assert seen[:2] == [0, 1] and seen[-1] == 0 and seen[-12:] == [0] * 12


def test_a_far_face_stays_followed(lib, astronaut):
    """The once-a-second check looks where the mesh is, so a face too small for the whole picture's look stays."""
    from PIL import Image

    h, w = astronaut.shape[:2]
    pic = Image.fromarray(astronaut)
    found = []
    for i in range(40):
        z = max(0.45, 1 - i * 0.05)  # her face down to about a tenth of the picture wide
        small = pic.resize((int(w * z), int(h * z)))
        frame = Image.new("RGBA", (w, h), (90, 90, 90, 255))
        frame.paste(small, ((w - small.width) // 2, (h - small.height) // 2))
        found.append(len(native_faces.look(np.ascontiguousarray(np.asarray(frame)), detail=True, source=21,
                                           at=i / 15, lib=lib)))
    assert found == [0] + [1] * 39


def test_nothing_shown_until_checked(lib, astronaut):
    """User, 0.7 test build 4: a filter "attached to my body" walking past. A new face is shown only once the finder
    has also seen a face where its mesh is, so a passing body, shirt or chair is never shown even for a look."""
    rng = np.random.default_rng(5)
    for i in range(20):  # noise the finder may take for a face now and then
        noise = rng.integers(0, 256, astronaut.shape, dtype=np.uint8)
        noise[..., 3] = 255
        assert native_faces.look(noise, detail=True, source=22, at=i / 15, lib=lib) == []


def test_a_fast_head_keeps_its_face(lib, astronaut):
    """User, 0.7 test build 5: on fast moves the mask "jumps off my face". A head swaying a quarter of the picture
    each way in 0.6 s, looked at 30 times a second (painting), stays found under one id."""
    h, w = astronaut.shape[:2]
    still = astronaut[..., :3]
    ids, missed = set(), 0
    for i in range(12):
        native_faces.look(astronaut, detail=True, source=23, at=i / 30, lib=lib)
    for k in range(72):
        dx = int(round(0.25 * w * np.sin(2 * np.pi * k / 30 / 0.6)))
        moved = np.empty_like(astronaut)
        moved[..., 3] = 255
        if dx >= 0:
            moved[:, dx:, :3], moved[:, :dx, :3] = still[:, :w - dx], still[:, :1]
        else:
            moved[:, :w + dx, :3], moved[:, w + dx:, :3] = still[:, -dx:], still[:, -1:]
        faces = native_faces.look(moved, detail=True, source=23, at=(12 + k) / 30, lib=lib)
        missed += not faces
        ids.update(f["id"] for f in faces)
    assert missed == 0 and len(ids) == 1
