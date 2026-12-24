"""look.py <module> <out.png>: a critter standing, from the front, three quarters, the side and behind, with a paw up."""
import importlib, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage import Stage
from PIL import Image
import film
R = importlib.import_module(sys.argv[1])
PX = int(os.environ.get("PX", "150"))
W, H = 3 * PX, int(3.2 * PX)
m = R.build(cache=f"/tmp/s5/{R.NAME}.npz")
st = Stage(m, res=(W, H), ss=1, samples=int(os.environ.get("S", "12")), fur=R.FUR, shadow=False)
st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
k = 1.78 / m.tall
shots = []
for j, (yaw, up) in enumerate(((0.0, 0), (.55, 0), (1.45, 0), (math.pi * .85, 0), (.35, 1))):
    hands, poles = {}, {}
    p = {}
    if up:
        h, po = film.raised(m, -1, 1.0, .2)
        p = {"hand": {-1: h}, "pole": {-1: po}, "roll": {-1: math.pi}, "open": {-1: 1.0, 1: .45}, "mouth": "open", "eyes": "happy", "head": (0, 0, .08)}
    V, A = R.pose(m, p)
    M = (film.rotz(yaw) * k).astype(np.float32)
    f = f"/tmp/s5/_look{j}.png"
    st.shot(V @ M.T, np.einsum("ij,vjk->vik", M, A), f, bg=None)
    shots.append(Image.open(f).convert("RGBA"))
o = Image.new("RGBA", (W * len(shots), H), "#2c3442")
for j, im in enumerate(shots):
    o.alpha_composite(im, (j * W, 0))
o.convert("RGB").save(sys.argv[2])
