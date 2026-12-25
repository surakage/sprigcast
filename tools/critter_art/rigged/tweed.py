"""Grumbleweed: a tumbleweed with a grumpy little face. A round ball of dry golden twigs: a woven core that carries the
face, and an outer tangle of hoops and loose twig ends on its own bone, so the tangle can rock and shiver a little by itself. It rolls as a whole (see tweed_film.py). Two forked twigs at its sides are its arms.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll); spin (the tangle's small turn, keep under .25 or hoops cross the face); wob (tangle
yaw); arms {s: (forward, out)}; fork {s: bend}; look, blink, eyes, mouth ("shut" = pout, "open", "smile")."""
import math
import numpy as np
from model import *
from seal import _eye, R3

NAME = "grumbleweed"
STRAW, DARK, LIGHT, DEEP, PINK = "#d9b46a", "#a47a3c", "#f0d79a", "#7a5626", "#f2a0ae"
C0, RB = np.array([0, 0, .58]), .47
FUR = None
A3 = lambda *v: np.array(v, np.float64)


def build(kind=None, cache=None):
    m = Model(NAME)
    m.K = {"fur": None}
    I = Frame()
    B, A = m.bone, m.add
    B("core", None, C0)
    B("shell", "core", C0)
    hb = Ball(I, C0, (RB, RB, RB))
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    rng = np.random.default_rng(7)

    def weave(P):
        q = P - C0
        a1, a2 = np.arctan2(q[:, 2], q[:, 0]), np.arctan2(q[:, 1], np.hypot(q[:, 0], q[:, 2]))
        return np.sin(a1 * 11 + 3 * np.sin(a2 * 5)) * .5 + np.sin(a2 * 13 + a1 * 4 + 2 * np.sin(a1 * 3)) * .5

    def core_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        w = weave(P)
        pt = Paint(len(P), STRAW, .04)
        pt.lay(.55 * np.clip(-w * 1.6, 0, 1), DARK)
        pt.lay(.40 * np.clip(w * 1.4 - .2, 0, 1), LIGHT)
        face = edge(ell2(a, b, 0, -.02, .36, .27), .05)
        pt.lay(face * .80, LIGHT)  # the face: a smoother, paler patch
        pt.lay(.8 * edge(ell2(x, b, .27, -.10, .075, .046), .03), PINK)
        for s in (-1, 1):  # grumpy little brows
            pt.lay(edge(line2(a * s, b, [(.085, .150), (.245, .215)]) - .020, .006), DEEP)
        how = f["mouth"]
        if how == "open":
            d = ell2(a, b, 0, -.150, .060, .048)
            pt.lay(edge(d, .006), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.180, .036, .020), d), .006), "#f08a96")
        elif how == "smile":
            pt.lay(edge(line2(a, b, curve2([(-.065, -.125), (-.03, -.150), (0, -.156), (.03, -.150), (.065, -.125)])) - .011, .005), DEEP)
        else:  # the pout
            pt.lay(edge(line2(a, b, curve2([(-.062, -.158), (-.03, -.134), (0, -.128), (.03, -.134), (.062, -.158)])) - .011, .005), DEEP)
        return pt.c
    A("core", lambda P: ellipsoid(P, C0, (RB, RB, RB), I) - .010 * weave(P) * np.clip((np.linalg.norm(P - C0, axis=1) * 0 + 1) - edge(ell2(*hb.ab(P), 0, -.02, .40, .31), .05), 0, 1), core_paint)
    for s in (-1, 1):
        _eye(m, hb, s, .165, .035, .098, .118, LIGHT)

    def twig_paint(P):
        pt = Paint(len(P), STRAW, .04)
        w = np.sin(P[:, 0] * 31 + P[:, 2] * 17) * np.sin(P[:, 1] * 29 + P[:, 2] * 13)
        pt.lay(.5 * np.clip(w, 0, 1), LIGHT)
        pt.lay(.5 * np.clip(-w, 0, 1), DARK)
        return pt.c
    # the tangle: hoops of twig round the ball, none across the face; and loose ends poking out
    n = 0
    while n < 15:
        v = rng.normal(size=3)
        v /= np.linalg.norm(v)
        off = rng.uniform(-.22, .22)
        Rr = math.sqrt(max((RB + .035) ** 2 - off * off, .01))
        ctr = C0 + v * off
        # nearest the hoop comes to the middle of the face (0, -RB, 0)
        fp = C0 + A3(0, -RB, 0)
        q = fp - ctr
        h = q @ v
        dist = math.hypot(h, np.linalg.norm(q - h * v) - Rr)
        if dist < .36:
            continue
        fr = Frame(ctr, between((0, 0, 1), v))
        r = rng.uniform(.020, .030)
        A("shell", lambda P, fr=fr, Rr=Rr, r=r: torus(P, (0, 0, 0), Rr, r, fr) + .004 * np.sin(P[:, 0] * 40 + P[:, 1] * 37 + P[:, 2] * 43), twig_paint, k=.02)
        n += 1
    n = 0
    while n < 16:
        v = rng.normal(size=3)
        v /= np.linalg.norm(v)
        if v[1] < -.45 or (v[2] < -.75):
            continue
        t = np.cross(v, rng.normal(size=3))
        t /= np.linalg.norm(t)
        p0 = C0 + v * (RB - .02)
        p1 = p0 + (v * .55 + t * .8) * rng.uniform(.14, .24)
        p2 = p1 + (v * .9 + t * .3) * rng.uniform(.08, .14)
        A("shell", lambda P, pts=(p0, p1, p2): tube(P, pts, [.024, .019, .010], .02), twig_paint, k=.03)
        n += 1
    # arms: a forked twig at each side
    m.arms = {}
    for s in (-1, 1):
        S = C0 + A3(s * RB * .93, -.06, -.02)
        E = S + A3(s * .20, -.03, -.17)
        T1, T2 = E + A3(s * .10, -.03, -.13), E + A3(s * .16, .02, -.03)
        B(f"arm{s}", "core", S)
        B(f"fork{s}", f"arm{s}", E)
        A(f"arm{s}", lambda P, S=S, E=E: cone(P, S - A3(s * .05, 0, 0), E, .040, .030), twig_paint, k=.03)
        A(f"fork{s}", lambda P, E=E, T1=T1: cone(P, E, T1, .030, .016), twig_paint, k=.02)
        A(f"fork{s}", lambda P, E=E, T2=T2: cone(P, E, T2, .026, .014), twig_paint, k=.02)
        m.arms[s] = (S, E, T1)
    m.box = ((-.95, -.85, -.12), (.95, .85, 1.42))
    m.tall = 1.12
    m.build(m.box, h=.009, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = 0.0
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    local = {"shell": R3(yaw=g("wob", 0.0)) @ R3(pitch=-g("spin", 0.0))}
    for s in (-1, 1):
        fw, out = g("arms", {}).get(s, (0, 0))
        local[f"arm{s}"] = R3(pitch=-fw) @ R3(roll=-s * out)
        local[f"fork{s}"] = R3(roll=-s * g("fork", {}).get(s, 0.0))
    Rr = R3(yaw, pitch, roll)
    G = m.fk(local, (Rr, np.array([x, y, z]) + C0 - Rr @ C0))
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    if g("ground", True):
        V[:, 2] -= V[:, 2].min()
    return V, A
