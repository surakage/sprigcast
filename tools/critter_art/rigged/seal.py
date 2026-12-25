"""Frostlet (116) and Glaciseal (117): a seal pup like a snowball, and the grey seal it grows into, carrying a small
iceberg on its back. A big round head set straight into a plump teardrop body, big low dark eyes, a short pale
muzzle with whisker dots, two front flippers, two hind flippers. White fluffy pup fur on Frostlet, short sleek fur on
Glaciseal, clear hard ice. It lies on its belly as a seal does and never stands upright.

Rig: body (root) - chest - head; body - hips - tail - two hind flippers; each front flipper turns at the shoulder and
bends half way along; the iceberg rides the body. pose(m, p) keys (all turns in radians, "up" is positive):
  root (x, y, z, yaw, pitch, roll); chest (yaw, up, roll) the front end lifting off the floor; head (yaw, up, tilt);
  hips (yaw, up); tail (yaw, up); hf {s: (spread, up)}; fl {s: (forward, up, bend)}; ground; look, blink, eyes, mouth."""
import math
import numpy as np
from model import *

PINK = "#f2a0ae"
SHAPES = {"shut": [(-.7, .05), (-.35, -.17), (0, -.24), (.35, -.17), (.7, .05)], "happy": [(-.7, -.22), (-.35, .10), (0, .20), (.35, .10), (.7, -.22)],
          "hurt": [(.62, .48), (-.5, 0), (.62, -.48)], "out": [(-.5, .5), (.5, -.5), (0, 0), (-.5, -.5), (.5, .5)]}
KINDS = {
    # coat, belly, flipper, spots; head size; body length; fur; drawn size in the app's frame
    "frostlet": dict(coat="#f4f7fb", belly="#ffffff", flip="#c3cfdc", spot=None, head=1.0, long=.86, ice=False, fur={"length": .034, "count": 16000, "kids": 16}, scale=1.2),
    "glaciseal": dict(coat="#8ea3b8", belly="#e6edf4", flip="#6d8298", spot="#71879d", head=.92, long=1.22, ice=True, fur={"length": .016, "count": 16000, "kids": 12}, scale=1.12),
}


def hsh(P, k=37.0):
    q = P * k
    return (np.sin(q[:, 0] * 1.7 + np.sin(q[:, 1] * 2.3)) * np.sin(q[:, 1] * 1.9 + np.sin(q[:, 2] * 2.9)) * np.sin(q[:, 2] * 2.1 + np.sin(q[:, 0] * 1.3))).astype(F)


