"""Writes native/core/src/face_map.h: where each of the 468 face mesh points sits on a flat face map, and the 898
triangles between them, for pictures stretched over a face (face_draw.h, the Critter Faces plugin).

    python native/core/tools/make_face_map.py canonical_face_model.obj

The file is MediaPipe's canonical face model (Apache 2.0, Google), from
github.com/google-ai-edge/mediapipe mediapipe/modules/face_geometry/data/canonical_face_model.obj.
"""

from __future__ import annotations

import sys
from pathlib import Path

HEADER = Path(__file__).resolve().parents[1] / "src" / "face_map.h"
POINTS = 468


def rows(values, a_row: int) -> str:
    return "\n".join("    " + " ".join(f"{v}," for v in values[i:i + a_row]) for i in range(0, len(values), a_row))


def text(obj: str) -> str:
    places, triangles, spot = [], [], {}
    for line in obj.splitlines():
        if line.startswith("vt "):
            u, v = map(float, line.split()[1:3])
            places.append((u, 1.0 - v))  # y down, as pictures are
        elif line.startswith("f "):
            corners = [tuple(int(n) - 1 for n in part.split("/")[:2]) for part in line.split()[1:4]]
            triangles += [point for point, _place in corners]
            spot.update(corners)
    if sorted(spot) != list(range(POINTS)):
        raise ValueError("not the canonical face model")
    flat = [f"{value:.6f}f" for point in range(POINTS) for value in places[spot[point]]]
    return "\n".join([
        "// Made by tools/make_face_map.py from MediaPipe's canonical face model (Apache 2.0, Google). Don't edit.",
        "// Where each face mesh point sits on the flat face map (x, y, 0 to 1, y down), and the triangles.",
        "#pragma once", "", "#include <cstdint>", "", "namespace sc::face {", "",
        f"constexpr int MAP_POINTS = {POINTS};", f"constexpr int MAP_TRIANGLES = {len(triangles) // 3};", "",
        "static const float MAP_PLACES[MAP_POINTS * 2] = {", rows(flat, 8), "};", "",
        "static const uint16_t MAP_CORNERS[MAP_TRIANGLES * 3] = {", rows(triangles, 24), "};", "",
        "}  // namespace sc::face", ""])


if __name__ == "__main__":
    HEADER.write_text(text(Path(sys.argv[1]).read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    print(f"wrote {HEADER}")
