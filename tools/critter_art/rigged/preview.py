"""preview.py <kind> <out.png> <move> : a quick flat contact sheet of every frame of a move (no Blender), to check poses."""
import os, sys
sys.path.insert(0, "/tmp/jk"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import importlib
C = importlib.import_module(os.environ.get('MOD', 'brick')); Fm = importlib.import_module(os.environ.get('MOD', 'brick') + '_film'); Fm.N = getattr(Fm, 'N', None) or importlib.import_module('brick_film').N
kind, out, moves = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
PXU = int(os.environ.get("PXU", "70")); W, H = int(4.6 * PXU), int(3.4 * PXU)
cam = np.array([0, -10, 2.35]); at = np.array([0, 0, 1.22]); fw = at - cam; fw /= np.linalg.norm(fw)
rt = np.cross(fw, [0, 0, 1]); rt /= np.linalg.norm(rt); upv = np.cross(rt, fw)
L = np.array([-.5, -.6, .7]); L /= np.linalg.norm(L)
Fc = m.Fc
tiles = []
for a in moves:
    for i in range((getattr(Fm, "SLOTS", {}).get(a) if os.environ.get("OWN") and a in getattr(Fm, "SLOTS", {}) else Fm.N.get(a, 72) if a != "ko" else 7)):
        V, A = Fm.shape(m, a, i)
        col = m.sc.colour(m.V)[:, :3] ** (1 / 2.2)
        nrm = np.zeros_like(V); fn = np.cross(V[Fc[:, 1]] - V[Fc[:, 0]], V[Fc[:, 2]] - V[Fc[:, 0]])
        for k in range(3): np.add.at(nrm, Fc[:, k], fn)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)[:, None]
        sh = .45 + .55 * np.clip(nrm @ L, 0, 1)
        P = V - at
        x = ((P @ rt) * PXU + W / 2).astype(int); y = (H / 2 - (P @ upv) * PXU).astype(int); d = P @ fw
        img = np.full((H, W, 3), 40, np.uint8); zb = np.full((H, W), 1e9, np.float32)
        ok = (x >= 1) & (x < W - 1) & (y >= 1) & (y < H - 1)
        o = np.argsort(-d[ok]); xs, ys, cs_ = x[ok][o], y[ok][o], (col[ok][o] * sh[ok][o][:, None] * 255).clip(0, 255).astype(np.uint8)
        for dx in (0, 1):
            for dy in (0, 1):
                img[ys + dy, xs + dx] = cs_
        gy = int(H / 2 - ((np.array([0, 0, 0]) - at) @ upv) * PXU); img[gy:gy + 1, :, :] = 90
        cw = int(os.environ.get('CROPW', W)); ch = int(os.environ.get('CROPH', H)); x0 = (W - cw) // 2; y0 = min(H - ch, gy + int(.25 * PXU) - ch)
        tiles.append(Image.fromarray(img[max(y0,0):max(y0,0) + ch, x0:x0 + cw]))
cols = int(os.environ.get("COLS", "8")); rows = -(-len(tiles) // cols)
W, H = tiles[0].size
sheet = Image.new("RGB", (cols * W, rows * H))
for k, t in enumerate(tiles): sheet.paste(t, ((k % cols) * W, (k // cols) * H))
sheet.save(out)
