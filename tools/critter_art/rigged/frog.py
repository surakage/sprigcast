"""Lumipad and Lanterntoad: a round little frog (and its grown-up toad) that SITS like a real frog: no neck, a wide
head with the eyes up on top, short front legs standing straight with four slim fingers and round sticky pads, big
hind legs folded in a Z beside the body (thigh forward, shin back, long webbed foot flat on the ground), and a throat
sac that swells and glows like a lantern. One sculpt at rest, bones turn it; the tongue is its own little piece that
shoots out from the mouth."""
import math
import numpy as np
from model import *

F32 = np.float32


def frame_of(a, n):
    """An orthonormal frame from a main direction a and a second direction n (made square to a)."""
    a = np.asarray(a, np.float64)
    a = a / np.linalg.norm(a)
    n = np.asarray(n, np.float64)
    n = n - (n @ a) * a
    n /= np.linalg.norm(n)
    return np.stack([a, n, np.cross(a, n)], 1)


LOOKS = {
    "lumipad": dict(skin="#5fb768", back="#3e9550", spot="#2f7d45", belly="#e4efc4", pad="#a6dd8e", lamp="#ffe98a", glow="#ffc93a",
                    blush="#f2a0ae", iris=("#3a2208", "#c08a2c"), size=1.0, warts=0),
    "lanterntoad": dict(skin="#86a04e", back="#6a843c", spot="#55702f", belly="#e9dfb0", pad="#b5c97a", lamp="#ffd38a", glow="#ffa23a",
                        blush="#eda08c", iris=("#3a1d06", "#d0902a"), size=1.18, warts=1),
}


