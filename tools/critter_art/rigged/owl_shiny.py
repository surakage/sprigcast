"""owl_shiny.py <frames root (a folder per owl)> <out.png>: writes the owl family's Glimmer colour pairs (<critter>-glimmer.json, one scheme
for all three: northern-lights teal feathers, a mint face and belly, rose-pink moon marks) and a plain / Glimmer check picture
made with the app's own recolouring."""
import json, sys
import numpy as np
from PIL import Image
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3] / "src"))
from sprigcast import critter_models as CM
d, out = sys.argv[1], sys.argv[2]
SAME = [["#ffc14d", "#ffc14d"], ["#e9a63a", "#e9a63a"], ["#3a2a3a", "#3a2a3a"], ["#14101e", "#14101e"], ["#07040c", "#07040c"], ["#ffffff", "#ffffff"], ["#2a2142", "#2a2142"]]
PAIRS = {
    "hootlet": [["#8f7cc9", "#52bdb2"], ["#5a4a94", "#2c858a"], ["#e3dbf8", "#def7ee"], ["#f1ecfd", "#effdf8"], ["#6c5aa8", "#38958f"], ["#3b2d86", "#1c6274"], ["#8f79e0", "#5ccfc8"],
                ["#1d173f", "#0e3340"], ["#f6f1ff", "#ffd9ee"], ["#f2a0ae", "#f2a0ae"]],
    "moonhoot": [["#8d7fd0", "#4cb4ac"], ["#54459a", "#267a82"], ["#efeafc", "#e4f8f0"], ["#fbf8ff", "#f4fffb"], ["#6a59b0", "#33908c"], ["#1c1440", "#0c3040"], ["#5a48a8", "#2c8c96"],
                 ["#1d173f", "#0e3340"], ["#fff3b8", "#ffc4e4"], ["#f2a0ae", "#f2a0ae"]],
    "eclipsowl": [["#6a5ab0", "#379a96"], ["#332b66", "#16545e"], ["#cfc4f2", "#c6ecdf"], ["#e6dff9", "#e0f8f0"], ["#4a3d8a", "#237672"], ["#2c2270", "#144e62"], ["#806ad6", "#4cc0bc"],
                  ["#1d173f", "#0e3340"], ["#fff3b0", "#ffb4dc"], ["#ffd966", "#ff9ccf"], ["#eda0b4", "#eda0b4"]],
}
rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
row = []
for name, pairs in PAIRS.items():
    pairs = pairs + SAME
    json.dump(pairs, open(f"{d}/{name}/{name}-glimmer.json", "w"))
    table = CM.recolouring([(rgb(a), rgb(b)) for a, b in pairs])
    for fr in ("idle-00", "cheer-04", "guard-03"):
        im = np.array(Image.open(f"{d}/{name}/{name}-{fr}.png").convert("RGBA"))
        g = im.copy()
        g[..., :3] = CM.recolour(im[..., 2::-1], table)[..., ::-1]
        both = np.concatenate([im, g], 0)
        bg = np.full(both.shape[:2] + (3,), (205, 217, 211), np.float32)
        a = both[..., 3:].astype(np.float32) / 255
        row.append((both[..., :3] * a + bg * (1 - a)).astype(np.uint8))
Image.fromarray(np.concatenate(row, 1)).save(out)
