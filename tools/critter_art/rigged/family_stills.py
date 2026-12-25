"""family_stills.py <frames root> <critter>... [--write]: the Field Journal pictures (256x256 webp, plain and Glimmer) from a rigged critter's first idle
picture, recoloured the way the app does it; and a preview sheet of both."""
import json, os, sys
import numpy as np
from PIL import Image
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "src"))
ROOT = sys.argv[1]
from sprigcast import critter_models as CM
OUT = REPO / "src/sprigcast/store/assets/critters"
rows = []
for n in [a for a in sys.argv[2:] if not a.startswith("--")]:
    f = f"{ROOT}/{n}/{n}-idle-00.png"
    im = Image.open(f if os.path.exists(f) else f"{ROOT}/{n}/{n}-walk-00.png").convert("RGBA")
    a = np.asarray(im)
    ys, xs = np.nonzero(a[..., 3] > 8)
    im = im.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    k = 236 / max(im.size)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    plain = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    plain.alpha_composite(im, ((256 - im.width) // 2, 246 - im.height))
    pairs = [(tuple(int(p[i:i + 2], 16) for i in (1, 3, 5)), tuple(int(g[i:i + 2], 16) for i in (1, 3, 5))) for p, g in json.load(open(f"{ROOT}/{n}/{n}-glimmer.json"))]
    table = CM.recolouring(pairs)
    arr = np.asarray(plain).copy()
    bgr = np.ascontiguousarray(arr[..., [2, 1, 0, 3]])
    bgr[..., :3] = CM.recolour(bgr, table)
    glim = Image.fromarray(np.ascontiguousarray(bgr[..., [2, 1, 0, 3]]), "RGBA")
    if "--write" in sys.argv:
        plain.save(f"{OUT}/{n}.webp", quality=92, method=6)
        glim.save(f"{OUT}/{n}-glimmer.webp", quality=92, method=6)
    rows.append((plain, glim))
sh = Image.new("RGBA", (256 * len(rows), 512), "#2a3340")
for i, (p, g) in enumerate(rows):
    sh.alpha_composite(p, (i * 256, 0)); sh.alpha_composite(g, (i * 256, 256))
sh.convert("RGB").save(f"{ROOT}/stills-sheet.png")
