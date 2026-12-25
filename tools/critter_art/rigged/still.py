"""still.py <kind> <out.png> [views]: a turn-around (front three-quarter, side, back three-quarter, top-ish) on a soft wall."""
import os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import importlib
C = importlib.import_module(os.environ.get('MOD', 'brick'))
from stage import Stage
from PIL import Image

kind, out = sys.argv[1], sys.argv[2]
yaws = [float(v) for v in (sys.argv[3] if len(sys.argv) > 3 else "0.45,1.57,3.0,-2.2").split(",")]
PXL = int(os.environ.get("PX", "480"))
t0 = time.time()
m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
print("built", len(m.V), round(time.time() - t0), flush=True)
st = Stage(m, res=(PXL, PXL), ss=2, samples=int(os.environ.get("S", "16")), fur=getattr(m, "K", {}).get("fur"), grain=tuple(float(v) for v in os.environ.get("GRAIN", "110,.6" if os.environ.get("MOD", "brick") == "brick" else "70,.22").split(",")), wall="#d6dccf")
span = max(m.box[1][1] - m.box[0][1], 2.0)
span = float(os.environ.get("SPAN", span))  # SPAN and ATZ: a wider, higher view for tall ears
st.camera((0, 0, float(os.environ.get("ATZ", ".55"))), (0, -10, 2.6), span * 1.08)
ims = []
for k, yw in enumerate(yaws):
    V, A = C.pose(m, {"eyes": "open"})
    c, s_ = np.cos(yw), np.sin(yw)
    Rz = np.array([[c, -s_, 0], [s_, c, 0], [0, 0, 1]], np.float32)
    V = (V - [0, m.mid_y, 0]) @ Rz.T
    A = np.einsum("ij,vjk->vik", Rz, A)
    f = f"/tmp/jk/v{k}.png"
    ims.append(st.shot(V.astype(np.float32), A.astype(np.float32), f))
    print("view", k, round(time.time() - t0), flush=True)
W = sum(i.size[0] for i in ims)
sheet = Image.new("RGB", (W, ims[0].size[1]))
x = 0
for i in ims:
    sheet.paste(i.convert("RGB"), (x, 0))
    x += i.size[0]
sheet.save(out)
