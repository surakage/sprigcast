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
    assert lib.sc_faces_mesh(13, 0, mesh, 468 * 3) == 468 * 3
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
        (face,) = native_faces.look(noisy, source=14, at=i / 15, lib=lib)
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
        (face,) = native_faces.look(moved, source=16, at=i / 15, lib=lib)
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


def test_off_switch(lib, astronaut):
    lib.sc_faces_want(17, 5.0, 10, 1, 0)
    assert lib.sc_faces_stop() == 0
    info = native_faces.status(lib)
    assert info is not None and not info["running"]
