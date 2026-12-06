"""The engine's OpenGL side (macOS and Linux) draws with the Python engine's own shaders, word for word."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_opengl_shaders_are_todays_python_shaders():
    spec = importlib.util.spec_from_file_location("make_gl_shaders", ROOT / "native/core/tools/make_gl_shaders.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    have = (ROOT / "native/core/src/shader_gl.h").read_text(encoding="utf-8")
    assert have == tool.text(), "shader_gl.h is out of date: run python native/core/tools/make_gl_shaders.py"
