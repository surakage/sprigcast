"""frogfish.py <kind> <out dir>: Pond Cast's angler pictures for Glowpole, Lumipad and Lanterntoad, in the same shape as
fish.py's (30 frames 360x380 seen from behind and a little left, no rod, plus <critter>-fishing.json with the grip
point, rod angle and over flag per frame). Run fish_flip.py on the result afterwards.
The frogs fish sitting. Stand, back and throw: the rod is in the left hand, held out to the side. Strike and pull:
both hands on the rod, body turned to the water and leaning back into the heave. Glowpole has no arms: it holds the
rod in the tip of its tail, curled up and round to its side."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import frogfilm as FF
from frogfilm import K, RESTV, UP, rotz, ez, cl
from gstage import GlowStage

kind, out = sys.argv[1], sys.argv[2]
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
TALL = {"glowpole": .98, "lumipad": 1.22, "lanterntoad": 1.34}[kind]  # how tall it sits in the picture, in units
tau = math.tau
mixv = lambda a, b, w: tuple(np.array(a, float) * (1 - w) + np.array(b, float) * w)


def frog_poses():
    out = {}
    HOLD = (.46, -.10, -.03)  # the left hand out to its side, the rod in it

    def add(name, rod, over=False, both=False, lift=0.0, face=None, **kw):
        kw.setdefault("hpL", 0)
        kw.setdefault("thL", .25)
        kw.setdefault("aL", HOLD)
        out[name] = dict(k=K(**kw), face={"eyes": "open", "mouth": "shut", "look": (0, 0), "blink": 0, **(face or {})}, rod=rod, over=over, both=both, lift=lift)
    for i in range(6):  # stand: breathing, a soft croak, the rod tip bobbing a little
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", (0, -.80, .60 + .03 * b), aL=(HOLD[0], HOLD[1], HOLD[2] + .012 * b), hz=.006 * b, sw=1 + .18 * max(0, b), gl=.9 + .5 * max(0, b), turn=-.10)
    for i in range(3):  # back: the rod goes up and back, the body leans back with it
        k = (i + 1) / 3
        add(f"back{i}", (0, .15 + .35 * k, .95), over=True, aL=mixv(HOLD, (.44, .10, .26), k), thL=.25 + 1.0 * k, lean=-.14 * k, roll=.08 * k, nod=-.08 * k, turn=-.16 * k, sw=1 + .2 * k)
    fw = [(.44, .08, .28), (.42, -.20, .20), (.40, -.32, .02), (.42, -.26, -.02), (.45, -.16, -.03), HOLD]
    th = [1.2, .7, .1, .15, .2, .25]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):  # throw: the whip forward, the follow-through, back to holding
        k = i / 5
        whip = math.sin(min(1.0, k * 1.6) * math.pi)
        add(f"throw{i}", rd[i], over=i == 0, aL=fw[i], thL=th[i], lean=-.12 * (1 - k) + .18 * whip, hy=-.03 * whip, nod=.06 * whip, turn=-.08, sw=1 + .15 * whip, gl=1 + .5 * whip,
            face={"mouth": "open" if i in (1, 2) else "shut"})
    YW = .45
    for i in range(2):  # strike: a sharp two-handed lift to set the hook, the body turned towards the water
        add(f"strike{i}", (0, -.45 + .1 * i, .9), both=True, yaw=YW, aL=(-.13, -.34, .10 + .10 * i), aR=(-.19, -.30, .02 + .10 * i), hpR=0, thL=.7, thR=.7, lean=-.16 - .06 * i, hz=.03 * i,
            nod=-.10, sw=1.25, gl=1.5)
    for i in range(8):  # pull: both hands on the rod, braced on its hind legs and leaning back, heaving with its whole body
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (0, -.60 + .12 * hv, .80 + .08 * hv), both=True, yaw=YW, aL=(-.13, -.36 + .08 * hv, .04 + .10 * hv), aR=(-.19, -.32 + .08 * hv, -.04 + .10 * hv), hpR=0, thL=.6, thR=.6,
            lean=-.12 - .20 * hv, hy=.05 * hv, hz=.02 * hv, nod=-.04 - .06 * hv, tilt=.03 * math.sin(a), sw=1.2 + .35 * hv, gl=1.2 + .6 * hv, sx=1 + .03 * hv,
            face={"eyes": "shut" if hv > .7 else "open", "mouth": "open" if hv > .4 else "shut"})
    for i in range(3):  # cheer: both hands flung up and out, a little hop
        k = (.6, 1, .85)[i]
        h_ = mixv(RESTV, UP, k)
        add(f"cheer{i}", (0, -.10, 1.0), aL=h_, aR=h_, hpR=0, thL=1.57 * k, thR=1.57 * k, hz=.05 * k, fth=.4 * k, turn=-.30, sw=1.3, gl=2.0, lift=(.0, .10, .03)[i],
            face={"eyes": "happy", "mouth": "open"})
    for i in range(2):  # droop: it got away
        add(f"droop{i}", (0, -.95, .22), aL=(.38, -.16, -.26 - .03 * i), thL=-.2, lean=.08 + .04 * i, hz=-.03 - .01 * i, nod=.22 + .06 * i, sw=.85, gl=.45, face={"eyes": "half"})
    return out


def tad_poses():
    out = {}

    def add(name, rod, lift_t, over=False, sway=.0, ph=0.0, lean=0.0, yaw=0.0, lift=0.0, sx=1.0, sz=1.0, hy=0.0, **face):
        p = dict(eyes="open", mouth="shut", look=(0, 0), glow=1.0, legs={})
        p.update(face)
        p["hips"], p["roll"], p["tail"] = (0, hy, 0, yaw, lean), 0.0, (sway, ph, lift_t * .6, -1.2)  # the tail is curled round to its rod side, the rod in its tip
        out[name] = dict(p=p, rod=rod, over=over, lift=lift, sc=(sx, sz))
    for i in range(6):  # stand: the tail curled up over its back with the rod in its curl, bobbing
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", (0, -.80, .60 + .03 * b), 1.40 + .04 * b, sway=.10, ph=i / 6 * tau, sz=1 + .015 * b, glow=.9 + .5 * max(0, b))
    for i in range(3):  # back: the tail swings up and back
        k = (i + 1) / 3
        add(f"back{i}", (0, .15 + .35 * k, .95), 1.40 - .70 * k, over=True, lean=-.14 * k, glow=1.2)
    lt = [.75, 1.40, 1.90, 1.75, 1.55, 1.40]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):  # throw: the tail whips forward over its head, and settles
        k = i / 5
        whip = math.sin(min(1.0, k * 1.6) * math.pi)
        add(f"throw{i}", rd[i], lt[i], over=i == 0, lean=-.12 * (1 - k) + .20 * whip, sz=1 - .05 * whip, sx=1 + .03 * whip, mouth="open" if i in (1, 2) else "shut", glow=1 + .6 * whip)
    for i in range(2):  # strike: it rocks back hard, the tail hauling up
        add(f"strike{i}", (0, -.45 + .1 * i, .9), 1.25 - .20 * i, yaw=0.0, lean=-.20 - .10 * i, hy=.04 * i, glow=1.6, legs={1: -.5, -1: -.5})
    for i in range(8):  # pull: braced on its belly, heaving back with its whole body
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (0, -.60 + .12 * hv, .80 + .08 * hv), 1.30 - .30 * hv, yaw=0.0, lean=-.12 - .24 * hv, hy=.05 * hv, sz=1 - .04 * hv, sx=1 + .04 * hv, glow=1.2 + .7 * hv,
            eyes="shut" if hv > .7 else "open", mouth="open" if hv > .4 else "shut", legs={1: -.6 * hv, -1: -.6 * hv})
    for i in range(3):  # cheer: a hop, the tail waving high
        k = (.6, 1, .85)[i]
        add(f"cheer{i}", (0, -.10, 1.0), 1.10, sway=.5, ph=i * 2.0, lift=(.0, .16, .05)[i], sz=.92 + .14 * k, sx=1.05 - .07 * k, glow=2.0, eyes="happy", mouth="open")
    for i in range(2):  # droop: it got away
        add(f"droop{i}", (0, -.95, .22), .50 - .10 * i, lean=.08 + .04 * i, sz=.95, sx=1.03, glow=.4, eyes="half")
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
    here = os.path.dirname(os.path.abspath(__file__))
    posed = {}
    if kind == "glowpole":
        import tadpole as R
        m = R.build(cache=f"{here}/glowpole.npz")
        grips = {False: np.nonzero(np.linalg.norm(m.V - np.array([0, 1.30, .27]), axis=1) < .09)[0]}
        hold = "the tip of its tail, curled round to its side"
        for name, d in tad_poses().items():
            V, A = R.pose(m, d["p"])
            posed[name] = (V, A, np.diag([d["sc"][0], d["sc"][0], d["sc"][1]]), d, d["p"])
    else:
        import frog as R
        m = R.build(kind, cache=f"{here}/{kind}.npz")
        k_ = m.L["size"]
        palm = {s: np.nonzero(np.linalg.norm(m.V - (m.arms[s]["Wr"] + np.array([0, -.05, 0]) * k_), axis=1) < .085 * k_)[0] for s in (-1, 1)}
        grips = {False: palm[1], True: np.concatenate([palm[1], palm[-1]])}
        hold = "left hand, out to its side; both hands for strike and pull"
        for name, d in frog_poses().items():
            FF.N[name] = 1
            FF.move = lambda a, i, d=d: (d["k"], d["face"], 0.0)
            p, M0, _ = FF.frame(m, name, 0)
            V, A = R.pose(m, p)
            posed[name] = (V, A, np.diag([float(d["k"]["sx"]), float(d["k"]["sx"]), float(d["k"]["sz"])]), d, p)
    Mz = rotz(YAW) * (TALL / m.tall)
    st = None
    info = {"foot": px((0, 0, 0)), "tall": H, "hold": hold, "grip": {}, "aim": {}, "over": {}}
    only = os.environ.get("ONLY")
    f_ = (AT - FRM) / np.linalg.norm(AT - FRM)
    right = np.cross(f_, [0, 0, 1.0])
    right /= np.linalg.norm(right)

    def place(name):
        V, A, S_, d, p = posed[name]
        M = Mz @ S_
        V2 = V @ M.T
        V2[:, 2] += d["lift"] - float(V2[:, 2].min())
        return V2, M
    # one fixed sideways shift for the whole set, so the widest frame sits in the middle of the picture
    xs = np.concatenate([np.array([px(v) for v in place(n)[0][::25]]) for n in posed])
    lo, hi = xs.min(0), xs.max(0)
    shift = right * ((W - (lo[0] + hi[0])) / 2 / UNIT)
    info["foot"] = px(shift)
    print("pixels used", lo + [shift @ right * UNIT, 0], hi + [shift @ right * UNIT, 0], "of", W, H, "foot", info["foot"], flush=True)
    for name, (V, A, S_, d, p) in posed.items():
        V2, M = place(name)
        V2 = V2 + shift
        g = V2[grips[bool(d.get("both"))]].mean(0)
        info["grip"][name] = px(g)
        a, b = px(g), px(g + Mz @ np.asarray(d["rod"], float))
        info["aim"][name] = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 1)
        info["over"][name] = bool(d["over"])
        f = f"{out}/{kind}-{name}.png"
        if os.environ.get("DRY") or os.path.exists(f) or (only and name not in only.split(",")):
            continue
        if st is None:
            st = GlowStage(m, res=(W, H), ss=SS, samples=14, fur=None, grain=(26, .16), shadow=False)
            st.camera(tuple(AT), tuple(FRM), W / UNIT)
        R.pose(m, p)  # (sets its face and glow again)
        st.shot(V2.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32), f, bg=os.environ.get("BG") or None)
        print(name, flush=True)
    json.dump(info, open(f"{out}/{kind}-fishing.json", "w"), indent=1)


main()