def build(kind="lumipad", cache=None):
    L = LOOKS[kind]
    k = L["size"]
    m = Model(kind)
    m.kind = kind
    I = Frame()
    HC, HR = np.array([0, -.10, .80]) * k, np.array([.56, .46, .37]) * k
    if kind == "lanterntoad":
        HR = np.array([.60, .48, .36]) * k
    hb = Ball(I, HC, HR)
    B = m.bone
    B("hips", None, np.array([0, .18, .28]) * k)
    B("chest", "hips", np.array([0, -.02, .46]) * k)
    B("head", "chest", np.array([0, -.08, .64]) * k)
    B("throat", "head", np.array([0, -.30, .56]) * k)
    B("tongue", "head", (0, -1.25, .20))
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut", glow=1.0)
    m.arms, m.legs = {}, {}
    # ---------- paint ----------
    mouth = curve2([(-.33, -.085), (-.27, -.125), (-.14, -.165), (0, -.178), (.14, -.165), (.27, -.125), (.33, -.085)])
    spots = [(.0, .42, .10), (.30, .30, .07), (-.32, .26, .08), (.18, .55, .06), (-.16, .60, .07), (.52, .10, .06), (-.55, .14, .06)]


    SPOTS = [(.0, .05, 1.14, .07), (.20, .20, 1.05, .06), (-.22, .16, 1.08, .065), (.38, .05, .98, .05), (-.40, .0, .99, .05), (.10, .40, .60, .07), (-.14, .46, .56, .06),
             (.28, .36, .52, .055), (-.30, .34, .54, .05), (.0, .56, .40, .06), (.20, .54, .30, .045), (-.22, .55, .32, .05), (.47, .22, .60, .045), (-.48, .20, .58, .05),
             (.62, .05, .40, .04), (-.63, .02, .42, .04), (.58, -.10, .30, .035), (-.60, -.08, .31, .035)]

    spot_cache = {}

    def tone(pt, P):
        """The darker back (over the top of the head and down the back) and its soft spots."""
        y, z = P[:, 1] / k, P[:, 2] / k
        line = .76 - 1.0 * np.maximum(y + .12, 0)
        d = np.clip((z - line) / .16 + .5, 0, 1)
        pt.lay(d * d * (3 - 2 * d) * .75, L["back"])
        if "pts" not in spot_cache:  # put each spot's centre on the skin, once
            from base import project
            spot_cache["pts"] = project(m.sc, np.array([c[:3] for c in SPOTS], np.float32) * k)
        for c, (_x, _y, _z, r) in zip(spot_cache["pts"], SPOTS):
            pt.lay(.85 * edge(np.linalg.norm(P - c, axis=1) - r * k, .012), L["spot"])

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), L["skin"], .36)
        tone(pt, P)
        pt.lay(edge(ell2(a, b, 0, -.30, .40, .20), .05), L["belly"])  # pale chin
        pt.lay(.65 * edge(ell2(x, b, .40, -.06, .075, .050), .03), L["blush"])
        pt.lay(.55 * edge(ell2(x, b, .58, .10, .065, .065), .01), L["back"])  # the ear drum behind the eye
        if L["warts"]:
            q = P * 23
            wart = np.sin(q[:, 0] * 1.7 + np.sin(q[:, 1] * 2.1)) * np.sin(q[:, 1] * 1.9 + np.sin(q[:, 2] * 1.3)) * np.sin(q[:, 2] * 2.3)
            pt.lay(np.clip((wart - .45) * 4, 0, 1) * np.clip((b + .02) / .2, 0, 1) * .7, L["pad"])
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.20, .17, .085), b + .135)
            pt.lay(edge(d), "#5b1f2b", .1)
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.255, .09, .035), d)), "#f08a96", .1)
        elif f["mouth"] == "tongue":
            d = ell2(a, b, 0, -.17, .11, .05)
            pt.lay(edge(d), "#5b1f2b", .1)
        else:
            pt.lay(edge(line2(a, b, mouth) - .008), "#24301e")
        pt.lay(.8 * edge(ell2(x, b, .055, -.045, .012, .009), .004), "#2c5a32")  # nostrils
        return pt.c

    bb = Ball(I, np.array([0, .05, .42]) * k, np.array([.44, .44, .38]) * k)

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), L["skin"], .36)
        tone(pt, P)
        pt.lay(edge(ell2(a, b, 0, -.05, .30, .32), .05), L["belly"])
        if L["warts"]:
            q = P * 23
            wart = np.sin(q[:, 0] * 1.7 + np.sin(q[:, 1] * 2.1)) * np.sin(q[:, 1] * 1.9 + np.sin(q[:, 2] * 1.3)) * np.sin(q[:, 2] * 2.3)
            pt.lay(np.clip((wart - .45) * 4, 0, 1) * (P[:, 1] > .0) * .7, L["pad"])
        return pt.c

    def limb_paint(P):
        pt = Paint(len(P), L["skin"], .36)
        tone(pt, P)
        return pt.c

    A = m.add
    A("hips", lambda P: ellipsoid(P, np.array([0, .20, .30]) * k, np.array([.40, .38, .30]) * k, I), body_paint)
    A("chest", lambda P: ellipsoid(P, np.array([0, -.06, .48]) * k, np.array([.42, .38, .36]) * k, I), body_paint, k=.22)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.20)
    # the eyes sit up on top in round bumps
    for s in (-1, 1):
        ec = np.array([s * .27, -.25, 1.04]) * k
        er = .185 * k
        A("head", lambda P, ec=ec, er=er: ellipsoid(P, ec, (er, er, er * .96), I), head_paint, k=.12)
        d = np.array([s * .42, -.80, .42])
        _eye(m, ec, er, d, s, L)
    # the throat sac (its own bone, so it can swell); it shines
    tc, tr = np.array([0, -.42, .52]) * k, np.array([.25, .18, .16]) * k
    A("throat", lambda P: ellipsoid(P, tc, tr, I), _lamp_paint(L, tc, tr, kind), k=.08)
    m.lamp = (tc, tr)
    # front legs: straight under the shoulders, four slim fingers splayed out in front, round pads on the tips
    for s in (-1, 1):
        S = np.array([s * .27, -.25, .44]) * k
        E = np.array([s * .42, -.17, .23]) * k  # the elbow out and back, as a frog's is
        Wr = np.array([s * .38, -.43, .075]) * k
        B(f"armU{s}", "chest", S)
        B(f"armF{s}", f"armU{s}", E)
        B(f"hand{s}", f"armF{s}", Wr)
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .088 * k, .062 * k), limb_paint, k=.10)
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .060 * k, .048 * k), limb_paint, k=.03)
        palm = Wr + np.array([0, -.035, -.03]) * k
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, np.array([.07, .07, .035]) * k), flat(L["skin"], .36), k=.03)
        tips = []
        for i in range(4):
            ang = (i - 1.5) * .50 - s * .10
            dv = np.array([math.sin(ang), -math.cos(ang), 0])
            b0 = palm + dv * .04 * k
            tip = palm + dv * (.155 - .018 * abs(i - 1.5)) * k + np.array([0, 0, -.005])
            tips.append(tip)
            A(f"hand{s}", lambda P, b0=b0, tip=tip: cone(P, b0, tip, .030 * k, .022 * k, (1, 1, .8)), flat(L["skin"], .36), k=.012)
            A(f"hand{s}", lambda P, tip=tip: ellipsoid(P, tip, np.array([.037, .037, .026]) * k), flat(L["pad"], .40), k=.010)
        m.arms[s] = dict(S=S, E=E, Wr=Wr, L1=float(np.linalg.norm(E - S)), L2=float(np.linalg.norm(Wr - E)), T0=np.array([0, -1.0, 0]), N0=np.array([0, 0, -1.0]),
                         tips=tips, palm=palm)
    # hind legs folded like a sitting frog's: thigh forward and out, shin back, foot flat pointing ahead
    for s in (-1, 1):
        H = np.array([s * .27, .22, .24]) * k
        K = np.array([s * .55, -.02, .33]) * k
        An = np.array([s * .60, .30, .085]) * k
        B(f"legU{s}", "hips", H)
        B(f"shin{s}", f"legU{s}", K)
        B(f"foot{s}", f"shin{s}", An)
        A(f"legU{s}", lambda P, H=H, K=K: cone(P, H, K, .20 * k, .125 * k), limb_paint, k=.14)
        A(f"shin{s}", lambda P, K=K, An=An: cone(P, K, An, .105 * k, .068 * k), limb_paint, k=.035)
        heel = An + np.array([0, 0, -.035]) * k
        toe0 = An + np.array([s * .04, -.30, -.055]) * k
        A(f"foot{s}", lambda P, heel=heel, toe0=toe0: cone(P, heel, toe0, .050 * k, .046 * k, (1, 1, .55)), flat(L["skin"], .36), k=.03)
        fan = []
        for i in range(4):
            ang = (i - 1.5) * .30 + s * .10
            dv = np.array([math.sin(ang), -math.cos(ang), 0])
            tip = toe0 + dv * (.17 - .02 * abs(i - 1.5)) * k + np.array([0, 0, -.004])
            fan.append(tip)
            A(f"foot{s}", lambda P, tip=tip, toe0=toe0: cone(P, toe0 - (tip - toe0) * .2, tip, .026 * k, .018 * k, (1, 1, .7)), flat(L["skin"], .36), k=.02)
            A(f"foot{s}", lambda P, tip=tip: ellipsoid(P, tip, np.array([.030, .030, .020]) * k), flat(L["pad"], .40), k=.010)
        # the webbing between the toes: a thin flat fan
        fc = (toe0 + np.mean(fan, 0)) / 2

        def web(P, fc=fc, s=s):
            q = P - fc
            return ellipsoid(q, np.zeros(3), np.array([.15, .11, .016]) * k)
        A(f"foot{s}", web, flat(L["pad"], .36), k=.02)
        m.legs[s] = dict(H=H, K=K, An=An, L1=float(np.linalg.norm(K - H)), L2=float(np.linalg.norm(An - K)), T0=np.array([0, -1.0, 0]), N0=np.array([0, 0, 1.0]))
    # the tongue: pink, with a round sticky tip; kept out of sight in the mouth until it is flicked
    t0, t1 = np.array([0, -1.25, .20]), np.array([0, -1.75, .20])
    m.tongue = (t0, t1)
    A("tongue", lambda P: cone(P, t0, t1, .045, .038, (1, 1, .55)), flat("#ef7f93", .25), k=0)
    A("tongue", lambda P: ellipsoid(P, t1 + np.array([0, -.03, 0]), (.075, .06, .055)), flat("#f39aab", .25), k=.04)
    m.mouth_at = np.array([0, -.52, .66]) * k
    if kind == "lanterntoad":
        _fireflies(m, k)
    m.box = ((-1.0 * k, -1.9, -.04), (1.0 * k, .75 * k, 1.52 * k))
    m.tall = 1.28 * k
    m.L = L
    m.build(m.box, cache=cache)
    # glow of the sac and fireflies, read at rest positions
    gc = hexc(L["glow"])

    def glow(P):
        c = np.zeros((len(P), 3), F32)
        q = (P - tc) / tr
        r = np.linalg.norm(q, axis=1)
        inside = np.clip(1.25 - r, 0, 1) * (q[:, 1] < .9)
        c += (inside * f["glow"] * 1.3)[:, None] * gc
        for fc, fr in getattr(m, "flies", []):
            d = np.linalg.norm(P - fc, axis=1) / fr
            c += (np.clip(1.3 - d, 0, 1) * 1.6 * f.get("flies", 1.0))[:, None] * hexc("#ffd25a")
        return c
    m.glow = glow
    return m


