"""b_shiny.py <frames root> <out.png> <family>: writes the Glimmer colour pairs (<root>/<critter>/<critter>-glimmer.json,
one scheme per family) for Magnolia's families and a plain / Glimmer check picture made with the app's own recolouring.
Run with the app's Python from the repo. Families: sheep (rose sunset cloud, aqua lightning), tort (sky-blue skin,
warm sandstone, pink blossom moss), stone (amethyst with golden moss and rose runes), bubble (rose-pink fish with mint
fins), crab (blue crab; silver acorn, rose china, teal lighthouse)."""
import json, sys
import numpy as np
from PIL import Image
_p = __import__("pathlib").Path(__file__).resolve().parents
sys.path.insert(0, str(_p[3] / "src") if len(_p) > 3 else "src")
from sprigcast import critter_models as CM
root, out, fam = sys.argv[1], sys.argv[2], sys.argv[3]
SAME = [["#141018", "#141018"], ["#4a3a36", "#4a3a36"], ["#100d12", "#100d12"], ["#ffffff", "#ffffff"], ["#4a2430", "#4a2430"], ["#f08a96", "#f08a96"]]
PINKS = [["#f2a0ae", "#f2a0ae"]]
FAM = {
    "sheep": (["drizzlet", "stormpuff", "tempestram"], PINKS + [
        ["#f1f5ff", "#fff0ea"], ["#b4c2e2", "#f3b7b0"], ["#a9b0c4", "#f0a79c"], ["#6c7590", "#b5626a"], ["#8892b0", "#d9838a"], ["#525b78", "#8a4560"],
        ["#5d6b86", "#6b4a86"], ["#8492ad", "#9a7ab8"], ["#7a88a4", "#8a6aa8"], ["#525c78", "#5e3f78"], ["#7a86a2", "#8e6eac"], ["#646f8b", "#73538f"], ["#454c63", "#4c3266"], ["#6a7592", "#7d5d9c"], ["#555e78", "#63457e"],
        ["#ffd23f", "#5fe8f0"], ["#f6e7c4", "#fff6d8"], ["#d9b46a", "#e6c15a"], ["#2b3044", "#33254a"], ["#e9a9b8", "#e9a9b8"], ["#e58fa2", "#e58fa2"], ["#7b2f3c", "#7b2f3c"]]),
    "tort": (["cobbletort", "bridgetort", "castletort"], PINKS + [
        ["#8fc662", "#6fb6ea"], ["#6fc08e", "#7aa8ee"], ["#4a9c70", "#5484d6"], ["#dff2d0", "#e4ecfb"], ["#7d9a52", "#5f8fc4"], ["#5c7a3a", "#426ea6"], ["#e2e6b4", "#dfe8f4"], ["#6aa648", "#4a93d2"], ["#dcefb0", "#dff0fb"], ["#f3ecd2", "#f3ecd2"], ["#3f5a2a", "#27456e"],
        ["#b4b8b6", "#e0c49a"], ["#9da2a3", "#cfae82"], ["#c9cbc4", "#efd9b4"], ["#6e726f", "#8a6a48"], ["#7b7f7c", "#9a7a56"], ["#c4c7c2", "#ecd3a8"], ["#8f9596", "#c29c70"], ["#d6d4c8", "#f6e4c2"],
        ["#a3a9b0", "#d6b488"], ["#b8b09e", "#e6c08e"], ["#d6d3c4", "#f6e4c2"], ["#c2c6cc", "#ead2aa"], ["#8d93a1", "#b08a5e"], ["#d5d9e0", "#f4e2c0"], ["#3a4152", "#4a3626"],
        ["#6fb84e", "#f29ac0"], ["#e2504f", "#4fc7c0"], ["#6a4026", "#6a4026"], ["#6b5a48", "#6b5a48"], ["#7b2f3c", "#7b2f3c"]]),
    "stone": (["pebblit", "cairnling", "standstone"], PINKS + [
        ["#a9aeb8", "#b99ad6"], ["#858b97", "#9474b8"], ["#747a86", "#7c5ea2"], ["#d3d7de", "#e2cdf2"], ["#9ea3ad", "#ad8ecb"], ["#3a3d48", "#3d2c52"],
        ["#6fb84e", "#f0c84a"], ["#4f9a3a", "#d6a52e"], ["#4fe0c8", "#ff8fc0"], ["#2f8a7f", "#b04a80"]]),
    "bubble": (["bubblit", "bubblefin", "cloudbreach"], [
        ["#62b8ec", "#f58ab8"], ["#55ace6", "#ee7cae"], ["#4f9fdd", "#e56ea4"], ["#eef8ff", "#fff4f8"], ["#9fd0f4", "#ffc0da"], ["#bcd9ee", "#f6cfe0"], ["#2a4a6e", "#7a2a52"],
        ["#ff8f6b", "#6fe0c0"], ["#ffc2a3", "#c4f6e6"], ["#f79aa8", "#ffd27a"], ["#d9f1ff", "#d9f1ff"], ["#c9d8ec", "#f2d6e6"], ["#cceeff", "#cceeff"]]),
    "crab": (["dewclaw", "shellskip", "beaconclaw"], [
        ["#f58a5e", "#6aa6ee"], ["#e06e44", "#4f88d8"], ["#ffe6d2", "#e8f0ff"], ["#ffd9c4", "#d6e4ff"], ["#ee5a45", "#4f86e0"], ["#cf4232", "#3a68c4"], ["#ffe1cf", "#e4eeff"], ["#ffd0b8", "#cfe0ff"], ["#c23a3c", "#3558b8"], ["#9c2a30", "#263f94"], ["#f6e2c8", "#e2eafc"], ["#5e2030", "#1c2350"], ["#ffb3b0", "#ffb3b0"], ["#6e2418", "#1f2f6e"],
        ["#b5894a", "#c4ccd8"], ["#8a6232", "#8e98a8"], ["#e9cf9a", "#eef2f8"], ["#9fdcff", "#ffd0ea"], ["#e6f7ff", "#fff0f8"], ["#bfe8ff", "#ffd8ee"],
        ["#f7f8fc", "#f7f8fc"], ["#3a7fd0", "#e0609a"], ["#f6f3ee", "#f6f3ee"], ["#d9382f", "#2fa8a0"], ["#ffe27a", "#ffe27a"], ["#b39a5a", "#b39a5a"], ["#4a4f66", "#4a4f66"]]),
}
names, pairs = FAM[fam]
pairs = pairs + SAME
rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
table = CM.recolouring([(rgb(a), rgb(b)) for a, b in pairs])
row = []
for name in names:
    d = f"{root}/{name}"
    json.dump(pairs, open(f"{d}/{name}-glimmer.json", "w"))
    for fr in ("idle-00", "cheer-04", "guard-03"):
        im = np.array(Image.open(f"{d}/{name}-{fr}.png").convert("RGBA"))
        g = im.copy()
        g[..., :3] = CM.recolour(im[..., 2::-1], table)[..., ::-1]
        both = np.concatenate([im, g], 0)
        bg = np.full(both.shape[:2] + (3,), (205, 217, 211), np.float32)
        a = both[..., 3:].astype(np.float32) / 255
        row.append((both[..., :3] * a + bg * (1 - a)).astype(np.uint8)[:, both.shape[1] // 6: both.shape[1] * 5 // 6])
Image.fromarray(np.concatenate(row, 1)).save(out)
print(out)
