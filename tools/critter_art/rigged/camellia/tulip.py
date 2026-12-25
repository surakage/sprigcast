"""Tulipuff and Tuliploft (KIND=tulipuff|tuliploft): a white puff that sits in a pink tulip cup on a stem, two long
leaves for arms; grown, it has climbed out and carries the tulip upside down as a parachute. Same puff face, same
pink petals, same leaf arms."""
import os
from ckit import *
import raccoon

KIND = os.environ.get("KIND", "tulipuff")
BIG = KIND == "tuliploft"
NAME, GAIT = KIND, "upright"
TALL = 1.84 if BIG else 1.66
HOVER = .36 if BIG else 0.0  # Tuliploft floats under its tulip parachute, standing included (user 12-25: flyers fly)
FLAP = 8  # one slow drift up and down
WHITE, SHADE, PINK1, PINK2, PINK3, BLUSH, STEM, LEAF, LEAFHI, EYE = "#fffaf0", "#e9dfd2", "#f58fbb", "#e2578f", "#ffc1dc", "#f7a8b8", "#4f9a3c", "#63b04a", "#9ad870", "#5a3a32"
FUR = {"length": .046, "count": 18000, "kids": 18}
if BIG:
    HC, HR = (0, -.02, .80), (.45, .43, .42)
    ARM = {s: dict(S=np.array([s * .38, -.04, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.25) for s in (-1, 1)}
else:
    HC, HR = (0, -.03, 1.50), (.42, .40, .39)
    ARM = {s: dict(S=np.array([s * .06, 0, .40]), d=np.array([s * .766, 0, .643]), L1=.36, L2=.34) for s in (-1, 1)}


def petals(P, c, r, peak, depth, turn, up=True):
    """An egg cut along a scalloped edge: three pointed petals. up: the cup's open top; else a dome's hanging hem."""
    th = np.arctan2(P[:, 0], -P[:, 1]) + turn
    h = peak - depth * np.abs(np.sin(1.5 * th)) ** 1.3
    return np.maximum(ellipsoid(P, c, r, I), (P[:, 2] - h) if up else (h - P[:, 2]))


def petal_paint(c, zlo, zhi, turn, col=PINK1):
    def paint(P):
        th = np.arctan2(P[:, 0], -P[:, 1]) + turn
        t = np.clip((P[:, 2] - zlo) / (zhi - zlo), 0, 1)
        pt = Paint(len(P), col, .05)
        pt.lay(.55 * (1 - t), PINK2, .05)
        pt.lay(.45 * edge(np.abs(np.sin(1.5 * th)) - .10, .08), PINK3, .05)  # a pale rib down each petal
        return pt.c
    return paint


def leaf_arm(m, s, r0, r1):
    """An arm that is a long leaf: narrow at the stalk, broad in the middle, a point at the tip."""
    a = m.arms[s]
    S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
    tip = Wr + .09 * d

    def paint(P):
        q = P - S
        lat = q - np.outer(q @ d, d)
        w = np.hypot(lat[:, 0], lat[:, 2])
        return Paint(len(P), LEAF, .05).lay(.8 * edge(w - .014, .012), LEAFHI, .05).c
    A = m.add
    A(f"armU{s}", lambda P: cone(P, S, E, r0, r1, (1, .34, 1)), paint, k=.03)
    A(f"armF{s}", lambda P: cone(P, E, Wr, r1, r1 * .62, (1, .34, 1)), paint, k=.03)
    A(f"hand{s}", lambda P: cone(P, Wr, tip, r1 * .62, .02, (1, .34, 1)), paint, k=.02)
    a["toes"] = []
    for i in range(4):
        m.bone(f"toe{s}{i}", f"hand{s}", tip)
        a["toes"].append((tip, tip))


def puff(m, hb, f, lumps):
    def paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), WHITE)
        pt.lay(.8 * edge(ell2(x, b, .27, -.13, .075, .045), .03), BLUSH)
        mouth(pt, f, a, b, -.135, w=.045, dip=.020, col=EYE, open_r=(.045, .05))
        return pt.c
    m.add("head", lambda P: ellipsoid(P, HC, HR, I), paint, k=.05)
    c = np.asarray(HC)
    for dx, dy, dz, r in lumps:
        m.add("head", lambda P, q=c + (dx, dy, dz), r=r: ellipsoid(P, q, (r, r, r * .9), I), paint, k=.10)
    for s in (-1, 1):
        _eye(m, hb, s, .165, .01, .082, .100, lid_col=SHADE, iris=("#1c100c", "#6a4630"))
    m.sc.short.append((hb.at(0, -.05), .22))


