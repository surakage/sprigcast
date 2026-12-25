"""Origamouse, Origaminx and Foldrake: one paper critter growing up, on the four-legged rig of quad.py (same bones
and pose keys, plus two wing bones a side for the dragon). Everything is folded paper: flat faces that meet in creases,
each face its own shade of cream, a soft pencil line along every fold, ink-drop eyes, a red seal stamped on the flank.
Origamouse is folded from a letter (its lines of writing still show), Origaminx has tall tufted ears and a cheek ruff,
Foldrake has horns, pleated wings of old tan pages and a long tail.

pose(m, p): quad.py's keys, and wings {s: (lift, fold)} for Foldrake."""
import math
import numpy as np
from scipy.spatial import ConvexHull
from model import *
from seal import _eye, joint, R3, hsh, SHAPES
import quad
from quad import LEGS, OPEN  # noqa: F401

P1, P2, P3, INK, LINE = "#f7efde", "#e4d6bc", "#c8b592", "#4a3f3a", "#7d6f60"
PINK, RED, TAN, TAN2, BLUE = "#f7b6c2", "#d9404f", "#f0c890", "#d9a868", "#8ea2cc"
GL = .05  # paper: no fur, a dry soft sheen
KINDS = {
    "origamouse": dict(up=-.13, long=.30, head=1.26, fat=1.22, muz=.8, thin=1.0, neck=.0, tail=.9, scale=1.02, fur=None, wings=False, write=True),
    "origaminx": dict(up=.03, long=.46, head=1.12, fat=1.26, muz=.72, thin=.95, neck=.10, tail=.3, scale=1.06, fur=None, wings=False, write=False),
    "foldrake": dict(up=.10, long=.60, head=.98, muz=1.15, thin=1.0, neck=.30, tail=1.5, fat=1.30, scale=1.0, fur=None, wings=True, write=False),
}
GAIT = "paper"
SUN = np.array([-.35, -.45, .82])


class Fold:
    """A folded paper form: the hull of a few corner points. Each flat face takes its own shade, and a pencil line
    runs along each crease."""

    def __init__(self, pts, tones=(P3, P2, P1), r=.004, line=.7, lw=.0075):
        pts = np.asarray(pts, np.float64)
        eq = ConvexHull(pts).equations
        keep = []
        for e in eq:
            if not any(np.abs(e - k).max() < 2e-3 for k in keep):
                keep.append(e)
        eq = np.array(keep)
        self.N, self.o, self.r, self.line, self.lw = eq[:, :3].astype(F), eq[:, 3].astype(F), r, line, lw
        t = np.clip(.5 + .85 * (eq[:, :3] @ SUN), 0, 1)
        lo, mid, hi = (hexc(c) for c in tones)
        self.col = np.where(t[:, None] < .5, lo + (mid - lo) * (t[:, None] / .5), mid + (hi - mid) * ((t[:, None] - .5) / .5)).astype(F)
        self.c = pts.mean(0)

    def E(self, P):
        return P @ self.N.T + self.o

    def d(self, P):
        return self.E(P).max(1) - self.r

    def paint(self, P, extra=None):
        E = self.E(P)
        i = E.argmax(1)
        pt = Paint(len(P), self.col[i], GL)
        if extra:
            extra(pt, P, i, self.N[i])
        if len(self.o) > 1:
            Es = np.partition(E, -2, axis=1)
            gap = Es[:, -1] - Es[:, -2]
            pt.lay(self.line * np.clip(1.5 - gap / self.lw, 0, 1), LINE, GL)
        return pt.c


