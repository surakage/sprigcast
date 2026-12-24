"""ko_dust.py <frames dir> <critter>: the knockout's ending. Frames 0-6 stay as rendered (the fall, then lying still);
frames 7-13 are made from frame 6: it crumbles to dust from the feet end towards the head and the dust blows away."""
import glob, sys
import numpy as np
from PIL import Image

folder, name = sys.argv[1], sys.argv[2]
src = sorted(glob.glob(f"{folder}/{name}-ko-*.png"))
START = 7
base = np.asarray(Image.open(src[START - 1]).convert("RGBA")).astype(np.float32) / 255
H, W = base.shape[:2]
rng = np.random.default_rng(7)


def smooth(a, k):
    im = Image.fromarray((a * 255).astype(np.uint8)).resize((W // k, H // k), Image.BILINEAR).resize((W, H), Image.BICUBIC)
    return np.asarray(im).astype(np.float32) / 255


noise = .6 * smooth(rng.random((H, W)).astype(np.float32), 24) + .4 * smooth(rng.random((H, W)).astype(np.float32), 6)
ys, xs = np.nonzero(base[..., 3] > .02)
sweep = ((xs.max() - xs) / max(1, xs.max() - xs.min())).astype(np.float32)
T = .62 * sweep + .38 * (noise[ys, xs] - noise[ys, xs].min()) / np.ptp(noise[ys, xs])
jit, ang = rng.random(len(xs)).astype(np.float32), rng.normal(0, .5, len(xs)).astype(np.float32)
col = base[ys, xs]
dust = np.array([.80, .76, .72], np.float32)
for f in range(START, len(src)):
    q = (f - START + 1) / (len(src) - START) * 1.25
    age = np.clip((q - T) / .45, 0, None)  # 0 = still whole; grows as that grain drifts
    whole = age <= 0
    img = np.zeros((H, W, 4), np.float32)
    img[ys[whole], xs[whole]] = col[whole]
    keep = ~whole & (jit < np.clip(1.0 - age * .75, 0, 1) ** 1.5 * .8)
    a = age[keep]
    px = xs[keep] + a * (95 + 60 * jit[keep]) * np.cos(.5 + ang[keep] * .4)
    py = ys[keep] - a * (70 + 50 * jit[keep]) * np.sin(.5 + ang[keep] * .4) - 12 * np.sin(a * 4 + jit[keep] * 6)
    c = col[keep].copy()
    m = np.clip(a * 1.4, 0, .75)[:, None]
    c[:, :3] = c[:, :3] * (1 - m) + dust * m
    c[:, 3] *= np.clip(1 - a * .85, 0, 1)
    xi, yi = np.clip(np.round(px).astype(int), 0, W - 1), np.clip(np.round(py).astype(int), 0, H - 1)
    acc, wt = np.zeros((H, W, 4), np.float32), np.zeros((H, W), np.float32)
    np.add.at(acc, (yi, xi), c * c[:, 3:4])
    np.add.at(wt, (yi, xi), c[:, 3])
    g = (wt > 0) & (img[..., 3] == 0)
    img[g, :3] = acc[g, :3] / wt[g, None]
    img[g, 3] = np.clip(wt[g], 0, 1)
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(src[f])
