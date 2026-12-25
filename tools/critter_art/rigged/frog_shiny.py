"""shiny.py <frames dir> <out.png>: writes the frog family's Glimmer colour pairs (<critter>-glimmer.json, one scheme for
all three: violet skin, aqua lantern) and a plain / Glimmer check picture made with the app's own recolouring."""
import json, sys
import numpy as np
from PIL import Image
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3] / "src"))
from sprigcast import critter_models as CM
d, out = sys.argv[1], sys.argv[2]
SAME = [["#f2a0ae", "#f2a0ae"], ["#c08a2c", "#c08a2c"], ["#14100e", "#14100e"], ["#ef7f93", "#ef7f93"], ["#5b1f2b", "#5b1f2b"]]
PAIRS = {
    "glowpole": [["#6cc47a", "#9a8ae4"], ["#479f5c", "#7462c4"], ["#37864c", "#5a47a6"], ["#e8f2cc", "#f0e8fc"], ["#aee39a", "#cabcf4"], ["#a9e2b0", "#c9bcf5"], ["#fff2a0", "#b4f8ff"], ["#ffd23f", "#55e2f2"]],
    "lumipad": [["#5fb768", "#8a7ad8"], ["#3e9550", "#6a58b8"], ["#2f7d45", "#523f9a"], ["#e4efc4", "#efe6fb"], ["#a6dd8e", "#c4b6f2"], ["#ffe98a", "#a8f6ff"], ["#ffc93a", "#4fe0f0"]],
    "lanterntoad": [["#86a04e", "#8e6fc0"], ["#6a843c", "#70529f"], ["#55702f", "#583d84"], ["#e9dfb0", "#ece2f6"], ["#b5c97a", "#c7b2e8"], ["#ffd38a", "#a8f0ff"], ["#ffa23a", "#3fd0ee"],
                    ["#ffe27a", "#9ff4ff"], ["#e08a3a", "#3a9fc0"]],
}
rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
row = []
for name, pairs in PAIRS.items():
    pairs = pairs + SAME
    json.dump(pairs, open(f"{d}/{name}-glimmer.json", "w"))
    table = CM.recolouring([(rgb(a), rgb(b)) for a, b in pairs])
    for fr in ("idle-00", "cheer-04", "guard-03"):
        im = np.array(Image.open(f"{d}/{name}-{fr}.png").convert("RGBA"))
        g = im.copy()
        g[..., :3] = CM.recolour(im[..., 2::-1], table)[..., ::-1]
        both = np.concatenate([im, g], 0)[:, 120:570]
        bg = np.full(both.shape[:2] + (3,), (205, 217, 211), np.float32)
        a = both[..., 3:].astype(np.float32) / 255
        row.append((both[..., :3] * a + bg * (1 - a)).astype(np.uint8))
Image.fromarray(np.concatenate(row, 1)).resize((450 * 9 // 3, 1024 // 3)).save(out)
