"""Writes native/core/src/shader_gl.h: the Python engine's GLSL (render/compositor.py), word for word, for the
engine's OpenGL side on macOS and Linux (gl_compositor.cpp). One copy of each shader, so both draw a bloom alike.
tests/test_native_gl.py fails while the header is out of date: run `python native/core/tools/make_gl_shaders.py`.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HEADER = ROOT / "native" / "core" / "src" / "shader_gl.h"
SHADERS = ("VERTEX_SHADER", "FRAGMENT_SHADER", "NV12_VERTEX", "NV12_FRAGMENT", "SCALE_FRAGMENT",
           "TRANSITION_FRAGMENT")


def text() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from sprigcast.render import compositor

    out = ["// Made by native/core/tools/make_gl_shaders.py from render/compositor.py. Don't edit: change the Python",
           "// engine's shader and run the tool again (tests/test_native_gl.py checks this is up to date).",
           "#pragma once", ""]
    for name in SHADERS:
        glsl = getattr(compositor, name)
        if ")GLSL\"" in glsl:
            raise ValueError(f"{name} holds the raw string's end")
        out.append(f'static const char GLSL_{name}[] = R"GLSL({glsl})GLSL";')
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    HEADER.write_text(text(), encoding="utf-8", newline="\n")
    print(f"wrote {HEADER}")