def prism(a, b, ra, rb, n=3, turn=0.0, flat_=1.0):
    """Corner points of a folded limb: a ring of n corners round a, another round b."""
    a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
    ax = (b - a) / np.linalg.norm(b - a)
    u = np.cross(ax, [0, 1.0, 0])
    if np.linalg.norm(u) < 1e-3:
        u = np.array([1.0, 0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(ax, u)
    out = []
    for c, r in ((a, ra), (b, rb)):
        for k in range(n):
            th = turn + k * math.tau / n
            out.append(c + r * (math.cos(th) * u + flat_ * math.sin(th) * v))
    return out


def build(kind="origamouse", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    up, L, hs, th = K["up"], K["long"], K["head"], K["thin"]
    CC, RC = np.array([0, 0, .52 + up]), np.array([0, L, .50 + up])
    CR, RR = np.array([.29, .31, .28]), np.array([.26, .27, .25])
    HR = np.array([.40, .37, .36]) * hs
    N0 = CC + np.array([0, -.16, .14])
    HC = N0 + np.array([0, -.20 - .10 * K["neck"], .34 * hs + K["neck"]])
    m.HC, m.CC, m.RC = HC, CC, RC
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", (CC + RC) / 2)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs
    B("jaw", "head", jp)
    tl = K["tail"]
    tail0 = RC + np.array([0, .30, .06])
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut", jaw=0.0)
    lynx, drake, mouse = kind == "origaminx", kind == "foldrake", kind == "origamouse"

    def add(tag, fold, extra=None, k=.010, soft=.004):
        A(tag, fold.d, (lambda P, fold=fold, extra=extra: fold.paint(P, extra)), k=k, soft=soft)
        return fold

    def body_w(P):
        t = np.clip((P[:, 1] - CC[1]) / max(L, 1e-3), 0, 1)
        t = t * t * (3 - 2 * t)
        return {"chest": 1 - t, "hips": t}

    def writing(pt, P, i, n):
        """The letter it was folded from: ruled lines and a few words of handwriting, on the faces that look outwards."""
        side = np.abs(n[:, 0]) > .45
        v = (P[:, 2] * .92 + P[:, 1] * .38) / .058
        row = np.floor(v)
        y = v - row - .5
        u = P[:, 1] * .92 - P[:, 2] * .38
        words = np.sin(u * 9.0 + row * 2.4) > -.55  # gaps between the words
        wave = .16 * np.sin(u * 150 + row) * np.sin(u * 47 + row * 1.7)
        pt.lay(.55 * side * words * np.clip(1.4 - np.abs(y - wave) / .075, 0, 1), BLUE, GL)

    def stamp(pt, P, i, n):
        """The folder's red seal, on each flank."""
        c = (CC + RC) / 2 + np.array([0, .04, .02])
        q = P - c
        on = np.abs(n[:, 0]) > .35
        u, v = q[:, 1], q[:, 2]
        box_ = np.maximum(np.abs(u), np.abs(v)) - .062
        pt.lay(.9 * on * edge(np.abs(box_) - .010, .004), RED, GL)
        mark = np.minimum(np.minimum(np.abs(u) - .008, np.abs(v - .022) - .008), np.abs(v + .022) - .008)
        pt.lay(.9 * on * edge(np.maximum(mark, box_ + .016), .004), RED, GL)

    def body_extra(pt, P, i, n):
        if K["write"]:
            writing(pt, P, i, n)
        if lynx:  # a lynx's spots, dabbed on in ink
            sp = hsh(P, 11.0) * hsh(P[:, [2, 0, 1]], 7.0)
            pt.lay(.55 * (np.abs(n[:, 0]) > .3) * np.clip((sp - .30) / .06, 0, 1), LINE, GL)
        stamp(pt, P, i, n)
        if drake:  # a pleated chest of old tan pages
            under = (n[:, 2] < -.2) | ((n[:, 1] < -.5) & (P[:, 2] < CC[2] + .05))
            pt.lay(.85 * under, TAN, GL)
            pt.lay(.6 * under * np.clip(1.5 - np.abs(((P[:, 1] + P[:, 2] * .6) / .07) % 1 - .5) / .08, 0, 1), TAN2, GL)

    fat = K["fat"]
    w = .27 * th * fat
    body = [(0, -.32, .00), (0, -.10, .30 * fat), (0, L + .06, .27 * fat), (w, -.02, .03), (-w, -.02, .03), (w * .95, L + .02, .0), (-w * .95, L + .02, .0),
            (.17 * fat, -.16, -.24), (-.17 * fat, -.16, -.24), (.17 * fat, L + .12, -.23), (-.17 * fat, L + .12, -.23), (0, L + .34, .06)]
    add(body_w, Fold(np.array(body) + CC), body_extra)
    # the neck: a folded collar from the chest to the head
    add("neck", Fold(prism(N0 + np.array([0, .06, -.10]), HC + np.array([0, .12, -.14]) * hs, .25 * (hs * .5 + .5), .19 * (hs * .5 + .5), 4, .78)), k=.02)

    # the head: a folded muzzle coming to a point, wide cheeks, a flat brow
    mz = K["muz"]

    def head_extra(pt, P, i, n):
        a, b = hb.ab(P)
        for s in (-1, 1):
            pt.lay(.85 * edge(ell2(a, b, s * .30 * hs, -.13 * hs, .072 * hs, .046 * hs), .02), PINK, GL)
        pt.lay(edge(line2(np.abs(a), b, SMILE) - .008 * hs), INK, GL)  # a small inked smile
    SMILE = curve2([(0, -.165 * hs), (.045 * hs, -.172 * hs), (.085 * hs, -.152 * hs), (.108 * hs, -.118 * hs)])
    hp = [(0, -.36 - .22 * mz, -.11), (0, .02, .40), (0, .37, .06), (.41, .03, -.05), (-.41, .03, -.05), (.21, -.25, .23), (-.21, -.25, .23), (0, -.14, -.31), (.25, .08, -.27), (-.25, .08, -.27),
          (.13, -.30 - .10 * mz, -.02), (-.13, -.30 - .10 * mz, -.02)]
    add("head", Fold(HC + np.array(hp) * hs), head_extra, k=.02)
    nose = HC + np.array([0, -.36 - .22 * mz, -.105]) * hs
    A("head", lambda P: ellipsoid(P, nose, np.array([.048, .040, .040]) * hs, I), flat("#ff8fa9" if mouse else "#3a2a2c", .55), k=.01, soft=.002, over=True)
    # the jaw: a small folded flap under the muzzle
    J = Frame(jp, rot(pitch=OPEN))
    jl = (nose[1] - jp[1]) * .80
    jw = .085 * hs
    inside = "#c2475a"

    def jaw_paint(P, jf=None):
        c = jf.paint(P)
        if f.get("jaw", 0) > .08:
            q = J.local(P)
            pt = Paint(len(P), c[:, :3], GL)
            pt.lay(edge(-(q[:, 2] + .012 * hs), .006), inside, GL)
            return pt.c
        return c
    jf = Fold([J.to_world(p) for p in ((jw, .02, -.01 * hs), (-jw, .02, -.01 * hs), (0, jl, .0), (0, jl * .35, -.050 * hs), (jw * .7, .04, -.04 * hs), (-jw * .7, .04, -.04 * hs))])
    A("jaw", jf.d, lambda P: jaw_paint(P, jf), k=.008, soft=.004)
    m.jaw_tip = J.to_world((0, jl * .8, 0))
    m.mouth_at = nose + np.array([0, .16 * hs, -.08 * hs])
    for s in (-1, 1):
        _eye(m, hb, s, .225 * hs, .045 * hs, .100 * hs, .122 * hs, P2)
    # ears
    m.ears = {}
    for s in (-1, 1):
        if mouse:  # big round mouse ears, folded as kites
            er = HC + np.array([s * .22, .08, .30]) * hs
            pts = [(s * -.10, 0, -.02), (s * .17, 0, -.10), (s * .36, .02, .20), (s * .25, .03, .47), (s * .02, .03, .40), (s * .13, .11, .16)]
        elif lynx:  # tall pointed ears
            er = HC + np.array([s * .20, .08, .32]) * hs
            pts = [(s * -.10, 0, -.02), (s * .15, 0, -.06), (s * .13, .03, .58), (s * .03, .10, .12)]
        else:  # the dragon's ears are small fins low behind its cheeks
            er = HC + np.array([s * .36, .20, -.04]) * hs
            pts = [(0, -.06, -.05), (0, .08, -.08), (s * .16, .16, .08), (s * .02, .08, .04)]
        pts = er + np.array(pts) * hs
        tip = pts[np.argmax(pts[:, 2])]

        def ear_extra(pt, P, i, n, er=er, tip=tip):
            front = n[:, 1] < -.4
            t = (P[:, 2] - er[2]) / max(tip[2] - er[2], 1e-3)
            pt.lay(.9 * front * np.clip((t - .08) / .1, 0, 1) * np.clip((.86 - t) / .1, 0, 1), PINK, GL)
            if lynx:
                pt.lay(np.clip((t - .80) / .06, 0, 1), INK, GL)  # ink-dipped tufts
        B(f"ear{s}", "head", er)
        add(f"ear{s}", Fold(pts), ear_extra, k=.012)
        m.ears[s] = (er, tip)
    if lynx:  # the cheek ruff: a folded point each side
        for s in (-1, 1):
            add("head", Fold(HC + np.array([(s * .30, -.02, -.02), (s * .36, .12, -.20), (s * .62, .06, -.26), (s * .34, .16, -.02)]) * hs), k=.012)
    if drake:  # two folded horns, and a row of small folded plates down the neck and back
        for s in (-1, 1):
            add("head", Fold(HC + np.array([(s * .10, .10, .30), (s * .26, .10, .26), (s * .18, .26, .28), (s * .27, .44, .72)]) * hs, tones=(TAN2, TAN, P1)), k=.012)
        for j, t in enumerate(np.linspace(.25, 1.0, 3)):
            c = CC + np.array([0, -.06 + t * (L + .10), (.285 - .02 * t) * K["fat"]])
            add(body_w, Fold(c + np.array([(0, -.12, -.04), (0, .13, -.04), (.05, .0, -.04), (-.05, 0, -.04), (0, .08, .20)]), tones=(TAN2, TAN, P1)), k=.008)
    # the tail
    if mouse:  # a long thin folded strip, curling up
        tp = [tail0 + np.array(p) * tl for p in ((0, -.04, 0), (0, .26, -.06), (.05, .50, .08), (.12, .60, .34))]
        tr = [.040, .034, .028, .012]
    elif lynx:  # a short folded bob, ink at its tip
        tp = [tail0 + np.array(p) for p in ((0, -.04, 0), (0, .12, .08), (0, .20, .20))]
        tr = [.070, .062, .020]
    else:  # a long tail in folds, a diamond at its end
        tp = [tail0 + np.array(p) for p in ((0, -.06, -.02), (0, .30, -.08), (.06, .62, -.02), (.16, .88, .16))]
        tr = [.115, .085, .055, .030]
    B("tail1", "hips", tp[0] + np.array([0, .04, 0]))
    B("tail2", "tail1", tp[len(tp) // 2])

    def tail_extra(pt, P, i, n):
        if lynx:
            pt.lay(np.clip((P[:, 2] - tp[-1][2] + .07) / .03, 0, 1), INK, GL)
    for j in range(len(tp) - 1):
        add("tail1" if j < len(tp) // 2 else "tail2", Fold(prism(tp[j], tp[j + 1], tr[j], tr[j + 1], 3, .5)), tail_extra, k=.012)
    if drake:
        e = tp[-1]
        add("tail2", Fold(e + np.array([(0, -.04, -.02), (.02, .10, .22), (.12, .26, .10), (.10, .10, -.06), (.03, .08, .06), (.11, .10, .08)]), tones=(TAN2, TAN, P1)), k=.012)
    # wings (the dragon): a folded fan of three panels, the middle one of old tan paper
    if K["wings"]:
        m.wing = {}
        for s in (-1, 1):
            r0 = CC + np.array([s * .14, .10, .26 * K["fat"]])
            el = r0 + np.array([s * .50, .10, .50])
            B(f"wingA{s}", "chest", r0)
            B(f"wingB{s}", f"wingA{s}", el)
            t1, t2, t3 = el + np.array([s * .50, .16, .34]), el + np.array([s * .46, .62, -.22]), r0 + np.array([s * .22, .80, -.06])

            def sheet(pts, th_=.014):
                pts = np.array(pts)
                nn = np.cross(pts[1] - pts[0], pts[2] - pts[0])
                nn /= np.linalg.norm(nn)
                return np.concatenate([pts + nn * th_, pts - nn * th_])
            add(f"wingA{s}", Fold(prism(r0 - np.array([s * .05, 0, .04]), el, .075, .05, 3, .5)), k=.012)
            add(f"wingA{s}", Fold(sheet([r0, el, t3])), k=.008)
            add(f"wingB{s}", Fold(sheet([el, t1, t2]), tones=(TAN2, TAN, "#f8ddb0")), k=.008)
            add(f"wingB{s}", Fold(sheet([el, t2, t3])), k=.008)
            m.wing[s] = (r0, el)
    # legs: slim folded points
    m.legs = {}
    lw = (.5 + .5 * th) * (1.0 + .5 * max(K["up"], 0)) * (.85 + .15 * fat)
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .165 * th * fat, -.10, -.10])
            E = np.array([S[0] + s * .012, S[1] + .045, .075 + (S[2] - .075) * .52])
            Wp = np.array([S[0] + s * .012, S[1] + .0, .075])
            ra = (.160 * lw, .122 * lw, .090 * lw)
        else:
            S = RC + np.array([s * .165 * th * fat, .0, -.08])
            E = np.array([S[0] + s * .02, S[1] - .075, .075 + (S[2] - .075) * .50])
            Wp = np.array([S[0] + s * .02, S[1] + .055, .075])
            ra = (.165 * lw, .125 * lw, .090 * lw)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        add(n1, Fold(prism(S + np.array([0, 0, .0]), E, ra[0], ra[1], 3, -.5 if g == "f" else 2.6)), k=.02)
        add(n2, Fold(prism(E, Wp, ra[1], ra[2], 3, -.5 if g == "f" else 2.6)), k=.012)
        pc = Wp + np.array([0, 0, -.045])
        add(n3, Fold(pc + np.array([(.10 * lw, .07, -.03), (-.10 * lw, .07, -.03), (0, -.21, -.03), (0, .0, .08)])), k=.012)  # a folded triangle of a foot
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    top = HC[2] + .95 * hs
    lo = np.array([-.85 - .9 * K["wings"], HC[1] - HR[1] - .30 * hs * mz - .25, -.03])
    hi = np.array([.85 + .9 * K["wings"], max(p[1] for p in tp) + .45 + .3 * K["wings"], max(top, CC[2] + 1.45 * K["wings"]) + .12])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((CC[1] + RC[1]) / 2)
    return m


def pose(m, p=None):
    """quad.py's pose, with the wings turned afterwards and the paint told how far the mouth is open."""
    p = p or {}
    jaw = p.get("jaw")
    m.face["jaw"] = (.55 if p.get("mouth", "shut") == "open" else 0.0) if jaw is None else jaw
    if not m.K["wings"]:
        return quad.pose(m, p)
    V, A = quad.pose(m, dict(p, ground=False))
    G = m.G
    for s in (-1, 1):
        lift, fold = p.get("wings", {}).get(s, (0, 0))
        Rc = G["chest"][0]
        Ra = Rc @ R3(yaw=-s * fold * .9, roll=-s * lift)
        m.rehang(G, f"wingA{s}", Ra, (f"wingB{s}",))
        m.rehang(G, f"wingB{s}", Ra @ R3(yaw=-s * fold * .8, roll=-s * lift * .6))
    V, A = m.skin(G)
    m.dz = 0.0
    if p.get("ground", True):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
