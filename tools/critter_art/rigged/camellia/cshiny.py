"""cshiny.py <frames root> <out.png> [critters]: Glimmer colour pairs for critters 100-113 (<root>/<critter>/<critter>-glimmer.json,
one scheme per family) and a plain / Glimmer check picture made with the app's own recolouring. Run with the app's Python."""
import json, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.environ.get("SRC", "/home/user/sprigcast/src"))
from sprigcast import critter_models as CM

SAME = ["#141018", "#ffffff", "#5b1f2b", "#f08a96"]
CAT = [("#f0a050", "#c9ccd4"), ("#b8652f", "#7c8390"), ("#f7a8a8", "#e9eef5"), ("#c96a3c", "#8fa3b4"), ("#8a4322", "#56687a"),
       ("#eaa070", "#c9d6e0"), ("#8fd05a", "#6ab8e8"), ("#2a5a22", "#1f4a6a"), "#fff0d6", "#e8788a", "#ffc93a", "#f2a0ae", "#4a2410"]
MOUSE = [("#c9c3c4", "#f6e6c4"), ("#8d8589", "#c9ab7c"), ("#5fb04a", "#e8b830"), ("#3f8f3c", "#b8861c"), ("#a5e07a", "#ffe27a"),
         ("#6cc25a", "#f2d04a"), ("#3f9a45", "#c79a22"), "#fbf8f4", "#f7a8b8", "#f9b9c6", "#f0708c", "#cfd5e2", "#4a3038", "#1a1210", "#6a4630"]
BEETLE = [("#3fa86f", "#8a5fd0"), ("#2c8558", "#6a45ac"), ("#1f5a42", "#43277a"), ("#a5e07a", "#ffd95a"), ("#2f8a60", "#7048b4"),
          ("#58b888", "#a585e0"), ("#8bd45e", "#f2c53a"), ("#5fae48", "#c9951f"), ("#74c458", "#e0ad2c"), ("#17463a", "#33205e"),
          ("#3fa878", "#b08ae8"), ("#123a2a", "#2a1650"), ("#0f3024", "#22113f"), "#f29aa8"]
BEAR = [("#a9764a", "#a4a6ae"), ("#6e4526", "#62646e"), ("#9c6238", "#9a8fb0"), ("#5e3519", "#5b5078"), ("#c08a55", "#c4b8dc"),
        ("#5fae48", "#4a9ae0"), ("#3f8a3a", "#2f6fb8"), ("#7a4a34", "#55505e"), ("#c79a6c", "#c6c8d0"), ("#8a5526", "#7a8494"),
        ("#d9a58a", "#d2d4da"), ("#f2a0a0", "#e6e8ee"), "#f6e3c2", "#2e1e18", "#21110a", "#efe3c8"]
TULIP = [("#f58fbb", "#ffd24a"), ("#e2578f", "#f28a2a"), ("#ffc1dc", "#fff0a0"), ("#f7a8b8", "#ffc09a"), "#fffaf0", "#e9dfd2",
         "#4f9a3c", "#63b04a", "#9ad870", "#5a3a32", "#1c100c", "#6a4630"]
JAM = [("#a8348a", "#f08a3a"), ("#7c1f68", "#c65e1c"), ("#d268b6", "#ffb870"), ("#ff8fc0", "#ffa48a"), ("#d9c8e6", "#f2dcc4"),
       ("#5a2a9a", "#d0481e"), ("#ff8f9f", "#b9a2ee"), ("#e0475a", "#7a5fd0"), ("#d99a64", "#9aa8b8"), ("#b06e3c", "#66758a"),
       ("#edb884", "#c8d4e0"), ("#e9b6dd", "#ffd9b0"), ("#8a2a72", "#b0501c"), "#fff6e4", "#6fb84e", "#c98a4a", "#2a0a22", "#fff6f2"]
SPARKET = [("#7ab84a", "#e0503a"), ("#c4e88a", "#ffb49a"), ("#4a7a2a", "#9a2a20"), ("#9fd468", "#f07a5e"), ("#a5e07a", "#ffc27a"),
           ("#6fb84e", "#e88a3a"), ("#6a8a2a", "#c0502a"), ("#1f2a10", "#3a100c"), "#f29aa8", "#ffe14a", "#1f1a10"]
BONFI = [("#51423c", "#34507e"), ("#ff9a4a", "#8fd8ff"), ("#2c2321", "#1c2c4c"), ("#75605a", "#4f6c9c"), ("#ff7a2b", "#9fe8ff"), ("#e8c08a", "#dfe8f2"), ("#b07a48", "#8fa3c0"), ("#ff6a2b", "#9fe8ff"),
         ("#ffd257", "#f0ffff"), ("#ff9a3a", "#c4f2ff"), ("#ff9a2b", "#bff0ff"), ("#b06a22", "#5aa0d0"), ("#2a1c0c", "#101c30"), "#f29aa8", "#1f1a10"]
PAIRS = dict(kettlekit=CAT, steamtabby=CAT, cloverbit=MOUSE, fortunouse=MOUSE, fernbeetle=BEETLE, frondrhino=BEETLE, pinecub=BEAR,
             conifurr=BEAR, tulipuff=TULIP, tuliploft=TULIP, jamling=JAM, jamboree=JAM, sparket=SPARKET, bonfiricket=BONFI)
rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
root, out = sys.argv[1], sys.argv[2]
names = sys.argv[3].split(",") if len(sys.argv) > 3 else list(PAIRS)
row = []
for name in names:
    pairs = [list(p) if isinstance(p, tuple) else [p, p] for p in PAIRS[name] + SAME]
    with open(f"{root}/{name}/{name}-glimmer.json", "w") as f:
        f.write("[" + ",".join(json.dumps(p, separators=(",", ":")) for p in pairs) + "]")
    table = CM.recolouring([(rgb(a), rgb(b)) for a, b in pairs])
    for fr in os.environ.get("FR", "walk-00,wave-08").split(","):
        im = np.array(Image.open(f"{root}/{name}/{name}-{fr}.png").convert("RGBA"))
        g = im.copy()
        g[..., :3] = CM.recolour(np.ascontiguousarray(im[..., 2::-1]), table)[..., ::-1]
        both = np.concatenate([im, g], 0)[:, im.shape[1] // 5: im.shape[1] * 4 // 5]
        bg = np.full(both.shape[:2] + (3,), (205, 217, 211), np.float32)
        a = both[..., 3:].astype(np.float32) / 255
        row.append((both[..., :3] * a + bg * (1 - a)).astype(np.uint8))
Image.fromarray(np.concatenate(row, 1)).save(out)
