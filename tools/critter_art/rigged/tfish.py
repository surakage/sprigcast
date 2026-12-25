"""tfish.py <kind> <out dir>: Pond Cast's angler pictures for Tamarind's own-rig critters (Grumbleweed, Auroray,
Lunatide, Sylvaroot), in the same shape as fish.py's: 30 pictures 360x380 seen from behind and a little left, no rod,
plus <kind>-fishing.json (grip point, rod angle and "over" per picture). Run fish_flip.py on the result afterwards.
Each holds the rod its own way: Grumbleweed in its left twig; Auroray in the left of the two fins at its brow, hovering
beside the dock; Lunatide in its left arm, floating; Sylvaroot in its mouth, head turned to its left, coiled.
DRY=1 only prints the fit; FSCALE overrides the size."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, "/tmp/tk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from brick_film import rotz, roty
from stage import Stage

kind, out = sys.argv[1], sys.argv[2]
W, H, UNIT, SS = 360, 380, 150, int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, 1.0]), np.array([0, -10, 2.1])
YAW = math.radians(212)
tau, pi = math.tau, math.pi
A3 = lambda *v: np.array(v, np.float64)


def frames():
    """The 30 pictures as plain numbers every rig can act out: b (breath -1..1), raise (rod arm up and back 0..1),
    whip (the throw's forward snap), heave (pulling 0..1), cheer, droop, yaw (turned to the water)."""
    F = {}

    def add(name, rod, over=False, **kw):
        F[name] = dict(dict(b=0.0, rise=0.0, whip=0.0, heave=0.0, cheer=0.0, droop=0.0, yaw=0.0, hop=0.0, sway=0.0, eyes="open", mouth="shut"), rod=rod, over=over, **kw)
    for i in range(6):
        b = math.sin(i / 6 * tau)
        add(f"stand{i}", (0, -.80, .60 + .03 * b), b=b)
    for i in range(3):
        k = (i + 1) / 3
        add(f"back{i}", (0, .15 + .35 * k, .95), over=True, rise=k)
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    for i in range(6):
        add(f"throw{i}", rd[i], over=i == 0, rise=(1, .45, 0, 0, 0, 0)[i], whip=math.sin(min(1.0, i / 5 * 1.6) * pi), mouth="open" if i in (1, 2) else "shut")
    for i in range(2):
        add(f"strike{i}", (0, -.45 + .1 * i, .9), heave=.6 + .4 * i, yaw=.25, mouth="open")
    for i in range(8):
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        add(f"pull{i}", (0, -.60 + .12 * hv, .80 + .08 * hv), heave=.35 + .65 * hv, yaw=.25, sway=math.sin(a), eyes="shut" if hv > .7 else "open")
    for i in range(3):
        add(f"cheer{i}", (0, -.10, 1.0), cheer=(.6, 1, .85)[i], hop=(.0, .09, .03)[i], sway=i - 1, eyes="happy", mouth="smile")
    for i in range(2):
        add(f"droop{i}", (0, -.95, .22), droop=.8 + .2 * i, eyes="shut")
    return F


def weed(m, S):
    import tweed as C
    hold = (.95, .30)
    fw = hold[0] - 2.1 * S["rise"] + .45 * S["whip"] + .1 * S["heave"] - .5 * S["droop"]
    outw = hold[1] + .5 * S["rise"] - .2 * S["droop"]
    arms = {1: (fw, outw), -1: (.95 * S["heave"] + .2 * S["cheer"], .25 * S["heave"] + 1.8 * S["cheer"])}
    if S["cheer"]:
        arms[1] = (.3, 1.8 * S["cheer"])
    p = {"root": (0, 0, 0, 0, .14 * S["rise"] - .22 * S["whip"] + .20 * S["heave"] - .12 * S["droop"], .05 * S["sway"]), "spin": .10 * S["b"] + .15 * S["sway"], "wob": .05 * S["b"],
         "arms": arms, "fork": {1: .3, -1: .3 * S["heave"]}, "eyes": S["eyes"], "mouth": S["mouth"]}
    X = dict(sy=1 + .015 * S["b"] - .05 * S["droop"] + .04 * S["cheer"], sx=1 - .008 * S["b"] + .03 * S["droop"])
    return C, p, X, lambda: m.G["fork1"][0] @ m.bones["fork1"][1] + m.G["fork1"][1], "left twig arm"


def ray(m, S):
    import tfloat as C
    p = {"root": (0, 0, 0, .35 + .1 * S["sway"] * S["heave"], -.55 * S["rise"] + .50 * S["whip"] - .38 * S["heave"] + .22 * S["droop"] - .15 * S["cheer"], .06 * S["sway"]),
         "beat": .30 * S["b"] + .4 * S["rise"] - .6 * S["whip"] - .65 * S["heave"] * (.6 + .4 * S["sway"]) + .9 * S["cheer"] - .7 * S["droop"], "wave": tau * (.25 * S["b"] + .5 * S["sway"]), "amp": .18,
         "tail": (.4 * S["sway"], .5 * S["heave"] + .6 * S["cheer"] - .2 * S["droop"]), "eyes": S["eyes"], "mouth": S["mouth"]}
    X = dict(sy=1 - .03 * S["droop"], sx=1.0, lift=.04 * S["b"] - .10 * S["droop"])
    tip = m.bones["lobe1"][1] + A3(.09, -.07, .20)
    return C, p, X, lambda: m.G["lobe1"][0] @ tip + m.G["lobe1"][1], "the left fin at its brow, hovering"


def jelly(m, S):
    import tfloat as C
    fw = .95 - 2.0 * S["rise"] + .5 * S["whip"] + .1 * S["heave"] - .5 * S["droop"]
    arms = {1: (fw, .45 + .5 * S["rise"]), -1: (1.0 * S["heave"], .30 * S["heave"] + 1.6 * S["cheer"])}
    if S["cheer"]:
        arms[1] = (.2, 1.6 * S["cheer"])
    p = {"root": (0, 0, 0, 0, -.15 * S["rise"] + .20 * S["whip"] - .26 * S["heave"] + .15 * S["droop"], .05 * S["sway"]), "beat": .35 * S["b"] - .5 * S["heave"] + .6 * S["cheer"] - .3 * S["droop"],
         "wave": tau * (.25 * S["b"] + .5 * S["sway"]), "amp": .20, "arms": arms, "tail": (.3 * S["sway"], 0), "eyes": S["eyes"], "mouth": S["mouth"]}
    X = dict(sy=1 - .04 * S["b"] * .5 - .04 * S["droop"], sx=1 + .02 * S["b"], lift=.04 * S["b"] - .12 * S["droop"])
    S_, E_, T_ = m.arms[1]
    return C, p, X, lambda: m.G["fore1"][0] @ T_ + m.G["fore1"][1], "left arm, floating"


def snake(m, S):
    import tsnake as C
    turn = .75
    npitch = -.50 * S["rise"] + .70 * S["whip"] - .42 * S["heave"] + .80 * S["droop"] - .12 * S["cheer"]
    p = {"root": (0, 0, 0, 0, 0, 0), "coil": 1.0, "neck": (npitch, turn * .45 + .12 * S["sway"] * S["heave"], .04 * S["b"]), "head": (turn * .55, .10 * S["rise"] - .15 * S["droop"], .06 * S["sway"]),
         "rear": .3 * S["heave"], "tail": (.5 * S["sway"] + .4 * S["b"], .4 + .9 * S["cheer"] + .4 * S["heave"]), "twigs": .4 * S["cheer"] + .2 * S["heave"] - .2 * S["droop"],
         "eyes": S["eyes"], "mouth": "shut"}
    X = dict(sy=1 + .012 * S["b"] + .03 * S["cheer"], sx=1 - .006 * S["b"])
    mouth = m.H + A3(0, -.34, -.12)
    return C, p, X, lambda: m.G["head"][0] @ mouth + m.G["head"][1], "mouth, head turned to its left"


RIGS = {"grumbleweed": (weed, "tweed", 1.25, None), "auroray": (ray, "tfloat", .90, None), "lunatide": (jelly, "tfloat", .92, None), "sylvaroot": (snake, "tsnake", 1.05, "fur")}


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
    act, mod, scale, fur = RIGS[kind]
    scale = float(os.environ.get("FSCALE") or scale)
    C = __import__(mod)
    m = C.build(kind, cache=f"/tmp/tk/{kind}.npz")
    done, hold = {}, ""
    for name, S in frames().items():
        _C, p, X, grip, hold = act(m, S)
        V, A = C.pose(m, p)
        M = (rotz(YAW + S["yaw"]) @ np.diag([X["sx"], X["sx"], X["sy"]])).astype(np.float64) * scale
        V2 = V @ M.T
        g = np.asarray(grip(), float) @ M.T
        lo = float(V2[:, 2].min())
        dz = S["hop"] + X.get("lift", 0.0) - (lo if (lo < 0 or mod != "tfloat") else 0.0)  # floaters keep their height; the rest stand on the dock
        V2[:, 2] += dz
        g[2] += dz
        done[name] = (V2, A, M, g, S, p)
    f_ = (AT - FRM) / np.linalg.norm(AT - FRM)
    right = np.cross(f_, [0, 0, 1.0])
    right /= np.linalg.norm(right)
    xs = np.concatenate([np.array([px(v) for v in d[0][::25]]) for d in done.values()])
    lo, hi = xs.min(0), xs.max(0)
    shift = right * ((W - (lo[0] + hi[0])) / 2 / UNIT)
    info = {"foot": px(shift), "tall": H, "hold": hold, "grip": {}, "aim": {}, "over": {}}
    print("pixels used", lo + [shift @ right * UNIT, 0], hi + [shift @ right * UNIT, 0], "of", W, H, "foot", info["foot"], flush=True)
    st = None
    Mz = rotz(YAW).astype(np.float64) * scale
    only = os.environ.get("ONLY")
    for name, (V2, A, M, g, S, p) in done.items():
        g = g + shift
        info["grip"][name] = px(g)
        a, b = px(g), px(g + Mz @ np.asarray(S["rod"], float))
        info["aim"][name] = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 1)
        info["over"][name] = bool(S["over"])
        f = f"{out}/{kind}-{name}.png"
        if os.environ.get("DRY") or os.path.exists(f) or (only and name not in only.split(",")):
            continue
        if st is None:
            st = Stage(m, res=(W, H), ss=SS, samples=14, fur=C.FUR if fur else None, grain=(70, .22), shadow=False)
            st.camera(tuple(AT), tuple(FRM), W / UNIT)
        C.pose(m, p)  # (sets its face again)
        st.shot((V2 + shift).astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32), f)
        print(name, flush=True)
    json.dump(info, open(f"{out}/{kind}-fishing.json", "w"), indent=1)


main()
