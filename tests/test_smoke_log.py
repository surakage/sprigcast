"""packaging/smoke.py's reading of SprigCast's log: which graphics it drew with, on each system."""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("smoke", Path(__file__).resolve().parents[1] / "packaging" / "smoke.py")
smoke = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(smoke)

WINDOWS = "engine: device: NVIDIA GeForce RTX 3060, feature level 11.1\n"
LINUX = "engine: device: OpenGL 4.5 (Core Profile) Mesa 25.2.8 on llvmpipe (LLVM 20.1.2, 256 bits)\n"
STARTED = "INFO sprigcast.native: engine: engine: started (OpenGL)\n"
PYTHON = "INFO sprigcast.render.compositor: graphics: llvmpipe (LLVM 20.1.2, 256 bits), OpenGL 4.5 (Core Profile)\n"


@pytest.mark.parametrize("log", [WINDOWS + STARTED, LINUX + STARTED, PYTHON, LINUX + PYTHON])
def test_the_native_engine_or_pythons_drawing_counts(log):
    assert smoke.drew_with(log)


@pytest.mark.parametrize("log", ["", LINUX, STARTED, "engine: device: GPU priority High\n" + STARTED,
                                 "graphics: the card couldn't be opened early (no OpenGL 3.2 here)\n"])
def test_a_renderer_that_never_started_does_not(log):
    assert not smoke.drew_with(log)
