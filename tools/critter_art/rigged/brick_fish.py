"""brick_fish.py <kind> <out dir>: Pond Cast's angler pictures for Brickling / Chimnipede, in the same shape as Hickory's
fish.py output (30 frames 360x380 seen from behind and a little left, no rod, plus <critter>-fishing.json with the
grip point, rod angle and over flag per frame). Run Hickory's fish_flip.py on the result afterwards.
They fish reared up on their back bricks. Stand, back and throw: the rod is in the left front leg, held out to the
side. Strike and pull: both front legs clamp the rod (user rule 17:05Z), body turned to the water, heaving back."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brick as C
import brick_film as BF
from stage import Stage

kind, out = sys.argv[1], sys.argv[2]
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
SCALE = {"brickling": 1.32, "chimnipede": .76}[kind]
L = 1  # its left side (+x): the rod side
tau = math.tau


def poses(m):
    S, long = m.n, m.K["long"]
    out = {}

    def add(name, up, rod, over=False, yaw=0.0, lean=0.0, head=(0, 0, 0), left=(0, 0, 0), right=(0, .15, 0), both=False, tail=0.0, gap=0.0, z=0.0, hop=0.0, **face):
        p1, sg = BF.rear(m, up)
        c = .30 if long else .40  # the bricks behind curl round to its right, clear of the rod
        p = {"root": (0, 0, z, yaw, p1 - lean, 0), "segs": [(yaw * max(0, 1 - j / 2) + c * j + .10 * tail * j / (S - 1), sg[j - 1] - lean * max(0, 1 - j / (3 if long else 1.5)), 0) for j in range(1, S)],
             "gap": [gap] * (S - 1), "head": (yaw + head[0], p1 * .30 - lean * .5 + head[1], head[2]), "legs": BF.stand(m), "ant": face.pop("ant", (0, .3)), **face}
        p["legs"][(0, L)] = left
        p["legs"][(0, -L)] = right
        if long:
            p["legs"][(1, L)] = (0, .25 * up, .2 * up)
            p["legs"][(1, -L)] = (0, .25 * up, .2 * up)
        out[name] = dict(p=p, rod=rod, over=over, both=both, hop=hop)
    hold = (-.25, 1.25, -.5 if long else 0)  # the left front leg out to the side, the rod in it
    for i in range(6):  # stand: breathing, the rod tip bobbing a little
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", .55 + .02 * b, (0, -.80, .60 + .03 * b), left=(hold[0], hold[1] + .03 * b, hold[2]), head=(-.10, .02 * b, 0), tail=b, ant=(.2 * b, .3), smoke=i / 6)
    for i in range(3):  # back: the rod goes up and back, the whole front leans back with it
        k = (i + 1) / 3
        add(f"back{i}", .55 + .30 * k, (0, .15 + .35 * k, .95), over=True, lean=.12 * k, left=(hold[0] + .45 * k, hold[1] + .55 * k, hold[2]), right=(0, .15 + .5 * k, 0), head=(-.16 * k, -.06 * k, 0), tail=-k, ant=(0, .3 + .6 * k))
    sw = [.20, -.45, -.75, -.60, -.40, hold[0]]
    lf = [1.80, 1.45, 1.05, 1.12, 1.20, hold[1]]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):  # throw: the whip forward, the follow-through, back to holding
        k = i / 5
        whip = math.sin(min(1.0, k * 1.6) * math.pi)
        add(f"throw{i}", .85 - .30 * BF.ez(k) - .12 * whip, rd[i], over=i == 0, lean=.12 * (1 - k) - .10 * whip, left=(sw[i], lf[i], hold[2]), right=(0, .65 * (1 - k) + .15, 0),
            head=(-.08, .10 * whip, 0), tail=whip, ant=(0, .9 - 1.4 * whip), mouth="open" if i in (1, 2) else "shut")
    YW = .45
    clamp = lambda hv: (-.80 + .25 * hv, .62, -.6 if long else 0)  # both front legs reach forward and in, the rod between the feet
    for i in range(2):  # strike: a sharp two-legged lift to set the hook, the body turned towards the water
        add(f"strike{i}", .80 + .12 * i, (0, -.45 + .1 * i, .9), yaw=YW, lean=.05 + .06 * i, left=clamp(.4 * i), right=clamp(.4 * i), both=True, head=(-.08, -.08, 0), tail=.6, ant=(0, 1.0))
    for i in range(8):  # pull: both front legs on the rod, braced on its back bricks and heaving with its whole body
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", .72 + .16 * hv, (0, -.60 + .12 * hv, .80 + .08 * hv), yaw=YW, lean=.10 + .18 * hv, left=clamp(hv), right=clamp(hv), both=True, gap=-.03 * hv,
            head=(-.08, -.04 - .06 * hv, .03 * math.sin(a)), tail=math.sin(a - .8), ant=(0, .4 - 1.2 * hv), eyes="shut" if hv > .7 else "open", mouth="open" if hv > .4 else "shut")
    for i in range(3):  # cheer: right up, both front legs flung out
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", .75 + .25 * k, (0, -.10, 1.0), left=(-.1, 1.75 * k + .2, hold[2]), right=(-.1, 1.75 * k + .2, hold[2]), head=(-.30, -.06, 0), tail=(i - 1), ant=(0, 1.0),
            eyes="happy", mouth="open", hop=(.0, .09, .03)[i])
    for i in range(2):  # droop: it got away
        add(f"droop{i}", .22 - .06 * i, (0, -.95, .22), left=(-.1, .55, 0), head=(-.05, .22 + .08 * i, 0), tail=0, ant=(0, -1.2), eyes="half")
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
    m = C.build(kind, cache=os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{kind}.npz"))
    M = (BF.rotz(YAW) * SCALE).astype(np.float64)
    ctr = np.array([0, m.joints[0][1], 0])  # it stands on the bricks behind the first: that joint is its "feet" point
    feet = {s: np.nonzero(np.linalg.norm(m.V - m.legs[(0, s)][2], axis=1) < .075)[0] for s in (-1, 1)}
    st = None
    info = {"foot": px((0, 0, 0)), "tall": H, "hold": "left front leg, out to its side; both front legs for strike and pull", "grip": {}, "aim": {}, "over": {}}
    only = os.environ.get("ONLY")
    todo = poses(m)
    posed = {name: C.pose(m, d["p"]) for name, d in todo.items()}
    # one fixed sideways shift for the whole set, so the widest frame sits in the middle of the picture
    xs = np.concatenate([np.array([px(v) for v in ((V - ctr) @ M.T)[::40]]) for V, _A in posed.values()])
    lo, hi = xs.min(0), xs.max(0)
    f_ = AT - FRM
    right = np.cross(f_ / np.linalg.norm(f_), [0, 0, 1.0])
    right /= np.linalg.norm(right)
    shift = right * ((W - (lo[0] + hi[0])) / 2 / UNIT)
    info["foot"] = px(shift)
    print("pixels used", lo + [shift @ right * UNIT, 0], hi + [shift @ right * UNIT, 0], "of", W, H, flush=True)
    for name, d in todo.items():
        V, A = posed[name]
        m.face.update({k: d["p"].get(k, v) for k, v in dict(look=(0, 0), blink=0, eyes="open", mouth="shut").items()})
        V2 = ((V - ctr) @ M.T + shift + [0, 0, d['hop']]).astype(np.float32)
        g = V2[np.concatenate([feet[1], feet[-1]])].mean(0) if d["both"] else V2[feet[L]].mean(0)
        info["grip"][name] = px(g)
        a, b = px(g), px(g + M @ np.asarray(d["rod"], float))
        info["aim"][name] = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 1)
        info["over"][name] = bool(d["over"])
        f = f"{out}/{kind}-{name}.png"
        if os.environ.get("DRY") or os.path.exists(f) or (only and name not in only.split(",")):
            continue
        if st is None:
            st = Stage(m, res=(W, H), ss=SS, samples=14, fur=None, grain=(110, .5), shadow=False)
            st.camera(tuple(AT), tuple(FRM), W / UNIT)
        st.shot(V2, np.einsum("ij,vjk->vik", M, A).astype(np.float32), f)
        print(name, flush=True)
    json.dump(info, open(f"{out}/{kind}-fishing.json", "w"), indent=1)


main()
