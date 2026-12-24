"""Cut a painted fish out of its plain paper and pack it for Pond Cast.

    python cut_out.py <in dir> <out dir> [name ...]

Reads <name>.jpg, writes <name>.webp (400 px, clear background). The paper's colour is fitted smoothly from what lies
well outside the fish; whatever differs from it is the fish. Needs numpy, scipy and pillow (not part of SprigCast).
Where each picture comes from: SOURCES.md, beside this file."""
import glob
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as nd

SIZE = 400


def paper(im: np.ndarray, clear: np.ndarray) -> np.ndarray:
    h, w, _ = im.shape
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = x / w - 0.5, y / h - 0.5
    terms = np.stack([np.ones_like(x), x, y, x * y, x * x, y * y], -1)
    fit, *_ = np.linalg.lstsq(terms[clear][::7], im[clear][::7], rcond=None)
    return terms @ fit


# Bellies painted in nearly the paper's own colour: wider gaps in the outline are closed for these.
PALE_BELLY = {"bowfin": 12, "brown-bullhead": 9, "flathead-catfish": 9}


def cut(path: str) -> Image.Image:
    scan = Image.open(path).convert("RGB")
    scan.thumbnail((1200, 1200), Image.LANCZOS)
    im = np.asarray(scan).astype(np.float32)
    edge = max(12, im.shape[1] // 50)
    im = im[edge:-edge, edge:-edge]  # the scan's worn edges
    h, w, _ = im.shape
    clear = np.zeros((h, w), bool)
    clear[:h // 8] = clear[-h // 8:] = True
    for _ in range(3):  # paper, then fish, then paper again from all that isn't fish
        far = np.sqrt(((im - paper(im, clear)) ** 2).sum(-1))
        clear = ~nd.binary_dilation(far > 26, iterations=6)
    fish = nd.binary_closing(far > 17, iterations=2)
    name = os.path.basename(path)[:-4]
    if name in PALE_BELLY:
        gaps = nd.binary_closing(fish, iterations=PALE_BELLY[name])
        body = nd.binary_dilation(nd.binary_opening(gaps, iterations=30), iterations=22)
        fish |= gaps & body
    parts, count = nd.label(nd.binary_opening(fish))
    if count:  # the fish alone, without specks on the paper
        areas = nd.sum(fish, parts, range(1, count + 1))
        fish = nd.binary_propagation(parts == 1 + int(np.argmax(areas)), mask=fish)
    holes = nd.binary_fill_holes(nd.binary_closing(fish, iterations=5)) & ~fish  # pale scales are fish; paper between fins isn't
    spots, count = nd.label(holes)
    core = nd.binary_erosion(nd.binary_closing(fish, iterations=14), iterations=22)
    if count:
        inside = nd.mean(core, spots, range(1, count + 1))
        areas = nd.sum(holes, spots, range(1, count + 1))
        for i, (deep, area) in enumerate(zip(inside, areas), 1):
            if deep > 0 or area < 60:
                fish |= spots == i
    solid = nd.binary_erosion(fish, iterations=2)
    alpha = np.where(solid, 1.0, np.clip((far - 9) / 26, 0, 1) * nd.binary_dilation(fish, iterations=1))
    back = paper(im, clear)
    thin = np.clip(alpha, 0.25, 1)[..., None]
    color = np.where(solid[..., None], im, np.clip((im - back * (1 - thin)) / thin, 0, 255))  # no paper in the edge
    out = np.dstack([color, alpha * 255]).round().clip(0, 255).astype(np.uint8)
    ys, xs = np.where(alpha > 0.2)
    pad = 6
    out = out[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    picture = Image.fromarray(out, "RGBA")
    picture.thumbnail((SIZE, SIZE), Image.LANCZOS)
    return picture


if __name__ == "__main__":
    source, target, names = sys.argv[1], sys.argv[2], sys.argv[3:]
    os.makedirs(target, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(source, "*.jpg"))):
        name = os.path.basename(path)[:-4]
        if not names or name in names:
            cut(path).save(os.path.join(target, name + ".webp"), quality=90, method=6)