def build(cache=None):
    m = Model(NAME)
    hb = Ball(I, HC, HR)
    f = m.face
    A = m.add
    if BIG:
        legs = {s: ((s * .15, 0, .44), (s * .16, -.01, .10)) for s in (-1, 1)}
        chute = np.array([0, 0, 1.30])  # where the parachute swings from
        tp = [(0, .2, .6 + .01 * i) for i in range(13)]
        skeleton(m, ARM, hips=(0, 0, .40), chest=(0, 0, .50), head=(0, 0, .56), ears={1: chute, -1: (-.3, 0, 1.2)}, legs=legs, tail=tp)
        puff(m, hb, f, [(-.20, .05, .30, .22), (.18, .02, .32, .24), (.0, .10, .36, .22), (-.34, .05, .05, .18), (.34, .05, .02, .18), (0, .30, .10, .22)])
        dc, dr = (0, 0, 1.66), (.64, .60, .50)
        A("ear1", lambda P: petals(P, dc, dr, 1.50, -.16, 0, up=False), petal_paint(dc, 2.16, 1.50, 0), k=.02, soft=.004)
        A("ear1", lambda P: petals(P, dc, (.60, .56, .47), 1.46, -.14, math.pi / 3, up=False), petal_paint(dc, 2.10, 1.46, math.pi / 3, PINK2), k=.02, soft=.004)
        st = spline([(0, 0, 2.10), (.02, 0, 2.22), (.08, 0, 2.32)], 6)
        A("ear1", lambda P: tube(P, st, np.linspace(.040, .028, 7), .02), flat(STEM, .05), k=.03)
        A("ear1", lambda P: ellipsoid(P, (0, 0, 0), (.15, .035, .065), Frame((.20, 0, 2.36), rot(roll=-.3))), flat(LEAF, .05), k=.03)
        for x, y in ((-.50, -.16), (.50, -.16), (-.22, -.46), (.22, -.46), (-.36, .36), (.36, .36)):
            top, bot = np.array([x, y, 1.56]), np.array([x * .62, y * .62, 1.10])

            def w(P, top=top, bot=bot):
                t = np.clip((P[:, 2] - bot[2]) / (top[2] - bot[2]), 0, 1)
                return {"ear1": t, "head": 1 - t}
            A(w, lambda P, top=top, bot=bot: cone(P, bot, top, .022, .022), flat(LEAFHI, .05), k=.012, soft=.003)
        for s in (-1, 1):
            leaf_arm(m, s, .055, .105)
            H, An = np.asarray(legs[s][0], float), np.asarray(legs[s][1], float)
            A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .045, .040), flat(STEM, .05), k=.03)
            A(f"foot{s}", lambda P, An=An: ellipsoid(P, (An[0], An[1] - .06, .055), (.075, .12, .055), I), flat(STEM, .05), k=.03)
        m.sc.short.append((np.array([0, 0, 1.3]), .5))
        m.box = ((-1.15, -.9, -.03), (1.15, .9, 2.60))
    else:
        legs = {s: ((s * .05, 0, .10), (s * .05, 0, .04)) for s in (-1, 1)}
        tp = [(0, .05, .3 + .01 * i) for i in range(13)]
        skeleton(m, ARM, hips=(0, 0, .04), chest=(0, 0, .60), head=(0, 0, 1.10), ears={1: (.1, 0, 1.8), -1: (-.1, 0, 1.8)}, legs=legs, tail=tp)

        def stem_w(P):
            t = np.clip((P[:, 2] - .15) / .50, 0, 1)
            return {"hips": 1 - t, "chest": t}
        st = [(0, 0, -.01), (0, 0, .35), (0, 0, .74)]
        A(stem_w, lambda P: tube(P, st, [.085, .062, .075], .03), flat(STEM, .05), k=.03)
        A("hips", lambda P: ellipsoid(P, (0, 0, .02), (.17, .17, .05), I), flat(STEM, .05), k=.05)
        cc, cr = (0, 0, 1.04), (.47, .45, .50)
        A("chest", lambda P: petals(P, cc, cr, 1.28, .20, 0), petal_paint(cc, .56, 1.30, 0), k=.02, soft=.004)
        A("chest", lambda P: petals(P, cc, (.44, .42, .47), 1.38, .22, math.pi / 3), petal_paint(cc, .56, 1.38, math.pi / 3, PINK2), k=.02, soft=.004)
        A("chest", lambda P: ellipsoid(P, (0, 0, .62), (.16, .16, .10), I), flat(STEM, .05), k=.04, soft=.004)
        puff(m, hb, f, [(-.18, .05, .27, .20), (.17, .02, .29, .22), (.0, .10, .32, .20), (-.30, .05, .06, .17), (.30, .05, .03, .17), (0, .28, .10, .20)])
        for s in (-1, 1):  # two little paws resting on the petal's edge
            A("head", lambda P, s=s: ellipsoid(P, (s * .17, -.43, 1.25), (.085, .07, .07), I), flat(WHITE), k=.02)
            leaf_arm(m, s, .05, .125)
        m.box = ((-1.15, -.9, -.06), (1.15, .9, 2.10))
    return m.build(m.box, cache=cache)


