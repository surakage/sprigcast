"""rose_fish.py <kind> <out dir>: Pond Cast's angler pictures for Inchrose, Cocoonrose and Monarose, in the shape of
Hickory's fish.py output (30 pictures 360x380 seen from behind and a little left, no rod, plus <critter>-fishing.json).
Run fish_flip.py on the result afterwards.
Inchrose rears up and holds the rod in its mouth. Cocoonrose has the rod wound in the leaf on top of its head and
fishes by leaning its whole pod. Monarose stands on the dock, wings stirring, the rod in its front feet."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rose as C
import rose_film as RF
from stage import Stage

kind, out = sys.argv[1], sys.argv[2]
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
SCALE = {"inchrose": 1.15, "cocoonrose": 1.0, "monarose": .86}[kind]
HOVER = -.20 * SCALE if kind == "monarose" else 0.0  # Monarose stands on its feet (its rest pose hangs .20 off the ground)
tau = math.tau
fly, pod, worm = kind == "monarose", kind == "cocoonrose", kind == "inchrose"


def poses():
    out = {}

    def add(name, rod, over=False, hop=0.0, **c):
        ch = dict(RF.REST)
        ch.update(up=.75 if worm else .2, flap=math.sin(len(out) * tau / 4) if fly else 0.0, wa=.10)
        ch.update(c)
        out[name] = dict(c=ch, rod=rod, over=over, hop=hop + HOVER)
    for i in range(6):
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", (0, -.80, .60 + .03 * b), nod=.03 * b, sy=1 + .012 * b, sx=1 - .006 * b)
    for i in range(3):
        k = (i + 1) / 3
        add(f"back{i}", (0, .15 + .35 * k, .95), over=True, fwd=-.35 * k, nod=-.30 * k, up=(.95 if worm else .2 + .5 * k), arm=.4 * k if pod else 0.0)
    fw = [-.35, .45, .75, .55, .25, 0]
    nd = [-.30, .20, .40, .25, .10, 0]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):
        add(f"throw{i}", rd[i], over=i == 0, fwd=fw[i], nod=nd[i], arch=.25 * max(0.0, fw[i]), mouth=1.0 if i in (1, 2) and not worm else 0.0)
    for i in range(2):
        add(f"strike{i}", (0, -.45 + .1 * i, .9), fwd=-.35 - .1 * i, nod=-.15, up=1.0 if worm else .6, eyes="open", sy=1.04, sx=.97)
    for i in range(8):
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (0, -.60 + .12 * hv, .80 + .08 * hv), fwd=-.30 - .25 * hv, nod=-.08 - .12 * hv, tilt=.06 * math.sin(a), arch=.15 + .2 * hv, up=.9 if worm else .5,
            sway=.2 * math.sin(a), eyes="shut" if hv > .7 else "open", sy=1 - .03 * hv, sx=1 + .02 * hv)
    for i in range(3):
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", (0, -.10, 1.0), up=1.0, nod=-.15 * k, eyes="happy", mouth=0.0 if worm else 1.0, hop=(.0, .10, .04)[i], tilt=.12 * (i - 1), arm=1.0 if pod else 0.0, armph=i * 1.5, wa=.55)
    for i in range(2):
        add(f"droop{i}", (0, -.95, .22), nod=.28 + .08 * i, arch=.35 + .1 * i, up=.35 if worm else 0.0, eyes="half", wa=.15)
    return out


def px(pt):
    f = AT - FRM
    f = f / np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    d = np.asarray(pt, float) - AT
    return [round(W / 2 + float(d @ r) * UNIT, 1), round(H / 2 - float(d @ u) * UNIT, 1)]


def main():
    os.makedirs(out, exist_ok=True)
    m = C.build(kind, cache=os.path.dirname(os.path.abspath(__file__)) + f"/{kind}.npz")
    if worm:  # the mouth: the front of its face, low
        front = m.V[np.argmin(m.V[:, 1] + .6 * np.abs(m.V[:, 0]))]
        at = front + np.array([0, .03, -.10])
        hold = "mouth, reared up"
    elif pod:
        at, hold = np.asarray(m.leaf_tip, float), "wound in the leaf on its head"
    else:
        at, hold = np.asarray(m.arms[1]["Wr"], float), "front feet"
    near = np.nonzero(np.linalg.norm(m.V - at, axis=1) < .10)[0]
    assert len(near) > 5, len(near)
    todo = poses()
    posed = {}
    for name, d in todo.items():
        c = d["c"]
        p, X = RF.act(m, c, "guard" if fly and name[:5] != "cheer" else "cheer" if name[:5] == "cheer" else "")
        V, A = C.pose(m, p)
        if worm:
            V = V + [0, 0, p.get("z", 0.0)]
        M = (RF.rotz(YAW) @ np.diag([X["sx"], X["sx"], X["sy"]]) * SCALE).astype(np.float64)
        V = (V - [0, m.mid_y, 0]) @ M.T + [0, 0, d["hop"]]
        posed[name] = (V, np.einsum("ij,vjk->vik", M, A), M, p)
    xs = np.concatenate([np.array([px(v) for v in V[::40]]) for V, *_ in posed.values()])
    lo, hi = xs.min(0), xs.max(0)
    f_ = AT - FRM
    right = np.cross(f_ / np.linalg.norm(f_), [0, 0, 1.0])
    right /= np.linalg.norm(right)
    shift = right * ((W - (lo[0] + hi[0])) / 2 / UNIT)
    print("pixels used", lo + [shift @ right * UNIT, 0], hi + [shift @ right * UNIT, 0], "of", W, H, flush=True)
    info = {"foot": px(shift), "tall": H, "hold": hold, "grip": {}, "aim": {}, "over": {}}
    st = None
    only = os.environ.get("ONLY")
    for name, d in todo.items():
        V, A, M, p = posed[name]
        m.face.update({k: p.get(k, v) for k, v in dict(look=(0, 0), blink=0, eyes="open", mouth="shut").items()})
        V2 = (V + shift).astype(np.float32)
        g = V2[near].mean(0)
        info["grip"][name] = px(g)
        a, b = px(g), px(g + RF.rotz(YAW) @ np.asarray(d["rod"], float))
        info["aim"][name] = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 1)
        info["over"][name] = bool(d["over"])
        f = f"{out}/{kind}-{name}.png"
        if os.environ.get("DRY") or os.path.exists(f) or (only and name not in only.split(",")):
            continue
        if st is None:
            st = Stage(m, res=(W, H), ss=SS, samples=14, fur=None, grain=(70, .22), shadow=False)
            st.camera(tuple(AT), tuple(FRM), W / UNIT)
        st.shot(V2, A.astype(np.float32), f)
        print(name, flush=True)
    json.dump(info, open(f"{out}/{kind}-fishing.json", "w"), indent=1)


main()