def build(kind="frostlet", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    hs, L = K["head"], K["long"]
    HR = np.array([.50, .46, .45]) * hs
    HC = np.array([0, -.36, .13 + HR[2]])
    TC, TR = np.array([0, .32 * L, .37]), np.array([.47, .66 * L, .37])
    tail0, tail1 = np.array([0, .86 * L, .28]), np.array([0, 1.20 * L, .17])
    m.HC, m.TC = HC, TC
    B = m.bone
    B("body", None, TC)
    B("chest", "body", (0, .12 * L, .30))
    B("head", "chest", (0, -.16, .42))
    B("hips", "body", (0, .58 * L, .30))
    B("tail", "hips", tail0)
    hb = Ball(I, HC, HR)
    bb = Ball(I, TC, TR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.058, -.215), (-.030, -.238), (0, -.218), (.030, -.238), (.058, -.215)])
    coat, belly = K["coat"], K["belly"]

    def spots(pt, P, amt=1.0):
        if K["spot"]:
            n = hsh(P, 9.0) * hsh(P[:, [1, 2, 0]], 13.0)
            pt.lay(amt * .8 * np.clip((n - .22) / .10, 0, 1), K["spot"])
        return pt

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), coat)
        if K["spot"]:
            spots(pt, P, np.clip((b - .05) / .15, 0, 1) * np.clip((x - .2) / .2 + (b - .2) / .1, 0, 1))
            pt.lay(edge(smin(ell2(x, b, 0, -.26, .34, .20), ell2(x, b, 0, -.10, .16, .12), .08), .04), belly)  # pale face and chin
        pt.lay(edge(ell2(x, b, 0, -.215, .185, .105), .03), "#ffffff" if not K["spot"] else belly)
        pt.lay(.8 * edge(ell2(x, b, .40, -.17, .090, .058), .035), PINK)
        for (dx, dz) in ((.085, -.185), (.125, -.215), (.085, -.245)):  # whisker dots
            pt.lay(edge(ell2(x, b, dx, dz, .011, .011), .004), "#59626f")
        pt.lay(edge(ell2(x, b, .245, .235, .028, .020, -.3), .006), "#59626f" if not K["spot"] else "#4f6276")  # the pup's brow spots
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.245, .052, .056), b + .212)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.282, .032, .022), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .009), "#3a3440")
        return pt.c

    def body_paint(P):
        pt = Paint(len(P), coat)
        low = np.clip((.30 - P[:, 2]) / .22, 0, 1)
        spots(pt, P, 1 - low)
        pt.lay(low * (.9 if K["spot"] else .0), belly)
        if not K["spot"]:
            pt.lay(.35 * np.clip((.16 - P[:, 2]) / .14, 0, 1), "#dbe5ef")  # a little cool shade under the white pup
        return pt.c

    def body_w(P):
        y = P[:, 1] / L
        ch = np.clip((.30 - y) / .34, 0, 1)
        hp = np.clip((y - .40) / .34, 0, 1)
        return {"chest": ch, "hips": hp, "body": np.clip(1 - ch - hp, 0, 1)}

    A = m.add
    A(body_w, lambda P: ellipsoid(P, TC, TR, I), body_paint)
    A("tail", lambda P: cone(P, tail0, tail1, .25, .12, (1, 1, .85)), body_paint, k=.16)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.20)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, HC + np.array([s * .25, -.14, -.13]) * hs, np.array([.27, .27, .22]) * hs, I), head_paint, k=.2)
    A("head", lambda P: ellipsoid(P, HC + np.array([0, -.425, -.105]) * hs, np.array([.17, .105, .10]) * hs, I), head_paint, k=.10)
    A("head", lambda P: ellipsoid(P, HC + np.array([0, -.528, -.058]) * hs, np.array([.050, .034, .034]) * hs, I), flat("#241f2b", .7), k=.012, soft=.002, over=True)
    m.sc.short.append((hb.at(0, -.18), .17 * hs))
    for s in (-1, 1):
        _eye(m, hb, s, .262 * hs, .015, .128 * hs, .152 * hs, coat)
    flip = K["flip"]

    def flip_paint(root, d):
        def paint(P):
            t = np.clip((P - root) @ d / .25, 0, 1)
            return Paint(len(P), coat).lay(t, flip).c
        return paint
    m.fl, m.hf = {}, {}
    for s in (-1, 1):
        # a front flipper: a short arm out and down from the shoulder, then a flat paddle swept back, its edge to the floor
        S = np.array([s * .40, -.02 + .02 * L, .24])
        M = np.array([s * .60, .06, .095])
        T = np.array([s * .76, .30, .055])
        B(f"fl{s}", "chest", S)
        B(f"ft{s}", f"fl{s}", M)
        d1 = (M - S) / np.linalg.norm(M - S)
        A(f"fl{s}", lambda P, S=S, M=M: cone(P, S, M, .125, .105, (1, 1, .7)), flip_paint(S, d1), k=joint(S, .12, .16, .02))
        A(f"ft{s}", lambda P, M=M, T=T: cone(P, M, T, .115, .085, (1, 1, .42)), flat(flip), k=.05)
        m.fl[s] = (S, M, T)
        m.sc.short.append((T, .14))
        # a hind flipper: a flat fan behind the tail, toes out
        hb0 = tail1 + np.array([s * .05, -.02, 0])
        ht = tail1 + np.array([s * .22, .30, -.03])
        B(f"hf{s}", "tail", hb0)
        A(f"hf{s}", lambda P, a=hb0, b=ht: cone(P, a, b, .085, .125, (1, 1, .40)), flat(flip), k=.07)
        m.hf[s] = (hb0, ht)
        m.sc.short.append((ht, .16))
    if K["ice"]:
        # the iceberg: three clear hard shards standing in a hollow of fur on its back
        B("ice", "body", TC + np.array([0, .05, TR[2] * .8]))
        base = TC + np.array([0, .10, TR[2] * .86])
        for j, (dx, dy, h, w, tilt, yaw) in enumerate(((.0, .0, .50, .15, .10, .3), (-.17, .14, .32, .12, -.28, -.4), (.16, .16, .26, .105, .30, .9), (.02, -.19, .22, .09, .12, 1.3))):
            fr = Frame(base + np.array([dx, dy, 0]), rot(yaw=yaw, roll=tilt))

            def ice_paint(P, fr=fr, h=h):
                q = fr.local(P)
                pt = Paint(len(P), "#bfe3f4", .55)
                pt.lay(np.clip(q[:, 2] / h, 0, 1) * .7, "#eefaff", .55)
                pt.lay(.5 * edge(np.abs(q[:, 0] + q[:, 1] * .5) - .012, .006), "#ffffff", .6)  # a bright seam down each shard
                return pt.c
            # a shard: a tall block pinched to a slanted peak
            A("ice", lambda P, fr=fr, h=h, w=w: np.maximum(box(P, (0, 0, h * .5), (w, w * .85, h * .5), fr, r=.012),
                                                            (fr.local(P) @ np.array([.75, .2, .63], F)) - h * .62), ice_paint, k=.012, soft=.003)
        m.sc.short.append((base, .30))
    lo = np.array([-1.05, HC[1] - HR[1] - .25, -.03])
    hi = np.array([1.05, tail1[1] + .55, max(HC[2] + HR[2] + .2, 1.5 if K["ice"] else 0)])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((m.V[:, 1].min() + m.V[:, 1].max()) / 2)
    return m


