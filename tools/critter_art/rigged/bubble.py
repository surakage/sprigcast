"""Bubblit (61), Bubblefin (62) and Cloudbreach (63): a tiny sky-blue fish that floats through the air inside a bubble,
the fish that wears its bubble as a helmet and walks on two fin feet, and the sky whale it grows into, swimming over
its own little raincloud. One critter growing up: the same blue back and pale belly, the same round face with pink
cheeks, the same coral fins.

A rig of its own. Bones: body, tail (the back third bends), fluke (the tail fin), fin-1/fin1, dorsal, and by kind
leg-1/leg1 (Bubblefin), cloud and spout (Cloudbreach). The bubble is not sculpted: it is a clear ball drawn over the
finished picture (bubble_over), from m.bub = (centre, radius, strength) that pose() leaves behind.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll) about the middle of the body; tail (yaw, pitch); fluke (yaw, pitch);
  fins {s: (flap, sweep)}; dorsal lean; legs {s: (swing, lift)}; cloud (dx, dy, dz, squash); bubble (dx, dy, dz, size,
  strength 0..1); ground (stand on the lowest point); look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, R3, hsh, SHAPES

PINK, CORAL, CORAL2 = "#f79aa8", "#ff8f6b", "#ffc2a3"
KINDS = {
    "bubblit": dict(h=(.215, .275, .215), cz=.72, bubble=(0, .11, .0, .60), helmet=False, legs=False, whale=False, scale=1.42, face=1.42,
                    back="#62b8ec", belly="#eef8ff", fur=None, grain=(80, .18)),
    "bubblefin": dict(h=(.27, .36, .28), cz=.45, bubble=(0, -.13, .03, .43), helmet=True, legs=True, whale=False, scale=1.36, face=1.30,
                      back="#55ace6", belly="#eef8ff", fur=None, grain=(80, .18)),
    "cloudbreach": dict(h=(.46, .64, .41), cz=1.02, bubble=None, helmet=False, legs=False, whale=True, scale=1.14, face=.92,
                        back="#4f9fdd", belly="#eef8ff", fur={"length": .030, "count": 14000, "kids": 16}, grain=(80, .18)),
}
REST = {}


def build(kind="bubblit", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    B, A = m.bone, m.add
    hx, hy, hz = K["h"]
    c = np.array([0, 0, K["cz"]])
    whale = K["whale"]
    m.c = c
    HC = c + np.array([0, -.30 * hy, 0])
    hb = Ball(I, HC, np.array([hx * .96, hy * .72, hz * .96]))
    m.HC, m.hb = HC, hb
    fs = hx / .50 * K["face"]
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    smile = curve2([(-.085 * fs, -.150 * fs), (-.045 * fs, -.185 * fs), (0, -.195 * fs), (.045 * fs, -.185 * fs), (.085 * fs, -.150 * fs)])
    back, belly = K["back"], K["belly"]

    def body(P):
        q = P - c
        t = np.clip(q[:, 1] / hy, 0, 1)
        k = 1 / (1 - .50 * t ** 1.5)
        Q = np.stack([q[:, 0] * k, q[:, 1], (q[:, 2] - .10 * hz * t * t * (1 if whale else 0)) * k], 1)
        return ellipsoid(Q, (0, 0, 0), (hx, hy, hz), I) / 1.5

    def skin(P, gloss=.16):
        q = P - c
        pt = Paint(len(P), back, gloss)
        line = -.18 * hz + .10 * hz * np.clip(q[:, 1] / hy, -1, 1)  # the belly line rises towards the tail
        pt.lay(np.clip((line - q[:, 2]) / (.10 * hz) + .5, 0, 1), belly)
        pt.c[:, :3] *= (1 + .05 * hsh(P, 6.0))[:, None]
        return pt, q

    def body_paint(P):
        pt, q = skin(P)
        a, b = hb.ab(P)
        front = q[:, 1] < .1 * hy
        if whale:  # grooves along the pale belly
            g = np.abs(((q[:, 0] / hx) * 4.5 + .5) % 1 - .5)
            pt.lay(np.clip((.10 - g) / .05, 0, 1) * np.clip((-.30 * hz - q[:, 2]) / (.08 * hz), 0, 1) * (q[:, 1] < .35 * hy) * .45, "#bcd9ee")
            # a few pale speckles on the back
            pt.lay(edge(.80 - hsh(P + 3.1, 9.0), .03) * (q[:, 2] > .35 * hz) * .7, "#9fd0f4")
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .34 * fs, -.11 * fs, .080 * fs, .052 * fs), .03) * .85 * front, PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.205 * fs, .058 * fs, .060 * fs), b + .165 * fs)
            pt.lay(edge(d) * front, "#4a2430", .0)
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.245 * fs, .034 * fs, .024 * fs), d)) * front, "#f08a96", .0)
        elif f["mouth"] == "o":
            pt.lay(edge(ell2(a, b, 0, -.185 * fs, .030 * fs, .034 * fs)) * front, "#4a2430", .0)
        else:
            pt.lay(edge(line2(a, b, smile) - .0095 * fs, .004) * front, "#2a4a6e")
        return pt.c

    B("body", None, c)
    TJ = c + np.array([0, .50 * hy, .03 * hz if whale else 0])
    B("tail", "body", TJ)

    def body_tag(V):
        w = np.clip(((V[:, 1] - c[1]) / hy - .30) / .55, 0, 1)
        w = w * w * (3 - 2 * w)
        return {"body": 1 - w, "tail": w}
    A(body_tag, body, body_paint, k=.01)
    # the tail stalk and its fin
    lift = .12 * hz if whale else 0
    T0, T1 = c + np.array([0, .78 * hy, lift * .6]), c + np.array([0, 1.22 * hy, lift * 1.6])
    A("tail", lambda P: cone(P, T0, T1, .34 * hz, .11 * hz + .02), lambda P: skin(P)[0].c, k=.05)
    B("fluke", "tail", T1)
    m.TJ, m.FJ = TJ, T1

    def fin_paint(base, tip, axis, at, ln):
        def paint(P):
            pt = Paint(len(P), base, .14)
            d = np.clip(np.linalg.norm(P - at, axis=1) / ln, 0, 1)
            pt.lay(d ** 1.5 * .7, tip)
            pt.lay(np.clip((np.abs(((P - at) @ axis / ln * 4.0 + .5) % 1 - .5) - .40) / .06, 0, 1) * .35 * (d > .25), "#ffffff")  # fin rays
            return pt.c
        return paint
    if whale:
        for s in (-1, 1):
            fr = Frame(T1 + np.array([s * .17, .13, .02]), rot(yaw=-s * .55))
            A("fluke", lambda P, fr=fr: ellipsoid(fr.local(P), (0, 0, 0), (.21, .13, .042), I), fin_paint(back, CORAL, np.array([1.0, 0, 0]), T1, .40), k=.04)
    else:
        for s in (-1, 1):
            fr = Frame(T1 + np.array([0, .10 * hy / .27, s * .085 * hz / .21]), rot(pitch=s * .62))
            A("fluke", lambda P, fr=fr: ellipsoid(fr.local(P), (0, 0, 0), (.030, .62 * hy, .34 * hz), I), fin_paint(CORAL, CORAL2, np.array([0, 0, 1.0]), T1, .75 * hy), k=.03)
    # side fins
    m.fins = {}
    for s in (-1, 1):
        at = c + np.array([s * hx * (.93 if whale else .90), -.05 * hy if not whale else -.12 * hy, -.38 * hz])
        ln = (.62 if whale else .52) * hy
        fr = Frame(at, rot(yaw=s * .35, roll=-s * (.55 if whale else .75)))
        col, tip = (back, CORAL) if whale else (CORAL, CORAL2)
        B(f"fin{s}", "body", at)
        A(f"fin{s}", lambda P, fr=fr, s=s, ln=ln: ellipsoid(fr.local(P), (s * ln * .5, .08 * hy, 0), (ln * .56, .26 * hy, .032), I), fin_paint(col, tip, np.array([0, 1.0, 0]), at, ln), k=.03)
        m.fins[s] = at
    # the back fin (a fish) or the spout (the whale)
    DJ = c + np.array([0, .08 * hy, hz * .93])
    B("dorsal", "body", DJ)
    if whale:
        SJ = c + np.array([0, -.22 * hy, hz * .97])
        B("spout", "body", SJ)
        for a in (-1, 0, 1):
            pts = [SJ, SJ + np.array([a * .05, 0, .13]), SJ + np.array([a * .15, 0, .21 if a == 0 else .17]), SJ + np.array([a * .21, 0, .12])][: 3 if a == 0 else 4]
            A("spout", lambda P, pts=pts: tube(P, pts, [.030, .032, .036, .030][: len(pts)]), flat("#d9f1ff", .5), k=.02)
        m.SJ = SJ
        A("dorsal", lambda P: ellipsoid(P, DJ + np.array([0, .30 * hy, -.06]), (.03, .09, .07), I), lambda P: skin(P)[0].c, k=.04)
    else:
        fr = Frame(DJ, rot(pitch=-.55))
        A("dorsal", lambda P: ellipsoid(fr.local(P), (0, .02, .04), (.030, .42 * hy, .40 * hz), I), fin_paint(CORAL, CORAL2, np.array([0, 0, 1.0]), DJ, .45 * hz), k=.03)
    m.DJ = DJ
    # Bubblefin's two fin feet
    m.legs = {}
    if K["legs"]:
        for s in (-1, 1):
            hip = c + np.array([s * .13, -.02, -.72 * hz])
            B(f"leg{s}", "body", hip)

            def leg(P, hip=hip, s=s):
                foot = np.array([hip[0] + s * .03, hip[1] - .07, .046])
                return smin(tube(P, [hip, np.array([hip[0] + s * .02, hip[1], .09])], [.070, .058]), ellipsoid(P, foot, (.105, .145, .044), I), .03)
            A(f"leg{s}", leg, fin_paint(CORAL, CORAL2, np.array([0, 1.0, 0]), hip, .30), k=.03)
            m.legs[s] = hip
    # Cloudbreach's raincloud, a piece of its own
    m.cloud = None
    if K.get("fur") and whale:
        CC = np.array([0, .02, .26])
        B("cloud", None, CC)
        puffs = [((-.36, -.20, .25), .21), ((.34, -.24, .24), .20), ((0, -.36, .27), .22), ((-.12, .08, .32), .25), ((.22, .12, .29), .23), ((-.40, .22, .23), .19),
                 ((.42, .30, .22), .18), ((.02, .42, .25), .21), ((-.20, -.05, .22), .20), ((.12, -.10, .34), .22)]

        def cloud(P):
            d = np.full(len(P), 9.0, F)
            for pc, r in puffs:
                d = smin(d, ellipsoid(P, np.array(pc) * [1.30, 1.25, 1.0], (r * 1.2, r * 1.2, r * .92), I), .05)
            return np.maximum(d, .045 - P[:, 2])  # a flat underside

        def cloud_paint(P):
            pt = Paint(len(P), "#ffffff", 0.0)
            pt.lay(np.clip((.26 - P[:, 2]) / .22, 0, 1) * .75, "#c9d8ec")
            return pt.c
        A("cloud", cloud, cloud_paint, k=.004)
        m.cloud = CC
    m.sc.short.append((hb.at(0, -.05 * fs), .40 * fs))
    for s in (-1, 1):
        _eye(m, hb, s, .225 * fs, .050 * fs, .112 * fs, .138 * fs, back)
    span = max(hx + .75 * hy, .95 if whale else .75) + .12
    m.box = (np.array([-span, -hy - .20, -.03]), np.array([span, 1.22 * hy + .62 * hy + .30, c[2] + hz + (.42 if whale else .30)]))
    m.build(m.box, h=.010, cache=cache)
    # the face stays whole: points of the front half of the body follow the body alone (thin fins must not pull the eyes)
    names = list(m.bones)
    es = [fn(m.V) for (kind_, fn, _p, _k, _s) in m.sc.ops if kind_ == "add"]
    own = np.argmin(np.stack(es, 1), axis=1)
    head = (own == 0) & (m.V[:, 1] < c[1] + .15 * hy)
    eyes = own >= len(es) - 2
    W = m.W.copy()
    W[head | eyes] = 0
    W[head | eyes, names.index("body")] = 1
    if "cloud" in names:  # the cloud is a piece of its own
        ci = names.index("cloud")
        mine = np.array([t == "cloud" for t in [tg for (k_, *_r), tg in zip(m.sc.ops, m.tags) if k_ == "add"]])[own]
        W[mine] = 0
        W[mine, ci] = 1
        W[~mine, ci] = 0
        W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
    m.W = W
    m.floor = float(m.V[:, 2].min())
    m.mid_y = 0.0
    m.bub = None
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    K, c = m.K, m.c
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    R0 = R3(yaw, pitch, roll)
    t0 = np.array([x, y, z]) + c - R0 @ c
    G = {"body": (R0, t0)}

    def child(name, parent, J, R):
        Rp, tp = G[parent]
        Rn = Rp @ R
        G[name] = (Rn, Rp @ J + tp - Rn @ J)
    ty, tp_ = g("tail", (0, 0))
    child("tail", "body", m.TJ, R3(yaw=ty, pitch=tp_))
    fy, fp = g("fluke", (0, 0))
    child("fluke", "tail", m.FJ, R3(yaw=fy, pitch=fp))
    for s in (-1, 1):
        flap, sweep = g("fins", {}).get(s, (0, 0))
        child(f"fin{s}", "body", m.fins[s], R3(yaw=s * sweep, roll=-s * flap))
        if s in m.legs:
            swing, lift = g("legs", {}).get(s, (0, 0))
            Rn = R3(yaw=yaw) @ R3(pitch=swing)  # the feet stay level whatever the body does
            J = m.legs[s]
            G[f"leg{s}"] = (Rn, R0 @ J + t0 + np.array([0, 0, lift]) - Rn @ J)
    child("dorsal", "body", m.DJ, R3(roll=g("dorsal", 0.0)))
    if "spout" in m.bones:
        child("spout", "body", m.SJ, R3(roll=g("spout", 0.0)))
    if m.cloud is not None:
        dx, dy, dz, sq = g("cloud", (0, 0, 0, 0))
        Rc = R3(yaw=yaw)
        S = np.diag([1 + .5 * sq, 1 + .5 * sq, 1 - sq])
        Rn = Rc @ S
        G["cloud"] = (Rn, np.array([x + dx, y + dy, dz]) + m.cloud * [1, 1, 0] - Rn @ (m.cloud * [1, 1, 0]))
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", False):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    m.bub = None
    if K["bubble"]:
        bx, by, bz, br = K["bubble"]
        dx, dy, dz, size, strength = g("bubble", (0, 0, 0, 1, 1))
        o = np.array([bx + dx, by + dy, bz + dz])
        cen = (R0 @ (c + o) + t0) if K["helmet"] else (c + o + np.array([x, y, z]))
        m.bub = (cen + np.array([0, 0, m.dz]), br * size, strength)
    return V, A


def bubble_over(img, cx, cy, rx, ry, strength=1.0):
    """Draw the clear bubble over an RGBA picture (uint8 array, changed in place): a faint blue film, a brighter rim,
    one long highlight up on the left and a small one down on the right."""
    if strength <= 0 or rx < 2:
        return img
    Hh, Ww = img.shape[:2]
    x0, x1, y0, y1 = max(0, int(cx - rx - 3)), min(Ww, int(cx + rx + 4)), max(0, int(cy - ry - 3)), min(Hh, int(cy + ry + 4))
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    u, v = (xx + .5 - cx) / rx, (yy + .5 - cy) / ry
    d = np.hypot(u, v)
    aa = np.clip((1 - d) * min(rx, ry) + .5, 0, 1)  # a soft edge one pixel wide
    film = .18 + .42 * np.clip(d, 0, 1) ** 5
    col = np.empty(u.shape + (3,), np.float32)
    col[...] = (.80, .93, 1.0)
    rim = np.clip(1 - np.abs(d - .955) / .045, 0, 1)
    film = np.maximum(film, .80 * rim)
    col += rim[..., None] * .12
    ang = np.arctan2(-v, u)
    arc = np.clip(1 - np.abs(d - .80) / .060, 0, 1) * np.clip(1 - np.abs(ang - 2.25) / .55, 0, 1) ** .7  # the long highlight
    dot = np.clip(1 - np.hypot(u - .50, v - .56) / .075, 0, 1)
    dot2 = np.clip(1 - np.hypot(u + .48, v + .62) / .050, 0, 1) * .0
    hi = np.clip(arc * 1.3 + dot + dot2, 0, 1)
    film = np.maximum(film, hi * .95)
    col = col * (1 - hi[..., None]) + hi[..., None]
    a = (film * aa * strength)[..., None]
    sub = img[y0:y1, x0:x1].astype(np.float32) / 255
    oa = a + sub[..., 3:4] * (1 - a)
    rgb = (col * a + sub[..., :3] * sub[..., 3:4] * (1 - a)) / np.maximum(oa, 1e-6)
    img[y0:y1, x0:x1] = (np.concatenate([rgb, oa], 2) * 255 + .5).clip(0, 255).astype(np.uint8)
    return img