def pose(m, p=None):
    """Tulipuff's arms are leaves that grow up from its stem, so a paw asked to hang hangs out to the side and a
    paw asked up goes right up; its stem bends where a body would lean."""
    if BIG:
        return raccoon.pose(m, p)
    p = dict(p or {})
    hands = dict(p.get("hand", {}))
    for s in (-1, 1):
        x, y, z = hands.get(s) or (s * .24, -.07, -.38)
        k = max(0.0, min(1.0, (z + .38) / .85))  # how far up the paw was asked: the leaf swings out wide and waves
        hands[s] = (s * (.34 + .60 * k + .25 * (abs(x) - .24) * k), y * 1.1, .60 - .05 * k)
    p["hand"] = hands
    p["pole"] = {s: (s * .8, .3, -.6) for s in (-1, 1)}
    p["leg"] = {-1: 0.0, 1: 0.0}
    p.pop("paw", None)
    p.pop("roll", None)
    return raccoon.pose(m, p)


def TWEAK(FL, action, i, n, p, M, t):
    """A flower on a stem has no feet: Tulipuff gets about in springy hops, its leaves flapping. Tuliploft drifts
    under its parachute when it hurries, feet trailing."""
    if BIG:
        air, f = p.get("air", 1.0), math.sin(math.tau * p.get("flap", 0.0))
        if air > 0:  # in the air its stem legs hang and trail, and the parachute breathes with the drift
            go = dict(walk=-.22, run=-.48).get(action, -.08)
            ear = dict(p.get("ear") or {})
            p = dict(p, leg={1: air * (go + .07 * f), -1: air * (go * .6 - .07 * f)}, ear={1: ear.get(1, 0) - .05 * f * air, -1: ear.get(-1, 0)})
        if action == "cheer":  # its cheering leap starts from the air: sink a little so the parachute stays in the picture
            t = t - np.array([0, 0, .34 * math.sin(math.pi * min(1.0, i / max(1, n - 1))) ** .5], np.float32)
        return p, M, t
    if action not in ("walk", "run"):
        return p, M, t
    u = (i / 8) % 1.0
    air = math.sin(math.pi * (u - .15) / .6) if .15 < u < .75 else 0.0
    land = math.sin(math.pi * ((u - .75) % 1.0) / .4)  # on the ground: it sinks and springs
    high = .30 if action == "run" else .17
    sy, sx = 1 + .06 * air - .11 * land, 1 - .035 * air + .07 * land
    M = (np.diag([sx, sx, sy]).astype(np.float32) @ M).astype(np.float32)
    t = t + np.array([0, 0, high * air], np.float32)
    hands = {s: (s * .24, -.07, -.38 + .50 * air - .15 * land) for s in (-1, 1)}
    p = dict(p, hand=hands, hips=(0, 0, 0, 0, 0), chest=(0, .10 * (land - air), 0), head=(p["head"][0], -.08 * air + .08 * land, 0), mouth="open" if air > .5 else "shut")
    return p, M, t
