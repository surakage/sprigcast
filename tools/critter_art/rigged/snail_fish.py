"""snail_fish.py <out dir>: Pond Cast's angler pictures for a snail (SNAIL=<kind>), laid out as fish.py's are (30
pictures, <name>-fishing.json). A snail has no paws: it holds the rod in its mouth and fishes with its neck, rearing
back to cast, heaving back with its whole body to pull."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snail as R
from stage import Stage

NAME = R.NAME
W, H, SS = 360, 380, int(os.environ.get("SS", 2))
UNIT, ATZ = float(os.environ.get("UNIT", 118)), float(os.environ.get("ATZ", 1.05))
AT, FRM = np.array([0, 0, ATZ]), np.array([0, -10, ATZ + 1.1])
YAW = math.radians(float(os.environ.get("YAWD", 212)))
K = R.TALL / 2.0 * float(os.environ.get("FKS", 1.0))
HY = float(os.environ.get("HY", ".55"))  # the head is turned a little so the rod in its mouth shows


def rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def poses():
    out = {}

    def add(name, rod, over=False, **p):
        p.setdefault("mouth", "shut")
        out[name] = dict(p=p, rod=rod, over=over)
    for i in range(6):
        b = math.sin(i / 6 * math.tau)
        add(f"stand{i}", (0, -.80, .60 + .03 * b), chest=(0, .02 * b, 0), head=(HY, .02 + .01 * b, 0), tail=(.5 * b, .15), ear={1: .04 * b, -1: -.04 * b}, shell=.02 * b)
    for i in range(3):
        k = (i + 1) / 3
        add(f"back{i}", (0, .15 + .35 * k, .95), True, chest=(0, -.30 * k, 0), head=(HY, -.28 * k, 0), tail=(-.6 * k, .4 * k), ear={1: -.10 * k, -1: -.10 * k}, shell=-.08 * k)
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    cp = [-.30, .15, .38, .22, .08, 0]
    for i in range(6):
        k = i / 5
        add(f"throw{i}", rd[i], i == 0, chest=(0, cp[i], 0), head=(HY, cp[i] * .7, 0), tail=(.8 * math.sin(k * math.pi), .5), ear={1: .25 * cp[i], -1: .25 * cp[i]}, shell=cp[i] * .35)
    for i in range(2):
        add(f"strike{i}", (0, -.45 + .1 * i, .9), chest=(0, -.22 - .08 * i, 0), head=(HY, -.24 - .10 * i, 0), tail=(.5, .8), ear={1: -.15, -1: -.15}, shell=-.10)
    for i in range(8):
        a = i / 8 * math.tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (0, -.60 + .12 * hv, .80 + .08 * hv), hips=(0, .05 * hv, 0, 0, -.07 * hv), chest=(0, -.14 - .28 * hv, 0), head=(HY, -.10 - .20 * hv, .04 * math.sin(a)),
            tail=(.6 * math.sin(a - .8), .4 + .5 * hv), ear={1: -.10 - .15 * hv, -1: -.10 - .15 * hv}, shell=-.06 - .14 * hv, eyes="shut" if hv > .6 else "open")
    for i in range(3):
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", (0, -.10, 1.0), hips=(0, 0, (.0, .04, .02)[i], 0, 0), chest=(0, -.20 * k, 0), head=(HY + .2, -.22 * k, .10 * (i - 1)), tail=(.8 * (i - 1), .8),
            ear={1: -.30 * k, -1: -.30 * k}, eyes="happy", mouth="open")
    for i in range(2):
        add(f"droop{i}", (0, -.95, .22), chest=(0, .22 + .06 * i, 0), head=(HY * .5, .26 + .06 * i, 0), tail=(0, -.5), ear={1: .30, -1: .30}, shell=.05)
    return out


def px(pt):
    f = AT - FRM
    f = f / np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    d = np.asarray(pt, float) - AT
    return [round(W / 2 + float(d @ r) * UNIT, 1), round(H / 2 - float(d @ u) * UNIT, 1)]


out = sys.argv[1]
os.makedirs(out, exist_ok=True)
m = R.build(cache=os.path.dirname(os.path.abspath(__file__)) + f"/{NAME}.npz")
M = rotz(YAW) * K
mouth = R.NECK + (np.array([0, -.46 - .49, 1.13 - .21]) - R.NECK) * R.HS  # just in front of its mouth
mouth = mouth + np.array([0, 0, getattr(m, "head_dz", 0.0)])  # a grown neck carries the head higher
near = np.nonzero(np.linalg.norm(m.V - mouth, axis=1) < .10)[0]
mid = np.array([0, .35, 0])  # the game's foot point: the middle of the body
only = os.environ.get("ONLY")
st = None
info = {"foot": px(M @ mid * 0), "tall": H, "hold": "mouth", "grip": {}, "aim": {}, "over": {}}
for name, d in poses().items():
    V, A = R.pose(m, d["p"])
    V2 = ((V - mid) @ M.T).astype(np.float32)
    g = V2[near].mean(0)
    info["grip"][name] = px(g)
    a, b = px(g), px(g + rotz(YAW) @ np.asarray(d["rod"], float))
    info["aim"][name] = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 1)
    info["over"][name] = bool(d["over"])
    f = f"{out}/{NAME}-{name}.png"
    if os.path.exists(f) or (only and name not in only.split(",")):
        continue
    if st is None:
        st = Stage(m, res=(W, H), ss=SS, samples=14, fur=R.FUR, shadow=False)
        st.camera(tuple(AT), tuple(FRM), W / UNIT)
    st.shot(V2, np.einsum("ij,vjk->vik", M, A), f)
    print(name, flush=True)
json.dump(info, open(f"{out}/{NAME}-fishing.json", "w"), indent=1)
