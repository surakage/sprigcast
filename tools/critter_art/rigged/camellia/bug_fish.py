"""bug_fish.py <out dir>: Pond Cast's angler pictures for a six-legged critter (BUG=beetle|cricket, KIND=<critter>), in the
format of fish.py: seen from behind and a little to the left, no rod (the game draws it), and <critter>-fishing.json
with the grip point, the rod's angle and whether it passes in front, for every picture. The bug stands on five legs
and holds the rod in its left front foot; for the strike and the pull it rears and takes it in both front feet."""
import importlib, json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("CRITTER", "beetle_film")
import film as FL
from stage import Stage
from clook import cache
B = FL.R.BUG  # BUG=cricket picks the crickets, as for beetle_film
NAME, LEGS = B.NAME, B.LEGS
W, H, SS = 360, 380, int(os.environ.get("SS", 2))
UNIT, ATZ = float(os.environ.get("UNIT", 150)), float(os.environ.get("ATZ", 1.0))
AT, FRM = np.array([0, 0, ATZ]), np.array([0, -10, ATZ + 1.1])
YAW = math.radians(212)
HL, HR_ = LEGS[(1, 0)]["H"], LEGS[(-1, 0)]["H"]


def poses():
    out = {}

    def add(name, grip, other=None, body=(0, 0, 0, 0, 0, 0), head=(0, 0, 0), fern=(0, 0), ant=0.0, rod=(0, -.8, .6), over=False, **face):
        feet = {(1, 0): tuple(HL + np.asarray(grip, float))}
        if other is not None:
            feet[(-1, 0)] = tuple(HR_ + np.asarray(other, float) * (-1, 1, 1))
        out[name] = dict(p=dict(body=body, head=head, fern=fern, ant={1: ant, -1: ant * .6}, feet=feet, **face), rod=rod, over=over)
    R0 = np.array([.46, -.22, .30])
    for i in range(6):
        b = math.sin(i / 6 * math.tau)
        add(f"stand{i}", R0 + [0, 0, .015 * b], body=(0, 0, .008 * b, 0, .04, 0), head=(.10, .03, 0), fern=(.25 * b, 0), ant=.10 * b, rod=(0, -.80, .60 + .03 * b))
    for i in range(3):
        k = (i + 1) / 3
        add(f"back{i}", R0 + [.02 * k, .22 * k, .34 * k], body=(0, .03 * k, 0, 0, .04 + .10 * k, 0), head=(.14, -.10 * k, 0), fern=(-.3 * k, -.3 * k), ant=.2 * k,
            rod=(0, .15 + .35 * k, .95), over=True)
    fw = [(.48, 0, .64), (.46, -.34, .54), (.44, -.50, .30), (.46, -.42, .26), (.46, -.30, .28), tuple(R0)]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):
        k = i / 5
        lean = math.sin(min(1.0, k * 1.6) * math.pi)
        add(f"throw{i}", fw[i], body=(0, -.05 * lean, -.02 * lean, 0, .04 - .10 * lean, 0), head=(.08, .10 * lean, 0), fern=(.2, .5 * lean), ant=.25 * lean,
            mouth="open" if i in (1, 2) else "shut", rod=rd[i], over=i == 0)
    for i in range(2):
        add(f"strike{i}", (.30, -.40, .50 + .10 * i), (.30, -.40, .42 + .10 * i), body=(0, .04, .03, .25, .22 + .06 * i, 0), head=(0, -.12, 0), fern=(0, -.4), ant=.3,
            rod=(0, -.45 + .1 * i, .9))
    for i in range(8):
        a = i / 8 * math.tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (.30, -.42 + .10 * hv, .44 + .12 * hv), (.30, -.42 + .10 * hv, .36 + .12 * hv), body=(0, .05 + .06 * hv, .02, .25, .20 + .14 * hv, 0),
            head=(0, -.08 - .08 * hv, .04 * math.sin(a)), fern=(.3 * math.sin(a), -.3 - .3 * hv), ant=.2 + .2 * hv, rod=(0, -.60 + .12 * hv, .80 + .08 * hv))
    for i in range(3):
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", (.50, -.10, .40 + .34 * k), (.50, -.10, .40 + .34 * k), body=(0, 0, (.0, .06, .02)[i], 0, .26 * k, 0), head=(.25, -.10, 0), fern=(.4 * (i - 1), 0), ant=.4,
            eyes="happy", mouth="open", rod=(0, -.10, 1.0))
    for i in range(2):
        add(f"droop{i}", (.42, -.30, .06 - .02 * i), body=(0, 0, -.03 - .01 * i, 0, -.05, 0), head=(.05, .24 + .06 * i, 0), fern=(0, .5), ant=-.3, rod=(0, -.95, .22))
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
m = B.build(cache=cache(FL.R))
M = FL.rotz(YAW).astype(np.float64)
near = np.nonzero(np.linalg.norm(m.V - LEGS[(1, 0)]["F"], axis=1) < .10)[0]
MID = np.array([0, float(os.environ.get("MIDY", ".15")), 0])  # a long body: the "foot" point is under its middle, nearer the front legs
st = None
info = {"foot": px(M @ MID), "tall": H, "hold": "left front foot, out to its side", "grip": {}, "aim": {}, "over": {}}
for name, d in poses().items():
    V, A = B.pose(m, d["p"])
    V2 = (V @ M.T).astype(np.float32)
    g = V2[near].mean(0)
    info["grip"][name] = px(g)
    a, b = px(g), px(g + M @ np.asarray(d["rod"], float))
    info["aim"][name] = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 1)
    info["over"][name] = bool(d["over"])
    f = f"{out}/{NAME}-{name}.png"
    if os.path.exists(f) or (os.environ.get("ONLY") and name not in os.environ["ONLY"].split(",")):
        continue
    if st is None:
        st = Stage(m, res=(W, H), ss=SS, samples=14, fur=B.FUR, shadow=False)
        st.camera(tuple(AT), tuple(FRM), W / UNIT)
    im = st.shot(V2, np.einsum("ij,vjk->vik", M, A), f)
    al = np.asarray(im)[..., 3]
    print(name, "TOUCHES BORDER" if max(al[0].max(), al[-1].max(), al[:, 0].max(), al[:, -1].max()) > 8 else "", flush=True)
json.dump(info, open(f"{out}/{NAME}-fishing.json", "w"), indent=1)
