"""Find each Village Critter's eyes and ground shadow in its art, once, for Critter Catch's Just the Critter look.

    python tools/critter_art/eyes.py

writes src/sprigcast/store/assets/critters/art.json: {art name: {"eyes": [[cx, cy, rx, ry, "#lid"], ...],
"shadow": [x0, y0, x1, y1], "top": y}}, all as shares of the picture (0..1). Eyes are kept only as a clear pair (two
round dark pupils with a white shine, side by side, inside the body): those critters blink; a nose, a crowd of faces
or closed eyes find none, and those only breathe. The shadow is the art's own soft dark ellipse at the bottom, so the
app can draw it on the ground and leave it there while the critter jumps.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

ASSETS = Path(__file__).resolve().parents[2] / "src" / "sprigcast" / "store" / "assets" / "critters"
SIZE = 128


def _components(mask: np.ndarray) -> list[np.ndarray]:
    h, w = mask.shape
    seen = np.zeros((h, w), bool)
    out = []
    for y, x in zip(*np.nonzero(mask)):
        if seen[y, x]:
            continue
        seen[y, x] = True
        stack, pts = [(y, x)], []
        while stack:
            cy, cx = stack.pop()
            pts.append((cy, cx))
            for yy, xx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    stack.append((yy, xx))
        out.append(np.array(pts))
    return out


def eyes(rgba: np.ndarray) -> list:
    size = rgba.shape[0]
    rgb, al = rgba[..., :3], rgba[..., 3]
    lum = rgb @ np.array([.299, .587, .114], np.float32)
    solid = al > 200
    dark, bright = solid & (lum < 70), solid & (lum > 205)
    found = []
    for pts in _components(dark):
        n = len(pts)
        if not size * size * 0.0012 <= n <= size * size * 0.02:
            continue
        y0, x0 = pts.min(0)
        y1, x1 = pts.max(0)
        bh, bw = y1 - y0 + 1, x1 - x0 + 1
        if not 0.55 <= bh / bw <= 1.8 or n / (bh * bw) < 0.5 or y0 > size * 0.8:
            continue
        if bright[max(0, y0 - 1):y1 + 2, max(0, x0 - 1):x1 + 2].sum() < 1:  # a shine: it's an eye, not a nose
            continue
        ring = np.zeros_like(solid)
        ring[max(0, y0 - 2):y1 + 3, max(0, x0 - 2):x1 + 3] = True
        ring[y0:y1 + 1, x0:x1 + 1] = False
        around = ring & solid
        if ring.sum() == 0 or around.sum() / ring.sum() < 0.9 or (around & dark).sum() / max(1, around.sum()) > 0.35:
            continue
        above = rgb[max(0, y0 - 3):y0, x0:x1 + 1].reshape(-1, 3)[al[max(0, y0 - 3):y0, x0:x1 + 1].reshape(-1) > 200]
        lid = np.median(above, 0) if len(above) else np.array((90, 60, 40))
        found.append([round((x0 + x1 + 1) / 2 / size, 4), round((y0 + y1 + 1) / 2 / size, 4),
                      round(bw / 2 / size, 4), round(bh / 2 / size, 4),
                      "#%02x%02x%02x" % tuple(int(v) for v in lid), n])
    pairs = [(a, b) for i, a in enumerate(found) for b in found[i + 1:]
             if abs(a[1] - b[1]) < 0.04 and 0.04 < abs(a[0] - b[0]) < 0.4 and 0.6 < a[5] / b[5] < 1.6]
    if len(pairs) != 1:
        return []
    return sorted((e[:5] for e in pairs[0]), key=lambda e: e[0])


def shadow(rgba: np.ndarray) -> list:
    size = rgba.shape[0]
    al = rgba[..., 3]
    lum = rgba[..., :3] @ np.array([.299, .587, .114], np.float32)
    soft = (al > 15) & (al < 170) & (lum < 60)
    soft[: int(size * 0.7)] = False
    rows = soft.sum(1)
    if rows.max() < 6:
        return []
    keep = rows >= rows.max() * 0.35  # the shadow's own rows (an outline's soft edge is only a few pixels a row)
    soft &= keep[:, None]
    ys, xs = np.nonzero(soft)
    if len(ys) < 10 or ys.min() < size * 0.82 or ys.max() + 1 - ys.min() > size * 0.09:
        return []  # not a clear flat shadow at the feet: the art keeps its own
    return [round(xs.min() / size, 4), round(ys.min() / size, 4), round((xs.max() + 1) / size, 4),
            round((ys.max() + 1) / size, 4)]


def main() -> None:
    out = {}
    for path in sorted(ASSETS.glob("*.webp")):
        if path.stem.endswith("-glimmer"):
            continue
        rgba = np.asarray(Image.open(path).convert("RGBA").resize((SIZE, SIZE), Image.LANCZOS)).astype(np.float32)
        body = np.nonzero(rgba[..., 3] > 200)[0]
        out[path.stem] = {"eyes": eyes(rgba), "shadow": shadow(rgba),
                          "top": round(body.min() / SIZE, 4) if len(body) else 0.0}
    (ASSETS / "art.json").write_text(json.dumps(out, separators=(",", ":"), sort_keys=True) + "\n")
    print(f"{len(out)} critters, {sum(1 for v in out.values() if v['eyes'])} blink")


if __name__ == "__main__":
    main()
