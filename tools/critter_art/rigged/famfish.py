"""famfish.py <kind> <out dir>: Pond Cast's angler pictures for any critter on the owl's bones (RIG=owl, bat, bird or
ghost; FLOAT=<units> holds a floater that far over the dock), in the same shape as
fish.py's (30 frames 360x380 seen from behind and a little left, no rod, plus <critter>-fishing.json with the grip
point, rod angle and over flag per frame). Run fish_flip.py on the result afterwards.
An owl has no hands: it holds the rod in the bend of its left wing, flight feathers folded round it, out to its side.
Strike and pull: both wings clamp the rod in front of its chest, body turned to the water and leaning back."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import owlfilm as OF
R = __import__(os.environ.get("RIG", "owl"))
OF.R, OF.HOVER = R, 0
FLOAT = float(os.environ.get("FLOAT", 0))
from owlfilm import K, rotz, W_UP, W_OUT, W_REST, mixw
from stage import Stage

kind, out = sys.argv[1], sys.argv[2]
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
TALL = {"hootlet": 1.45, "moonhoot": 1.75, "eclipsowl": 1.50, "dozebat": 1.26, "lullaflap": 1.42, "dreamwing": 1.52, "echick": 1.20, "chorusparrow": 1.40, "harmonicrane": 1.98,
        "sheetling": 1.30, "quiltghost": 1.32, "hearthaunt": 1.78}[kind]  # how tall it stands in the picture, in units
OF.APP_TALL[kind] = TALL
tau = math.tau
mixv = lambda a, b, w: tuple(np.array(a, float) * (1 - w) + np.array(b, float) * w)
FWD, INW = (.15, -.95, -.25), (-.9, -.1, .3)  # holding: feathers folded forward round the rod, inner face to the rod
HOLD = (.34, -.14, -.10)


def poses():
    out = {}

    def add(name, rod, over=False, both=False, lift=0.0, face=None, **kw):
        kw.setdefault("aL", HOLD)
        kw.setdefault("tL", FWD)
        kw.setdefault("nL", INW)
        out[name] = dict(k=K(**kw), face={"eyes": "open", "look": (0, 0), "blink": 0, **(face or {})}, rod=rod, over=over, both=both, lift=lift)
    for i in range(6):  # stand: breathing, the rod tip bobbing a little, its head turned a touch to the float
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", (0, -.80, .60 + .03 * b), aL=(HOLD[0], HOLD[1], HOLD[2] + .012 * b), hz=.006 * b, sz=1 + .012 * b, turn=-.12, tuft=.15 * b)
    for i in range(3):  # back: the wing swings the rod up and back, the body leans back with it
        k = (i + 1) / 3
        add(f"back{i}", (0, .15 + .35 * k, .95), over=True, aL=mixv(HOLD, (.36, .08, .26), k), tL=mixv(FWD, (.2, .1, .97), k), nL=mixv(INW, (-.9, -.3, 0), k), lean=-.12 * k, roll=.06 * k,
            turn=-.18 * k, tuft=.4 * k)
    fw = [(.36, .06, .28), (.36, -.18, .20), (.34, -.30, .00), (.34, -.24, -.06), (.34, -.18, -.09), HOLD]
    tt = [(.2, .1, .97), (.15, -.6, .75), (.15, -.97, .1), (.15, -.97, -.1), FWD, FWD]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):  # throw: the whip forward, the follow-through, back to holding
        k = i / 5
        whip = math.sin(min(1.0, k * 1.6) * math.pi)
        add(f"throw{i}", rd[i], over=i == 0, aL=fw[i], tL=tt[i], lean=-.10 * (1 - k) + .16 * whip, hy=-.03 * whip, turn=-.08, jaw=.7 if i in (1, 2) else 0, tuft=.3 * whip)
    YW = .45
    CL, TC, NC = (.06, -.30, -.02), (-.35, -.9, .2), (-.3, .2, .93)  # a wing clamped on the rod in front of the chest
    for i in range(2):  # strike: a sharp two-winged lift to set the hook, the body turned towards the water
        add(f"strike{i}", (0, -.45 + .1 * i, .9), both=True, yaw=YW, aL=(CL[0], CL[1], CL[2] + .08 + .08 * i), aR=(CL[0], CL[1] + .03, CL[2] + .02 + .08 * i), tL=TC, tR=TC, nL=NC, nR=NC,
            lean=-.14 - .06 * i, hz=.02 * i, tuft=.8, jaw=.5)
    for i in range(8):  # pull: both wings on the rod, feet braced, leaning back and heaving with its whole body
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (0, -.60 + .12 * hv, .80 + .08 * hv), both=True, yaw=YW, aL=(CL[0], CL[1] + .07 * hv, CL[2] + .04 + .08 * hv), aR=(CL[0], CL[1] + .03 + .07 * hv, CL[2] - .03 + .08 * hv),
            tL=TC, tR=TC, nL=NC, nR=NC, lean=-.10 - .18 * hv, hy=.05 * hv, hz=-.01 * hv, tilt=.03 * math.sin(a), tuft=.3 + .5 * hv, jaw=.7 * hv, sx=1 + .02 * hv,
            fL=(0, -.03, 0), fR=(0, -.03, 0), face={"eyes": "shut" if hv > .7 else "open"})
    for i in range(3):  # cheer: both wings flung up, a little hop
        k = (.6, 1, .85)[i]
        w = mixw(W_REST, W_UP, k)
        add(f"cheer{i}", (0, -.10, 1.0), aL=w[0], tL=w[1], nL=w[2], aR=w[0], tR=w[1], nR=w[2], hz=.02 * k, turn=-.30, tuft=.6, jaw=.8, lift=(.0, .10, .03)[i], cL=1, cR=1, thL=.5 * k, thR=.5 * k,
            face={"eyes": "happy"})
    for i in range(2):  # droop: it got away
        add(f"droop{i}", (0, -.95, .22), aL=(.26, -.10, -.34 - .02 * i), tL=(.1, -.6, -.8), lean=.08 + .04 * i, hz=-.02 - .01 * i, nod=.22 + .06 * i, tuft=-.7, face={"eyes": "half"})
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
    m = R.build(kind, cache=f"{here}/{kind}.npz")
    k_ = m.L["size"]
    wrist = {s: np.nonzero(np.linalg.norm(m.V - m.arms[s]["Wr"], axis=1) < .10 * k_)[0] for s in (-1, 1)}
    grips = {False: wrist[1], True: np.concatenate([wrist[1], wrist[-1]])}
    for name, d in poses().items():
        OF.N[name] = 1
        OF.move = lambda a, i, d=d: (d["k"], d["face"])
        p, M0, _ = OF.frame(m, name, 0)
        V, A = R.pose(m, p)
        posed[name] = (V, A, np.diag([float(d["k"]["sx"]), float(d["k"]["sx"]), float(d["k"]["sz"])]), d, p)
    Mz = rotz(YAW) * (TALL / m.tall)
    st = None
    info = {"foot": px((0, 0, 0)), "tall": H, "hold": "left wing, feathers folded round the rod; both wings for strike and pull", "grip": {}, "aim": {}, "over": {}}
    only = os.environ.get("ONLY")
    f_ = (AT - FRM) / np.linalg.norm(AT - FRM)
    right = np.cross(f_, [0, 0, 1.0])
    right /= np.linalg.norm(right)

    def place(name):
        V, A, S_, d, p = posed[name]
        M = Mz @ S_
        V2 = V @ M.T
        V2[:, 2] += d["lift"] + FLOAT - float(V2[:, 2].min())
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
            st = Stage(m, res=(W, H), ss=SS, samples=14, fur=None if os.environ.get("NOFUR") else R.FUR, grain=(60, .20), shadow=False)
            st.camera(tuple(AT), tuple(FRM), W / UNIT)
        R.pose(m, p)  # (sets its face again)
        st.shot(V2.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32), f, bg=os.environ.get("BG") or None)
        print(name, flush=True)
    json.dump(info, open(f"{out}/{kind}-fishing.json", "w"), indent=1)


main()
