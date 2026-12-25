"""lshiny.py <frames root> <out.png> [name ...]: Glimmer colour pairs for Larch's four families (<root>/<name>/<name>-glimmer.json,
one scheme per family) and a plain / Glimmer check picture made with the app's own recolouring.
Deer: a pale cream coat with blossom-pink leaves. Mushrooms: blue caps (Myceliath's goes gold, its glow pink).
Pups: a lilac coat, a rose flower. Rose family: aqua petals, a lilac caterpillar."""
import json, sys
import numpy as np
from PIL import Image
sys.path.insert(0, str(__import__("pathlib").Path("/home/user/sprigcast/src")))
from sprigcast import critter_models as CM
root, out = sys.argv[1], sys.argv[2]
EYES = [["#141018", "#141018"], ["#4a3a36", "#4a3a36"], ["#ffffff", "#ffffff"], ["#14100e", "#14100e"]]
DEER = [["#c08247", "#f1e6d2"], ["#8f5a2b", "#cfbe9f"], ["#d9a066", "#fbf4e6"], ["#cf9a56", "#f3ead8"], ["#a87536", "#d6c7ac"], ["#e3b877", "#fcf6ea"],
        ["#7c5230", "#e9dcc4"], ["#573620", "#bfad8e"], ["#99693f", "#f6eedd"], ["#f8e8cc", "#fffaf0"],
        ["#543c24", "#bfae90"], ["#3c2424", "#a39378"], ["#6c543c", "#d4c5a8"], ["#84543c", "#e0d2b6"], ["#9c6c3c", "#ecdfc6"], ["#b48454", "#f6ecd8"], ["#6c3c24", "#cbb99a"], ["#cc8454", "#fbf3e4"],
        ["#7fc14e", "#f6a6c4"], ["#4f9438", "#d9709a"], ["#a6dc6a", "#fbc8dc"], ["#54843c", "#d9709a"], ["#9ccc6c", "#fbc0d8"], ["#84b454", "#f6a6c4"], ["#6c9c3c", "#e88cb0"],
        ["#93602f", "#e8c9c0"], ["#6b411d", "#c9a39c"], ["#7d5733", "#d9cbb2"], ["#5a3b20", "#c2b092"], ["#4a2f1a", "#8a7460"], ["#d9974e", "#f2c84a"], ["#f2a0ae", "#f2a0ae"], ["#f0bfc4", "#f6ead8"], ["#3a2418", "#3a2418"], ["#9c9c84", "#f2ece0"], ["#b4b49c", "#fbf6ec"], ["#ccb49c", "#fffaf2"], ["#242424", "#242424"], ["#3c3c3c", "#3c3c3c"]]
SHROOM = [["#dc4a3c", "#3f7fe0"], ["#b5332d", "#2a56b0"], ["#e2742c", "#35a6d6"], ["#b9521c", "#1f7bb0"], ["#7446ad", "#e6b63c"], ["#4a2a80", "#b3862a"],
          ["#9ff3e3", "#ffd2e6"], ["#49d8c2", "#ff7fb6"], ["#f7ecd9", "#f7ecd9"], ["#e6d3b6", "#e6d3b6"], ["#fff6e4", "#fff6e4"], ["#f3dcc4", "#dfe8f6"], ["#d9b99c", "#b4c3dc"],
          ["#ee6c5c", "#5c94ee"], ["#e45f52", "#4f8ae8"], ["#f08878", "#7fb0f4"], ["#f4a090", "#9cc4f6"], ["#fc9c6c", "#5cbfe8"], ["#fcb484", "#84d0f0"], ["#fccdb4", "#b4e2f6"], ["#8a5cc0", "#f0c85a"], ["#f4a3a6", "#f4a3a6"], ["#4a2f2a", "#4a2f2a"], ["#fbf3e6", "#fbf3e6"], ["#0d3a3a", "#4a1030"], ["#39c6b4", "#f070a8"], ["#2a150b", "#2a150b"], ["#8a5326", "#8a5326"]]
PUP = [["#f0b548", "#b79be8"], ["#d08f2c", "#8f72c6"], ["#f8cf6e", "#d2bdf4"], ["#fff6e2", "#fbf6ff"], ["#fdfdf8", "#fdfdf8"], ["#e9dcc0", "#e2d6f2"],
       ["#ffd43a", "#ff9ec0"], ["#f5a81e", "#f0709c"], ["#e8901a", "#d9508a"], ["#7fc14e", "#7fc14e"], ["#4f9438", "#4f9438"], ["#f2a0ae", "#f2a0ae"], ["#f0bfc4", "#e6daf6"], ["#3a2a22", "#3a2a22"]]
ROSE = [["#f28cab", "#6fd3e0"], ["#d85c86", "#3aa6c0"], ["#fbc3d2", "#bdeef4"], ["#b8446e", "#2a7f9e"], ["#fff0ea", "#f2fbff"], ["#fc9cb4", "#8fe0ea"], ["#e49cb4", "#7fd2e0"], ["#cc849c", "#5fb8cc"], ["#b46c84", "#3f9db4"], ["#cc6c9c", "#48a8c4"],
        ["#8fd05a", "#b49ae6"], ["#5fa83e", "#8a6cc8"], ["#c2e98e", "#d9c8f6"], ["#6a2a40", "#24405a"], ["#3a1522", "#10283a"], ["#b0506e", "#3f8fb0"], ["#6a2530", "#6a2530"]]
FAM = {"seedlet": DEER, "saplimb": DEER, "oakenhart": DEER, "mushmop": SHROOM, "capstool": SHROOM, "myceliath": SHROOM,
       "dandelet": PUP, "puffpaw": PUP, "galefluff": PUP, "inchrose": ROSE, "cocoonrose": ROSE, "monarose": ROSE}
rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
row = []
for name in sys.argv[3:] or FAM:
    pairs = FAM[name] + EYES
    json.dump(pairs, open(f"{root}/{name}/{name}-glimmer.json", "w"))
    table = CM.recolouring([(rgb(a), rgb(b)) for a, b in pairs])
    im = np.array(Image.open(f"{root}/{name}/{name}-idle-00.png").convert("RGBA"))
    g = im.copy()
    g[..., :3] = CM.recolour(im[..., 2::-1], table)[..., ::-1]
    both = np.concatenate([im, g], 0)
    w = both.shape[1]
    both = both[:, w // 5: w - w // 5]
    bg = np.full(both.shape[:2] + (3,), (205, 217, 211), np.float32)
    a = both[..., 3:].astype(np.float32) / 255
    row.append((both[..., :3] * a + bg * (1 - a)).astype(np.uint8))
Image.fromarray(np.concatenate(row, 1)).save(out)
