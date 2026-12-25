"""fish.py <out dir>: Pond Cast's angler pictures for the rigged critter, as Mallow's game reads them: seen from behind
and a little to the left, feet at one fixed point, no rod (the game draws it), and <critter>-fishing.json saying where
the rod is held in every picture, which way it points, and whether it goes in front of the critter."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib
R = importlib.import_module(os.environ.get("CRITTER", "raccoon"))
import upright_film as FL
from stage import Stage

NAME = getattr(R, "NAME", "pilfurr")
KS = float(os.environ.get("FKS") or getattr(R, "TALL", 2.05) / 2.05)  # the family grows: the pup is drawn smaller
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
ez = lambda x: x * x * (3 - 2 * x)
mix = lambda a, b, t: tuple(np.asarray(a, float) * (1 - t) + np.asarray(b, float) * t)
RS = R.ARM[-1]["S"]  # its right shoulder (it holds the rod on its right)
LS = R.ARM[1]["S"]


def poses():
    """From behind, the big head and tail hide anything held in front of it, so the rod is held out to its right
    side where it shows, and the left arm works out on the left."""
    out = {}
    R0 = np.array([-.42, -.20, -.10])  # the right paw at rest, from its shoulder
    L0 = (.24, -.07, -.38)
    def add(name, r, l=L0, rod=(0, -.8, .6), over=False, **p):
        # seen from behind and a little left, "ahead" runs to the left of the picture, so the rod goes in its LEFT paw:
        # held in the right it would cross behind the head. (The points above are written for the right; mirrored here.)
        mx = lambda v: (-v[0], v[1], v[2])
        both = p.pop("both", False)
        p["open"] = {1: .15, -1: 1.0 if name.startswith("cheer") else .15 if both else .5}
        for k in ("chest", "head"):
            if k in p:
                p[k] = mx(p[k])
        sw, lf = p.get("tail", (0, 0))  # the tail swings round to its right, clear of the paw that holds the rod
        p["tail"] = (1.3 + .25 * sw, -.5 + .3 * lf)
        if hasattr(R, "FISH_TAIL"):  # a long tail needs its own carrying, or it hangs out of the picture
            p["tail"] = R.FISH_TAIL(name, sw, lf)
        out[name] = dict(p={"hand": {1: mx(r), -1: mx(l)}, "pole": {-1: (-.9, .5, -.3), 1: (.9, .5, -.3)},
                            "paw": {1: ((0, -.9, .35), (-1, 0, 0)), **({} if name.startswith(("cheer", "back", "throw")) else {-1: ((0, -.9, .35), (1, 0, 0))} if both else {-1: (None, (1, .2, 0))})}, **p}, rod=rod, over=over)
    for i in range(6):  # stand: breathing, the rod tip bobbing a little
        b = math.sin(i / 6 * math.tau)
        add(f"stand{i}", R0 + [0, 0, .012 * b], hips=(0, 0, -.006 - .006 * b, 0, 0), head=(-.10, .03 + .01 * b, 0), tail=(.5 * b, .2), ear={1: .03 * b, -1: -.03 * b}, rod=(0, -.80, .60 + .03 * b))
    up = [(-.42, -.06, .12), (-.42, .06, .22), (-.40, .14, .24)]
    for i in range(3):  # back: the rod goes up and back, the left paw comes out to balance
        k = (i + 1) / 3
        add(f"back{i}", up[i], mix(L0, (.36, -.20, -.05), k), hips=(0, 0, -.01 * k, 0, 0), chest=(-.20 * k, -.10 * k, 0), head=(-.16 * k, -.05 * k, 0), tail=(-.8 * k, .5 * k),
            rod=(0, .15 + .35 * k, .95), over=True)
    fw = [(-.40, .06, .26), (-.40, -.20, .18), (-.38, -.30, .0), (-.40, -.26, -.06), (-.42, -.22, -.09), tuple(R0)]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):  # throw: the whip forward, the follow-through, back to holding
        k = i / 5
        lean = math.sin(min(1.0, k * 1.6) * math.pi) * .16
        add(f"throw{i}", fw[i], mix((.36, -.20, -.05), L0, ez(k)), hips=(0, 0, -.02 * math.sin(k * math.pi), 0, 0), chest=(.15 * (1 - k), lean, 0), head=(-.08, .08 * math.sin(k * math.pi), 0),
            tail=(.9 * math.sin(k * math.pi), .6), mouth="open" if i in (1, 2) else "shut", rod=rd[i], over=i == 0)
    YW = float(os.environ.get("YAWT", ".45"))
    for i in range(2):  # strike: a sharp two-pawed lift to set the hook, the body turned towards the water
        add(f"strike{i}", (.15, -.42, .06 + .10 * i), (-.33, -.38, -.02 + .10 * i), hips=(0, 0, -.02, YW, 0), chest=(0, -.14 - .06 * i, 0), head=(-.08, -.08, 0), tail=(.6, .9), ear={1: .08, -1: -.08},
            rod=(0, -.45 + .1 * i, .9), both=True)
    for i in range(8):  # pull: both paws on the rod, braced and leaning back, heaving with its whole body
        a = i / 8 * math.tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (.15, -.42 + .08 * hv, .0 + .10 * hv), (-.33, -.38 + .08 * hv, -.08 + .10 * hv), hips=(0, .04 * hv, -.03 - .02 * hv, YW, -.10 - .16 * hv),
            chest=(0, -.06 - .08 * hv, 0), head=(-.08, -.04 - .06 * hv, .03 * math.sin(a)), tail=(.7 * math.sin(a - .8), .5 + .4 * hv), ear={1: .05 * hv, -1: -.05 * hv},
            leg={1: -.10 - .16 * hv + .25, -1: -.10 - .16 * hv - .15}, rod=(0, -.60 + .12 * hv, .80 + .08 * hv), both=True)
    for i in range(3):  # cheer: both paws flung up and out
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", (-.40, -.04, .08 + .26 * k), (.40, -.04, .08 + .26 * k), hips=(0, 0, (.0, .05, .02)[i], 0, 0), head=(-.30, -.06, 0), open={1: 1.0, -1: .15}, tail=(.8 * (i - 1), .8),
            eyes="happy", mouth="open", rod=(0, -.10, 1.0))
    for i in range(2):  # droop: it got away
        add(f"droop{i}", (-.36, -.16, -.28 - .02 * i), hips=(0, 0, -.02 - .01 * i, 0, 0), chest=(0, .10 + .04 * i, 0), head=(-.05, .22 + .06 * i, 0), tail=(0, -.8), ear={1: -.14, -1: .14},
            rod=(0, -.95, .22))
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
R_M = m = R.build(cache=os.path.dirname(os.path.abspath(__file__)) + f"/{NAME}.npz")
M = FL.rotz(YAW).astype(np.float64) * KS
palm = R.ARM[1]["Wr"] + .055 * R.ARM[1]["d"]
near = np.nonzero(np.linalg.norm(m.V - palm, axis=1) < .105)[0]
if len(near) < 8:  # a big or far-set hand: the nearest of its skin instead
    near = np.argsort(np.linalg.norm(m.V - palm, axis=1))[:40]
todo = poses()
only = os.environ.get("ONLY")
st = None
info = {"foot": px((0, 0, 0)), "tall": H, "hold": "left paw, out to its side", "grip": {}, "aim": {}, "over": {}}
for name, d in todo.items():
    V, A = R.pose(m, d["p"])
    V2 = (V @ M.T).astype(np.float32)
    if getattr(R, "HOVER", 0):  # a floater fishes from the air, bobbing a little, its foot point still on the dock
        V2[:, 2] += R.HOVER / 150 + .02 * math.sin(len(info["grip"]) * 1.1)
    g = V2[near].mean(0)
    info["grip"][name] = px(g)
    a, b = px(g), px(g + (M / KS) @ np.asarray(d["rod"], float))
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