def _lamp_paint(L, tc, tr, kind):
    def paint(P):
        q = (P - tc) / tr
        pt = Paint(len(P), L["lamp"], .2)
        if kind == "lanterntoad":  # paper-lantern ribs round the sac
            th = np.arctan2(q[:, 0], -q[:, 1])
            pt.lay(.35 * edge(np.abs(np.sin(th * 3.5)) - .12, .05), "#e08a3a")
        return pt.c
    return paint


def _fireflies(m, k):
    m.flies = []
    for i in range(5):
        a = (i - 2) * .52
        c = np.array([math.sin(a) * .70, .02 + .08 * (i % 2), 1.10 + math.cos(a) * .30]) * k
        m.bone(f"fly{i}", "head", c)
        m.flies.append((c, .045 * k))
        m.add(f"fly{i}", lambda P, c=c: ellipsoid(P, c, np.array([.040, .036, .044]) * k), flat("#ffe27a", .2), k=0)
        for s in (-1, 1):
            w = c + np.array([s * .045, .02, .035]) * k
            m.add(f"fly{i}", lambda P, w=w: ellipsoid(P, w, np.array([.038, .010, .020]) * k), flat("#eef6ff", .3), k=.005)


def _eye(m, ec, er, d, s, L):
    """A big shiny dark eye on the front of its bump: amber iris, wide pupil, one big highlight and a small one."""
    d = np.asarray(d, np.float64)
    d /= np.linalg.norm(d)
    c = ec + d * er * .93
    # frame: -y out along d, z roughly up
    ny = -d
    up = np.array([0, 0, 1.0]) - d * d[2]
    up /= np.linalg.norm(up)
    R = np.stack([np.cross(ny, up), ny, up], 1)
    E = Frame(c, R.astype(np.float32))
    rx, rz = er * .78, er * .82
    ry = rx * .55
    f = m.face
    top, bot, lid = hexc(L["iris"][0]), hexc(L["iris"][1]), hexc(L["skin"])

    def paint(P):
        q = E.local(P)
        u, v = q[:, 0] / rx, q[:, 2] / rz
        pt = Paint(len(P), "#14100e", .5)
        lx, lz = f["look"]
        cu, cv = lx * .13, -.03 + lz * .13
        r = np.hypot(u - cu, v - cv)
        t = np.clip((v - cv + .85) / 1.4, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        pt.lay(edge((r - .86) * rx), top * t + bot * (1 - t))
        pt.lay(edge((r - .54) * rx), "#070405")
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .26) * rx), "#ffffff", .2)
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .36) - .10) * rx), "#fff4e6", .2)
        how = f["eyes"]
        from raccoon import SHAPES
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx), lid, .1)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#1c2416", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                dd = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(dd * rz), lid, .1)
                pt.lay(edge(np.abs(dd * rz) - .010), "#1c2416", 0.0)
        return pt.c
    m.add("head", lambda P: ellipsoid(P, (0, ry * .45, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


def pose(m, p=None):
    """p keys (same names as the raccoon's where they mean the same):
    hips (x, y, z, yaw, lean); chest (yaw, pitch, roll); head (yaw, nod, tilt); throat (swell, 1 = rest);
    hand {side: wrist target from the shoulder, in the chest's space} / hand_at {side: world point}; pole {side};
    paw {side: (finger direction, palm normal)} in the world, else the hand rides the forearm;
    foot_at {side: ankle target in the world}, knee {side: pole}, sole {side: (toe direction, sole normal)};
    tongue: world point for the sticky tip (None = in the mouth); look, blink, eyes, mouth, glow, flies (bob phase)."""
    p = p or {}
    g = p.get
    hx, hy, hz, hyaw, hlean = g("hips", (0, 0, 0, 0, 0))
    sw = g("throat", 1.0)
    local = {"hips": rot(yaw=hyaw, pitch=hlean), "chest": rot(*g("chest", (0, 0, 0))), "head": rot(*g("head", (0, 0, 0))),
             "throat": np.diag([sw, .7 + .3 * sw, sw]).astype(np.float64)}
    ph = g("flies", 0.0)
    for i in range(5):
        if f"fly{i}" in m.bones:
            local[f"fly{i}"] = rot(yaw=.10 * math.sin(ph + i * 1.3), pitch=.08 * math.cos(ph * 1.3 + i))
    G = m.fk(local, (np.eye(3), np.array([hx, hy, hz], np.float64)))
    twists = []
    Rc, tc = G["chest"]
    for s in (-1, 1):
        a = m.arms[s]
        S = Rc @ a["S"] + tc
        if s in g("hand_at", {}):
            T = np.asarray(g("hand_at")[s], np.float64)
        else:
            T = S + Rc @ np.asarray(g("hand", {}).get(s, a["Wr"] - a["S"]), np.float64)
        rest_n = np.cross(a["E"] - a["S"], a["Wr"] - a["E"])
        pole = Rc @ np.asarray(g("pole", {}).get(s, a["E"] - (a["S"] + a["Wr"]) / 2), np.float64)
        El, T = reach(S, T, a["L1"], a["L2"], pole)
        n_new = np.cross(El - S, T - El)
        if np.linalg.norm(n_new) < 1e-6:
            n_new = Rc @ rest_n
        Ru = frame_of(El - S, n_new) @ frame_of(a["E"] - a["S"], rest_n).T
        Rf = frame_of(T - El, n_new) @ frame_of(a["Wr"] - a["E"], rest_n).T
        fwd = (T - El) / np.linalg.norm(T - El)
        Rh = Rf
        roll = 0.0
        if s in g("paw", {}):
            td, pn = g("paw")[s]
            Rh = frame_of(td, pn) @ frame_of(a["T0"], a["N0"]).T
            n0, n1 = Rf @ a["N0"], Rh @ a["N0"]
            n0, n1 = n0 - (n0 @ fwd) * fwd, n1 - (n1 @ fwd) * fwd
            if np.linalg.norm(n1) > .2 and np.linalg.norm(n0) > .2:
                roll = math.atan2(float(np.cross(n0, n1) @ fwd), float(n0 @ n1))
        twists.append((s, fwd, roll, Rf))
        m.rehang(G, f"armU{s}", Ru, [f"armF{s}", f"hand{s}"])
        m.rehang(G, f"armF{s}", Rf, [f"hand{s}"])
        m.rehang(G, f"hand{s}", Rh)
    Rp, tp = G["hips"]
    for s in (-1, 1):
        a = m.legs[s]
        Hh = Rp @ a["H"] + tp
        T = np.asarray(g("foot_at", {}).get(s, Rp @ a["An"] + tp), np.float64)
        rest_n = np.cross(a["K"] - a["H"], a["An"] - a["K"])
        pole = np.asarray(g("knee", {}).get(s, Rp @ (a["K"] - (a["H"] + a["An"]) / 2)), np.float64)
        Kn, T = reach(Hh, T, a["L1"], a["L2"], pole)
        n_new = np.cross(Kn - Hh, T - Kn)
        if np.linalg.norm(n_new) < 1e-6:
            n_new = Rp @ rest_n
        Rt = frame_of(Kn - Hh, n_new) @ frame_of(a["K"] - a["H"], rest_n).T
        Rs = frame_of(T - Kn, n_new) @ frame_of(a["An"] - a["K"], rest_n).T
        if s in g("sole", {}):
            td, pn = g("sole")[s]
            Rf_ = frame_of(td, pn) @ frame_of(a["T0"], a["N0"]).T
        else:  # flat on the ground, toes the way the hips face
            Rf_ = frame_of(Rp @ a["T0"] * np.array([1, 1, 0]) + np.array([0, 0, 1e-6]), [0, 0, 1]) @ frame_of(a["T0"], a["N0"]).T
        m.rehang(G, f"legU{s}", Rt, [f"shin{s}", f"foot{s}"])
        m.rehang(G, f"shin{s}", Rs, [f"foot{s}"])
        m.rehang(G, f"foot{s}", Rf_)
    # the tongue
    t0, t1 = m.tongue
    tip = g("tongue")
    Rh_, th_ = G["head"]
    mouth = Rh_ @ m.mouth_at + th_
    if tip is None:
        R = np.eye(3) * .05
        G["tongue"] = (R, mouth - Rh_ @ np.array([0, .25, 0]) * m.L["size"] - R @ t0)
    else:
        tip = np.asarray(tip, np.float64)
        d = tip - mouth
        Lw = max(np.linalg.norm(d), .05)
        u0 = (t1 - t0) / np.linalg.norm(t1 - t0)
        st = Lw / np.linalg.norm(t1 - t0)
        Rr = frame_of(d, np.cross(d, [0, 0, 1]) if abs(d[2]) < .95 * Lw else [1, 0, 0]) @ frame_of(u0, np.cross(u0, [0, 0, 1])).T
        S_ = 1.35 * np.eye(3) + (st - 1.35) * np.outer(u0, u0)
        R = Rr @ S_
        G["tongue"] = (R, mouth - R @ t0)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"), glow=g("glow", 1.0))
    m.face["flies"] = g("fly_glow", 1.0)
    V, A = m.skin(G)
    names = list(m.bones)
    for s, fwd, roll, Rf in twists:
        if abs(roll) < 1e-4:
            continue
        a = m.arms[s]
        w = m.W[:, names.index(f"armF{s}")]
        sel = np.nonzero(w > 1e-4)[0]
        x = m.V[sel].astype(np.float64) - a["E"]
        dd = (a["Wr"] - a["E"]) / a["L2"]
        tt = np.clip((x @ dd) / a["L2"], 0, 1)
        tt = tt * tt * (3 - 2 * tt)
        ang = roll * tt
        y = x @ Rf.T
        c, sn = np.cos(ang)[:, None], np.sin(ang)[:, None]
        yr = y * c + np.cross(fwd, y) * sn + np.outer(y @ fwd, fwd) * (1 - c)
        V[sel] += (w[sel, None] * (yr - y)).astype(np.float32)
    return V, A
