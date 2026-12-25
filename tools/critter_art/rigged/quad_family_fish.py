"""quad_fish.py <kind> <out dir>: Pond Cast's angler pictures for the four-legged critters of quad.py (Kelpup, Kelphound),
in the same shape as Hickory's fish.py output (30 frames 360x380 seen from behind and a little left, no rod, plus
<critter>-fishing.json). Run fish_flip.py on the result afterwards.
A dog fishes sitting down with the rod in its mouth, head turned to its left so the rod clears its body. Back and
throw are a toss of the head. Strike and pull: it rears back on its haunches and both front paws come up onto the rod
beside its jaws (user rule 17:05Z), heaving with its whole body."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib
C = importlib.import_module(os.environ.get("QUAD", "quad"))  # misthare, goat...
import quad_film as BF
from stage import Stage

kind, out = sys.argv[1], sys.argv[2]
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
SCALE = float(os.environ.get("FSCALE") or 0) or {"kelpup": 1.15, "kelphound": .85, "mistling": .94, "foghare": .78, "cragkid": 1.12, "summitgoat": .80}.get(kind) or C.KINDS[kind]["scale"] * .94  # the drawn size: the family grows
PAWS = os.environ.get("HOLD") == "paws"  # sat up on its haunches, the rod held in both front paws (hares)
L = 1  # its left side (+x): the rod side
tau = math.tau
TURN = float(os.environ.get("TURN", ".85"))  # the head turned to its left


def poses(m):
    out = {}
    big = 1 + m.K["up"] * 1.6

    def add(name, sitk, rod, over=False, yaw=0.0, neck=(0, 0, 0), head=(0, 0, 0), paws=0.0, tail=(0, 0), hop=0.0, jaw=.30, ears=(0, 0), **face):
        at = None
        if PAWS:  # where the paws hold the rod, from the chest: lifted for the swing back, low for the droop, hugged in to pull
            pre = name.rstrip("0123456789")
            k = int(name[len(pre):])
            at = {"stand": (0, 0, 0), "back": (0, .05 * (k + 1), .09 * (k + 1)), "throw": [(0, .10, .22), (0, -.08, .02), (0, -.12, -.10), (0, -.10, -.06), (0, -.05, -.02), (0, 0, 0)][min(k, 5)],
                  "strike": (0, .06, .10), "pull": (0, .05 + .03 * paws, .06 + .06 * (paws - .75) * 4), "cheer": (0, 0, .16), "droop": (0, -.04, -.14)}[pre]
            paws, jaw, turn = max(paws, .75), (.45 if pre == "cheer" else .0), .35
            neck, head = (neck[0] * .5, neck[1] * .5, neck[2]), (head[0] * .5, head[1] * .5, head[2])
        else:
            turn = TURN
        th = .50 * sitk + .35 * paws
        p = {"root": (0, *BF.sit(m, th)[1:3], yaw, -th, 0), "feet": {("h", s): (s * .05, -.10 * sitk * big, 0, 0) for s in (-1, 1)},
             "neck": (turn * .45 + neck[0], -.20 * sitk - .25 * paws + neck[1], neck[2]), "head": (turn * .55 + head[0], -.22 * sitk - .15 * paws + head[1], head[2]),
             "jaw": jaw, "tail": tail, "ears": {s: ears for s in (-1, 1)}, **face}
        if paws > 0:  # both front paws come up onto the rod
            p["free"] = [("f", s) for s in (-1, 1)]
            p["feet"].update({("f", s): (s * .02 + .10 * paws, -.22 * paws, .30 * paws * big, -.9 * paws) for s in (-1, 1)})
        out[name] = dict(p=p, rod=rod, over=over, both=paws > 0, hop=hop, at=at)
    for i in range(6):  # stand: sat, the rod in its mouth, tail sweeping
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", 1, (0, -.80, .60 + .03 * b), head=(0, .03 * b, 0), tail=(.5 * b, .1))
    for i in range(3):  # back: the head tossed up and back
        k = (i + 1) / 3
        add(f"back{i}", 1, (0, .15 + .35 * k, .95), over=True, neck=(-.25 * k, .30 * k, 0), head=(-.20 * k, .45 * k, 0), tail=(-.4 * k, .3 * k), ears=(.3 * k, -.3 * k))
    nk = [.30, -.25, -.45, -.30, -.15, 0]
    hd = [.45, -.30, -.50, -.30, -.12, 0]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):  # throw: the head whips forward and down, then comes back up
        whip = math.sin(min(1.0, i / 5 * 1.6) * math.pi)
        add(f"throw{i}", 1, rd[i], over=i == 0, neck=(.15 * whip, nk[i], 0), head=(.10 * whip, hd[i], 0), tail=(.4 * whip, .3 * whip), ears=(.4 * whip, .4 * whip))
    for i in range(2):  # strike: a sharp jerk back, both front paws up on the rod
        add(f"strike{i}", 1, (0, -.45 + .1 * i, .9), yaw=.25, paws=.7 + .3 * i, neck=(0, .12, 0), head=(0, .15, 0), tail=(.3, .4), jaw=.22, ears=(.3, .3))
    for i in range(8):  # pull: rocking back on its haunches, paws on the rod, heaving
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", 1, (0, -.60 + .12 * hv, .80 + .08 * hv), yaw=.25, paws=.75 + .25 * hv, neck=(0, .08 + .14 * hv, .05 * math.sin(a)), head=(0, .08 + .14 * hv, .08 * math.sin(a)),
            tail=(.5 * math.sin(a - .8), .2 + .3 * hv), jaw=.22, ears=(.2 + .2 * hv, .3 * hv), eyes="shut" if hv > .7 else "open")
    for i in range(3):  # cheer: up on its hind legs, paws out, tail going
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", 1, (0, -.10, 1.0), paws=.9 * k, neck=(-.2, .15, 0), head=(-.25, .18, 0), tail=(.6 * (i - 1), .5 * k), eyes="happy", jaw=.45, hop=(.0, .09, .03)[i], ears=(.4 * k, 0))
    for i in range(2):  # droop: it got away
        dk = .6 if m.K.get("wings") else 1.0  # a long neck swings far: the dragon droops less, or its horns leave the picture
        add(f"droop{i}", .8, (0, -.95, .22), neck=(0, (-.30 - .08 * i) * dk, 0), head=(0, (-.25 - .08 * i) * dk, 0), tail=(0, -.8 if dk == 1 else .1), eyes="half", jaw=.12, ears=(0, .3))  # (a long tail hung low would lift the whole body off the dock)
    if m.K.get("wings") and os.environ.get("FLYFISH"):  # legs and wings: it stands to fish (flies only when it runs)
        for j, (name, d) in enumerate(out.items()):
            p = d["p"]
            beat = math.sin(j * tau / 4 + .6)
            keep = dict(p.get("feet", {})) if d["both"] else {}
            p["free"] = list(BF.LEGS)
            p["feet"] = {(g, s): keep.get((g, s), (s * .01, .04, .07, .5)) if g == "f" else (s * .01, -.02, .06, -.3) for g, s in BF.LEGS}
            x, y, z, yw, pt, rl = p["root"]
            p["root"] = (x, 0, 0, yw, pt * .45, rl)
            p["wings"] = {s: (.28 + .55 * beat, 0) for s in (-1, 1)}
            d["hop"] += .30 + .03 * beat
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
    M = (BF.rotz(YAW) * SCALE).astype(np.float64)
    ctr = np.array([0, m.CC[1], 0])  # the ground point under its chest
    st = None
    info = {"foot": px((0, 0, 0)), "tall": H, "hold": "both front paws, sat up on its haunches" if PAWS else "mouth, head turned to its left; both front paws on the rod as well for strike and pull", "grip": {}, "aim": {}, "over": {}}
    only = os.environ.get("ONLY")
    todo = poses(m)
    posed = {}
    for name, d in todo.items():
        posed[name] = C.pose(m, d["p"])
        if d["at"] is not None:  # both front paws hold the rod out in front of the chest, on its left
            Rc, tc = m.G["chest"]
            rod = np.asarray(d["rod"], float) / np.linalg.norm(d["rod"])
            d["hold"] = Rc @ (m.CC + np.array([.13, -.30, .02]) + np.asarray(d["at"], float) * (1 + m.K["up"])) + tc
            d["p"]["paw_at"] = {("f", s): d["hold"] + rod * .045 * s for s in (-1, 1)}
            posed[name] = C.pose(m, d["p"])
            Sh = [m.G[f"fl{s}"][0] @ m.legs[("f", s)][2] + m.G[f"fl{s}"][1] for s in (-1, 1)]  # where the paws really got to
            d["hold"] = (Sh[0] + Sh[1]) / 2
        elif d["both"] and name[:5] != "cheer":  # both front paws close on the rod just under its jaws
            Rh, th_ = m.G["head"]
            rod = np.asarray(d["rod"], float) / np.linalg.norm(d["rod"])
            side = np.cross(rod, [0, 0, 1.0])
            d["p"]["paw_at"] = {("f", s): Rh @ m.mouth_at + th_ - rod * (.10 + .05 * s) + side * .02 * s for s in (-1, 1)}
            posed[name] = C.pose(m, d["p"])
        d["G"], d["dz"] = dict(m.G), m.dz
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
        Rh, th_ = d["G"]["head"]
        g = (Rh @ m.mouth_at + th_ + [0, 0, d["dz"]] - ctr) @ M.T + shift + [0, 0, d["hop"]]
        if d.get("hold") is not None:
            g = (d["hold"] + [0, 0, d["dz"]] - ctr) @ M.T + shift + [0, 0, d["hop"]]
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
