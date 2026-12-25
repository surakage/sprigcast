"""seal_fish.py <kind> <out dir>: Pond Cast's angler pictures for Frostlet / Glaciseal, in the same shape as Hickory's
fish.py output (30 frames 360x380 seen from behind and a little left, no rod, plus <critter>-fishing.json). Run
fish_flip.py on the result afterwards.
A seal fishes lying on its belly at the water's edge with its chest propped up. Stand, back and throw: the rod is in
the left front flipper, held out to the side. Strike and pull: both front flippers clamp the rod (user rule 17:05Z),
body turned to the water, heaving its chest back."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seal as C
import seal_film as BF
from stage import Stage

kind, out = sys.argv[1], sys.argv[2]
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
SCALE = {"frostlet": 1.08, "glaciseal": .92}[kind]
L = 1  # its left side (+x): the rod side
tau = math.tau


def poses(m):
    out = {}

    def add(name, up, rod, over=False, yaw=0.0, head=(0, 0, 0), left=(0, 0, 0), right=(0, 0, 0), both=False, tail=(0, 0), hop=0.0, roll=0.0, **face):
        p = {"root": (0, 0, 0, yaw, -(.42 + .55 * up), roll), "chest": (yaw * .4, .10 + .30 * up, 0), "head": (head[0], head[1] - .30 - .35 * up, head[2]), "hips": (-yaw * .6, .30 + .40 * up), "tail": tail,
             "hf": {s: (.35, .1 + .3 * abs(tail[1])) for s in (-1, 1)}, "fl": {L: left, -L: right}, **face}
        out[name] = dict(p=p, rod=rod, over=over, both=both, hop=hop)
    hold = (.10, .95, -.15)  # the left flipper out to the side and up, the rod in it
    prop = (.20, -.12, 0)  # the other flipper planted on the ground, propping the chest
    for i in range(6):  # stand: breathing, the rod tip bobbing a little
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", .34 + .03 * b, (0, -.80, .60 + .03 * b), left=(hold[0], hold[1] + .04 * b, hold[2]), right=prop, head=(-.12, .04 + .02 * b, 0), tail=(.25 * b, .15 + .1 * b))
    for i in range(3):  # back: the flipper and rod go up and back, the chest lifts with them
        k = (i + 1) / 3
        add(f"back{i}", .34 + .22 * k, (0, .15 + .35 * k, .95), over=True, left=(hold[0] - .35 * k, hold[1] + .55 * k, hold[2] - .2 * k), right=prop, head=(-.18 * k, .10 * k, 0), tail=(-.3 * k, .3 * k))
    fw = [-.20, .45, .85, .70, .45, hold[0]]
    lu = [1.55, 1.20, .70, .80, .90, hold[1]]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):  # throw: the whip forward, the follow-through, back to holding
        k = i / 5
        whip = math.sin(min(1.0, k * 1.6) * math.pi)
        add(f"throw{i}", .56 - .22 * BF.ez(k) - .14 * whip, rd[i], over=i == 0, left=(fw[i], lu[i], hold[2]), right=prop, head=(-.08, .08 - .14 * whip, 0), tail=(.3 * whip, .35 * whip),
            mouth="open" if i in (1, 2) else "shut")
    YW = .40
    clamp = lambda hv: (1.05 - .15 * hv, .50 + .25 * hv, .35)  # both flippers brought together in front, the rod between them
    for i in range(2):  # strike: a sharp two-flippered lift to set the hook, the body turned towards the water
        add(f"strike{i}", .50 + .12 * i, (0, -.45 + .1 * i, .9), yaw=YW, left=clamp(.5 * i), right=clamp(.5 * i), both=True, head=(-.08, .10, 0), tail=(.3, .4))
    for i in range(8):  # pull: both flippers on the rod, belly braced on the ground, heaving its chest back
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", .46 + .22 * hv, (0, -.60 + .12 * hv, .80 + .08 * hv), yaw=YW, left=clamp(hv), right=clamp(hv), both=True,
            head=(-.08, .06 + .10 * hv, .04 * math.sin(a)), tail=(.35 * math.sin(a - .8), .2 + .3 * hv), eyes="shut" if hv > .7 else "open", mouth="open" if hv > .4 else "shut")
    for i in range(3):  # cheer: chest right up, both flippers flung out
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", .45 + .22 * k, (0, -.10, 1.0), left=(.15, 1.25 * k, -.2), right=(.15, 1.25 * k, -.2), head=(-.30, .10, 0), tail=(.3 * (i - 1), .5 * k),
            eyes="happy", mouth="open", hop=(.0, .09, .03)[i])
    for i in range(2):  # droop: it got away
        add(f"droop{i}", .10 - .05 * i, (0, -.95, .22), left=(.25, .15, 0), right=prop, head=(-.05, -.22 - .08 * i, 0), tail=(0, 0), eyes="half")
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
    ctr = np.array([0, m.TC[1] * .5, 0])  # the ground point under its chest
    feet = {s: np.nonzero(np.linalg.norm(m.V - m.fl[s][2], axis=1) < .10)[0] for s in (-1, 1)}
    st = None
    info = {"foot": px((0, 0, 0)), "tall": H, "hold": "left front flipper, out to its side; both front flippers for strike and pull", "grip": {}, "aim": {}, "over": {}}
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
            st = Stage(m, res=(W, H), ss=SS, samples=14, fur=m.K["fur"], grain=(70, .22), shadow=False)
            st.camera(tuple(AT), tuple(FRM), W / UNIT)
        st.shot(V2, np.einsum("ij,vjk->vik", M, A).astype(np.float32), f)
        print(name, flush=True)
    json.dump(info, open(f"{out}/{kind}-fishing.json", "w"), indent=1)


main()