def joint(S, k0=.12, r=.17, k1=.004):
    S = np.asarray(S, F)
    return lambda P: k1 + k0 * np.exp(-(np.linalg.norm(P - S, axis=1) / r) ** 2)


def _eye(m, hb, s, a, b, rx, rz, lidc):
    """The raccoon's eye, seated on the real surface: dark, a deep blue-brown iris, one clear highlight and a small second one."""
    lo, hi = .6, 1.6
    for _ in range(24):
        k = (lo + hi) / 2
        if m.sc.field(np.asarray([hb.at(s * a, b, k)], F))[0] < 0:
            lo = k
        else:
            hi = k
    E = hb.frame(s * a, b, k=lo * .985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((E.to_world((0, 0, 0)), rz * 1.5))
    top, bot, lid = hexc("#141018"), hexc("#4a3a36"), hexc(lidc)

    def paint(P):
        q = E.local(P)
        u, v = q[:, 0] / rx, q[:, 2] / rz
        pt = Paint(len(P), "#100d12", .45)
        lx, lz = f["look"]
        cu, cv = lx * .13 - s * .03, -.02 + lz * .13
        r = np.hypot(u - cu, v - cv)
        t = np.clip((v - cv + .85) / 1.4, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        pt.lay(edge((r - .88) * rx), top * t + bot * (1 - t))
        pt.lay(edge((r - .56) * rx), "#050406")
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .26) * rx), "#ffffff", .2)
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .34) - .11) * rx), "#f2f6ff", .2)
        how = f["eyes"]
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx, .012), lid, 0.0)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#2a2a36", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#2a2a36", 0.0)
        return pt.c
    m.add("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


def R3(yaw=0.0, pitch=0.0, roll=0.0):
    return rot(yaw=yaw, pitch=pitch, roll=roll).astype(np.float64)


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    cy, cu, cr = g("chest", (0, 0, 0))
    hy, hu, ht = g("head", (0, 0, 0))
    py, pu = g("hips", (0, 0))
    ty, tu = g("tail", (0, 0))
    local = {"body": np.eye(3), "chest": R3(cy, -cu, cr), "head": R3(hy, -hu, ht), "hips": R3(py, pu, 0), "tail": R3(ty, tu, 0), "ice": np.eye(3)}
    for s in (-1, 1):
        sp, up = g("hf", {}).get(s, (0, 0))
        local[f"hf{s}"] = R3(yaw=-s * sp, pitch=up)
        fw, lu, bd = g("fl", {}).get(s, (0, 0, 0))
        local[f"fl{s}"] = R3(yaw=-s * fw) @ R3(roll=-s * lu)
        local[f"ft{s}"] = R3(roll=-s * bd)
    Rr = R3(yaw, pitch, roll)
    c = m.TC * [1, 1, 0] + [0, 0, .05]  # it turns and rolls about its belly
    G = m.fk(local, (Rr, np.array([x, y, z]) + c - Rr @ c))
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    if g("ground", True):
        V[:, 2] += m.floor - V[:, 2].min()
    return V, A
