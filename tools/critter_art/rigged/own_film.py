"""own_film.py: the shared part of the film scripts for critters with a rig of their own (bubble_film.py, crab_film.py).
A film module F gives: C (the critter module), move(m, a, i) -> (pose, X), stand_move(m, i), put(m, p, c, eyes) (lays
Critter Catch's channels on a pose), mirrored(p), TOP (highest the critter may reach, in units), and optionally
HOVER(m) (units the whole critter flies above the ground; its foot point stays on the ground for the game's shadow).
main(F) renders: <kind> <out dir> [moves]; POSES=<stage_poses.json> PX=165 gives Critter Catch's moves and stand loop."""
import json, math, os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from brick_film import keyed, roty, rotz, ez, cl, N, SIDE, ART, PX, W, H, eased, played, stand_beat, plus, STAND, chan, mix, SLOTS, TURNED

tau, pi = math.tau, math.pi
STAGE = None
OWN = bool(os.environ.get("OWN"))
AT, FRM = np.array([0, 0, 1.22]), np.array([0, -10, 2.35])
_f = (AT - FRM) / np.linalg.norm(AT - FRM)
_r = np.cross(_f, [0, 0, 1.0]); _r /= np.linalg.norm(_r)
_u = np.cross(_r, _f)


def own_move(F, m, a, i):
    """Critter Catch's moves drawn on the rig. Each starts from or ends on the standing pose and keeps the game's slots."""
    n = SLOTS[a]
    t = i / (n - 1)
    R, X = F.move(m, "idle", 0.0)
    p = dict(R)
    
    def put(c, eyes="open"):
        g = c.get
        F.put(m, p, c, eyes)
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X

    if a == "spawn":  # 0-9 in the air (the game lifts and grows it), stack apart, feet tucked; 10-16 it lands with a clack and settles
        c = chan({"air": [(0, 1), (.5, .9), (.66, 0), (1, 0)], "apart": [(0, .07), (.55, .06), (.68, -.02), (.82, .015), (1, 0)], "fz": [(0, .30), (.55, .25), (.70, -.10), (.86, .04), (1, 0)],
                  "spin": [(0, 1.0), (.6, .3), (1, 0)], "brow": [(0, 1), (.6, .8), (.75, 0), (1, 0)], "rp": [(0, -.08), (.55, .04), (.70, .05), (.86, -.01), (1, 0)],
                  "sy": [(0, 1.04), (.55, 1.03), (.68, .90), (.82, 1.03), (.92, .99), (1, 1)], "sx": [(0, .975), (.55, .98), (.68, 1.07), (.82, .985), (.92, 1.005), (1, 1)],
                  "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)], "tilt": [(0, -3), (.6, 2), (.75, 0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # it dips, then stretches tall and calls, stack lifting, stones up, runes bright
        c = chan({"apart": [(0, 0), (.14, -.012), (.42, .05), (.70, .045), (1, 0)], "rp": [(0, 0), (.14, .05), (.42, -.12), (.56, -.09), (.70, -.12), (1, 0)], "fz": [(0, 0), (.42, .40), (.7, .36), (1, 0)],
                  "brow": [(0, 0), (.42, 1), (.7, .9), (1, 0)], "sy": [(0, 1), (.14, .96), (.42, 1.05), (.7, 1.04), (1, 1)], "sx": [(0, 1), (.14, 1.025), (.42, .97), (.7, .975), (1, 1)],
                  "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)]}, t)
        return put(c, "happy" if .3 <= t <= .8 else "open")
    if a == "alarm":  # 0-3 a start; 4-7 it stares up at the Basket, trembling (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(rp=-.10 * k, apart=.03 * over, shim=.012 * sh, rr=.012 * sh, fz=.10 * k, fzs=.03 * sh, fy=.10 * k, brow=1.0 * k, sy=1 + .05 * over, sx=1 - .025 * over,
                        tilt=-3 * k - 2 * over + .8 * sh, ly=.5 * k, mouth=1.0 * (k > .3), glow=.6 + .4 * abs(sh)))
    if a == "flail":  # pulled up in the light: feet paddle, the stack swings loose, stones whirl (a loop)
        f = tau * i / n
        return put(dict(air=.6, kick=1.0, ph=f, apart=.05, side=.12, shim=.03 * math.sin(f), rr=.10 * math.sin(f), rp=-.06, fz=.15, fzs=.12 * math.sin(f), fy=.10 * math.cos(f), spin=f,
                        brow=1, tilt=5 * math.sin(f + .4), mouth=1, glow=.5 + .5 * math.sin(f)), "hurt")
    if a == "burst":  # out of the broken Basket: flung up and apart, a landing, a shake that rattles it, and it stands
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"air": [(0, .6), (.12, 1.0), (.28, .8), (.40, 0), (1, 0)], "apart": [(0, .04), (.12, .08), (.28, .06), (.40, -.02), (.52, .01), (1, 0)], "fz": [(0, .2), (.14, .5), (.4, -.1), (.55, .05), (1, 0)],
                  "fx": [(0, .1), (.14, .25), (.4, 0), (1, 0)], "rp": [(0, -.05), (.14, -.12), (.40, .06), (.52, 0), (1, 0)], "brow": [(0, 1), (.3, 1), (.42, 0), (1, 0)],
                  "sy": [(0, .95), (.12, 1.06), (.28, 1.03), (.40, .90), (.52, 1.02), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .965), (.28, .98), (.40, 1.07), (.52, .99), (.62, 1), (1, 1)],
                  "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)]}, t)
        c.update(yaw=.22 * shake, tw=.30 * shake, shim=.03 * shake, rr=.05 * shake, spin=1.2 * shake, tilt=2.5 * shake, blink=1 if abs(shake) > .25 else 0)
        return put(c, "happy" if t < .3 else "open")
    # look: 0-7 a glance each way; 8-14 it turns to bolt, ending exactly in the run's first picture, mirrored (facing screen-left)
    if i <= 7:
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        return put(dict(yaw=.8 * g, tw=-.2 * g, lx=cl(g * 2.2, -1, 1), brow=.5 * abs(g), rr=.03 * g))
    w = ez((i - 7) / 7)
    Pr, Xr = F.move(m, "run", 0)
    Pr = F.mirrored(Pr)
    p2, X2 = mix(dict(R, free=False), Pr, w), mix(X, Xr, w)
    p2["free"] = w > .5
    p2["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
    X2["turn"] = TURNED * w
    return p2, X2




def shape(F, m, a, i):
    p, X = F.stand_move(m, i) if a == "stand" else own_move(F, m, a, i) if (a in SLOTS and (STAGE or OWN)) else played(F.move, 6.0)(m, a, i)
    V, A = F.C.pose(m, p)
    sc = m.K["scale"]
    top = float(V[:, 2].max()) * sc * X["sy"] + X["lift"] * ART
    if getattr(m, "bub", None):
        top = max(top, (m.bub[0][2] + m.bub[1]) * sc * X["sy"] + X["lift"] * ART)
    if top > F.TOP:  # nothing may leave the picture: a hop that would pass the top edge is made lower
        X["lift"] = X["lift"] - (top - F.TOP) / ART
    yaw = (1.0 if a in SIDE else .40) + X["turn"]
    tilt = math.radians(X["tilt"])
    M = roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ rotz(yaw) * sc
    mid = np.array([0, 0, .6], np.float32)
    t = np.array([X["along"] * ART, 0, X["lift"] * ART], np.float32) + mid - roty(tilt) @ mid
    m.bubw = None
    if getattr(m, "bub", None):
        cen, rad, k = m.bub
        m.bubw = (np.asarray(cen, np.float32) @ M.T + t, rad * sc * X["sx"], rad * sc * X["sy"], k)
    V = (V - np.array([0, m.mid_y, 0], np.float32)) @ M.T + t
    return V.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32)


def bubble_on(F, m, path):
    """Draw the bubble (if this critter has one in this picture) over the rendered picture."""
    if not getattr(m, "bubw", None):
        return
    from PIL import Image
    cen, rx, ry, k = m.bubw
    im = np.array(Image.open(path).convert("RGBA"))
    F.C.bubble_over(im, W / 2 + float((cen - AT) @ _r) * PX, H / 2 - float((cen - AT) @ _u) * PX, rx * PX, ry * PX, k)
    Image.fromarray(im).save(path)


def main(F):
    global STAGE
    from stage import Stage
    kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
    if os.environ.get("POSES"):
        STAGE = json.load(open(os.environ["POSES"]))
    jobs = []
    for a in (want.split(",") if want else (STAGE or N)):
        a, _, pick = a.partition("/")
        pick = [v for v in pick.split("/") if v]
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(72 if a == "stand" else len(STAGE[a]) if STAGE else N[a] if a != "ko" else 7)]
    jobs = [j for j in jobs if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = F.C.build(kind, cache=f"/tmp/jk/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=m.K["fur"], grain=tuple(m.K["grain"]), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(F, m, a, i)
        f = f"{out}/{kind}-{a}-{i:02d}.png"
        st.shot(V, A, f + ".tmp.png", bg=E("BG") or None)
        bubble_on(F, m, f + ".tmp.png")
        os.replace(f + ".tmp.png", f)
        print(a, i, round(time.time() - t0), flush=True)
