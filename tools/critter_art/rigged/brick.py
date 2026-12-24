"""Brickling (114) and Chimnipede (115): a little caterpillar made of warm bricks, and the long brick centipede it
grows into, with a smoking chimney on its head. One big round clay head with big low eyes, then a row of rounded
bricks with cream mortar between them, each brick on a pair of legs (short stubs on Brickling, long jointed legs on
Chimnipede). Body shape: low and long, as the real animal; it never stands upright.

Rig: the first brick (seg1) is the root; the head turns about the neck, each brick behind it about the joint in
front of it; every leg turns at its hip (and Chimnipede's at its knee); antennae, chimney smoke. pose(m, p) keys:
  root (x, y, z, yaw, pitch, roll) for the first brick; head (yaw, pitch, roll) absolute; segs [(yaw, pitch, roll)]
  absolute for bricks 2..n; gap [extra length at each joint behind the head, 0..]; neck (extra length);
  legs {(i, s): (swing, lift, knee)} (swing < 0 = foot forward, lift = foot out and up); ant (sway, lift);
  smoke (0..1 drift); ground (True = the lowest point is put back on the floor); face: look, blink, eyes, mouth."""
import math
import numpy as np
from model import *

BRICK, BRICK2, DARK, MORTAR, CREAM, PINK = "#c4553a", "#b04a33", "#7c3a2c", "#e4d6bd", "#f6e7d0", "#f2a0ae"
SHAPES = {"shut": [(-.7, .05), (-.35, -.17), (0, -.24), (.35, -.17), (.7, .05)], "happy": [(-.7, -.22), (-.35, .10), (0, .20), (.35, .10), (.7, -.22)],
          "hurt": [(.62, .48), (-.5, 0), (.62, -.48)], "out": [(-.5, .5), (.5, -.5), (0, 0), (-.5, -.5), (.5, .5)]}

KINDS = {
    # head radii, brick half sizes (x, y, z) from the front, gap between brick centres, leg reach, chimney
    "brickling": dict(head=(.47, .41, .43), segs=[(.29, .22, .23), (.26, .20, .21), (.22, .17, .175)], gap=.385, leg=.16, long=False, scale=1.45, chimney=False, ant=.11),
    "chimnipede": dict(head=(.50, .44, .46), segs=[(.31, .20, .24), (.30, .195, .235), (.29, .19, .23), (.27, .18, .215), (.25, .17, .20), (.22, .155, .18)],
                       gap=.355, leg=.25, long=True, scale=1.15, chimney=True, ant=.20),
}


def hsh(P, k=37.0):
    """Cheap smooth-ish noise for clay speckle."""
    q = P * k
    return (np.sin(q[:, 0] * 1.7 + np.sin(q[:, 1] * 2.3)) * np.sin(q[:, 1] * 1.9 + np.sin(q[:, 2] * 2.9)) * np.sin(q[:, 2] * 2.1 + np.sin(q[:, 0] * 1.3))).astype(F)


def clay(pt, P, amt=1.0):
    """Fired clay: slow colour drift from the kiln, fine pale sand grains and small dark pits."""
    drift = hsh(P, 6.0)
    fine = hsh(P, 140.0) * hsh(P[:, [1, 2, 0]], 173.0)
    pits = hsh(P[:, [2, 0, 1]], 61.0)
    pt.c[:, :3] *= (1 + amt * (.07 * drift + .10 * fine))[:, None]
    pt.lay(amt * .45 * np.clip((pits - .72) / .12, 0, 1), "#7a2f22")
    pt.lay(amt * .45 * np.clip((fine - .35) / .2, 0, 1), "#e9b08e")
    return pt


def build(kind="brickling", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    n = len(K["segs"])
    leg = K["leg"]
    hz = K["segs"][0][2] + leg  # body height off the floor
    # brick centres, from the front one back; the head sits in front and a little higher
    cs = [np.array([0, .0 + i * K["gap"], hz - .015 * i]) for i in range(n)]
    HR = K["head"]
    HC = np.array([0, cs[0][1] - K["segs"][0][1] - HR[1] * .72, HR[2] + .012 + (.10 if K['long'] else 0)])
    joints = [(cs[i] + cs[i + 1]) / 2 for i in range(n - 1)]
    neck = (cs[0] + HC) / 2 + np.array([0, 0, -.02])
    m.cs, m.HC, m.joints, m.neck = cs, HC, joints, neck
    B = m.bone
    B("seg1", None, cs[0])
    B("head", "seg1", neck)
    for i in range(1, n):
        B(f"seg{i + 1}", f"seg{i}", joints[i - 1])
    for s in (-1, 1):
        B(f"ant{s}", "head", HC + np.array([s * .17, -.12, HR[2] * .82]))
    B("smoke", "head", HC + np.array([0, .06, HR[2] + .3]))
    hb = Ball(I, HC, HR)
    m.hb = hb
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.052, -.200), (-.026, -.220), (0, -.202), (.026, -.220), (.052, -.200)])

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        R = hb.R
        nz = hsh(P)
        pt = clay(Paint(len(P), BRICK), P)
        # mortar courses round the back and top of the head, bricks staggered row to row
        back = 0.0
        row = np.floor((b + .5) / .17)
        rowd = np.abs(((b + .5) / .17 + .5) % 1 - .5) * .17
        col = (a / .26 + row * .5)
        cold = np.abs((col + .5) % 1 - .5) * .26
        pt.lay(back * edge(np.minimum(rowd, cold) - .012, .006), MORTAR)
        pt.lay(edge(ell2(x, b, 0, -.205, .17, .11), .025), CREAM)  # a soft pale muzzle
        pt.lay(.75 * edge(ell2(x, b, .37, -.15, .085, .055), .035), PINK)
        pt.lay(edge(ell2(a, b, 0, -.150, .034, .022), .006), DARK)  # a tiny nose bump mark
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.228, .050, .052), b + .200)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.262, .030, .022), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .009), "#3a2430")
        return pt.c

    jy = [cs[0][1] - K['segs'][0][1] + .0] + [j[1] for j in joints]

    def seg_paint(c, h, i):
        def paint(P):
            q = P - c
            nz = hsh(P)
            pt = Paint(len(P), BRICK2 if (np.round(c[1] / K["gap"]) % 2) else BRICK)
            clay(pt, P)
            # a frog line round the middle of the brick's side and cream mortar at both ends
            pt.lay(edge(np.abs(P[:, 1] - jy[i]) - .026, .008) * (1 + .25 * hsh(P, 90.0)), MORTAR)  # mortar where it meets the brick (or the head) in front
            pt.lay(.55 * edge(q[:, 2] + h[2] * .55, .05), "#e3a07c")  # paler underneath
            return pt.c
        return paint

    A = m.add
    m.sc.short.append((hb.at(0, -.16), .15))
    hbx = np.array(HR) * .93
    A("head", lambda P: .55 * ellipsoid(P, HC, HR, I) + .45 * box(P, HC, hbx, None, r=min(hbx) * .72), head_paint, k=.05)
    A("head", lambda P: ellipsoid(P, HC + np.array([0, -HR[1] * .78, -HR[2] * .38]), (.15, .10, .095), I), head_paint, k=.12)  # the muzzle
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, HC + np.array([s * HR[0] * .45, -HR[1] * .30, -HR[2] * .42]), (HR[0] * .55, HR[1] * .55, HR[2] * .45), I), head_paint, k=.18)
        _eye(m, hb, s, .245 * HR[0] / .47, .0, .135 * HR[0] / .47, .162 * HR[0] / .47)
    for i in range(n):
        h = K["segs"][i]
        c = cs[i]
        A(f"seg{i + 1}", lambda P, c=c, h=h: box(P, c, h, None, r=min(h) * .62), seg_paint(c, h, i), k=.075 if i else .07)
    # antennae: thin soft stalks with a round bead, swept up and back
    for s in (-1, 1):
        root = HC + np.array([s * .17, -.12, HR[2] * .82])
        L = K["ant"]
        pts = [root, root + np.array([s * .05, -.03, L * .6]), root + np.array([s * .12, .02, L])]
        A(f"ant{s}", lambda P, pts=pts: tube(P, pts, [.030, .024, .020], .02), flat(DARK), k=.035)
        A(f"ant{s}", lambda P, e=pts[-1]: ellipsoid(P, e, (.045, .045, .045)), flat(BRICK), k=.02)
    if K["chimney"]:
        ch = HC + np.array([.10, .10, HR[2] * .80])
        top = ch + np.array([0, 0, .30])

        def ch_paint(P):
            q = P - ch
            pt = Paint(len(P), "#a84a35").lay(edge(np.abs(((q[:, 2] / .075) % 1) - .5) * -.075 + .03, .006), MORTAR)
            pt.lay(edge(.05 - (q[:, 2] - .25)), "#5e2a22")  # the dark collar at the top
            return pt.c
        A("head", lambda P: box(P, ch + np.array([0, 0, .15]), (.10, .10, .17), None, r=.035), ch_paint, k=.07)
        A("head", lambda P: box(P, top - np.array([0, 0, .02]), (.125, .125, .04), None, r=.02), flat("#8e3e2e"), k=.01)
        m.cut(lambda P: box(P, top + np.array([0, 0, .03]), (.065, .065, .06), None, r=.02), k=.01)
        for j, (dz, dx, r) in enumerate(((.15, -.02, .07), (.29, .07, .09), (.46, .0, .115))):
            A("smoke", lambda P, c=top + np.array([dx, 0, dz]), r=r: ellipsoid(P, c, (r * 1.1, r, r * .9)), flat("#d9d6dc"), k=.04)
            A("smoke", lambda P, c=top + np.array([dx + (.07 if j % 2 else -.06), .02, dz + .03]), r=r * .72: ellipsoid(P, c, (r, r, r)), flat("#d9d6dc"), k=.05)
        m.smoke0 = top
    # legs: one pair under every brick
    m.legs = {}
    for i in range(n):
        c, h = cs[i], K["segs"][i]
        for s in (-1, 1):
            hip = c + np.array([s * h[0] * .62, -.01, -h[2] * .45])
            if K["long"]:  # a centipede leg: out and down to a knee, then down to a small round foot
                knee = hip + np.array([s * .19, -.01, .07])
                foot = np.array([s * (h[0] * .62 + .30), c[1] - .03, .04])
                B(f"leg{i}{s}", f"seg{i + 1}", hip)
                B(f"shin{i}{s}", f"leg{i}{s}", knee)
                A(f"leg{i}{s}", lambda P, a=hip, b=knee: cone(P, a, b, .072, .060), flat(DARK), k=.05)
                A(f"shin{i}{s}", lambda P, a=knee, b=foot: cone(P, a, b, .060, .046), flat(DARK), k=.03)
                A(f"shin{i}{s}", lambda P, e=foot: ellipsoid(P, e + np.array([0, -.02, 0]), (.062, .078, .045)), flat("#5e2a22"), k=.02)
                m.legs[(i, s)] = (hip, knee, foot)
            else:  # a caterpillar's stub: a short round leg and a soft pad
                foot = np.array([s * h[0] * .66, c[1] - .02, .045])
                B(f"leg{i}{s}", f"seg{i + 1}", hip)
                A(f"leg{i}{s}", lambda P, a=hip, b=foot: cone(P, a, b, .075, .058), flat(DARK), k=.06)
                A(f"leg{i}{s}", lambda P, e=foot: ellipsoid(P, e + np.array([0, -.015, -.005]), (.066, .078, .045)), flat("#5e2a22"), k=.02)
                m.legs[(i, s)] = (hip, None, foot)
    lo = np.array([-1.0, HC[1] - HR[1] - .2, -.03])
    hi = np.array([1.0, cs[-1][1] + .45, HC[2] + HR[2] + (.95 if K["chimney"] else .35)])
    m.box = (lo, hi)
    m.n = n
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((m.V[:, 1].min() + m.V[:, 1].max()) / 2)
    return m


def _eye(m, hb, s, a, b, rx, rz):
    """The raccoon's eye: warm brown iris, a wide pupil, one clear highlight and a small second one."""
    lo, hi = .6, 1.6  # the head is squarer than a ball: find where its real surface is along this line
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
    top, bot, lid = hexc("#2a150b"), hexc("#9a5f2a"), hexc(BRICK)

    def paint(P):
        q = E.local(P)
        u, v = q[:, 0] / rx, q[:, 2] / rz
        pt = Paint(len(P), "#17100f", .45)
        lx, lz = f["look"]
        cu, cv = lx * .13 - s * .03, -.02 + lz * .13
        r = np.hypot(u - cu, v - cv)
        t = np.clip((v - cv + .85) / 1.4, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        pt.lay(edge((r - .86) * rx), top * t + bot * (1 - t))
        pt.lay(edge((r - .52) * rx), "#070405")
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .25) * rx), "#ffffff", .2)
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .34) - .10) * rx), "#fff4e6", .2)
        how = f["eyes"]
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx, .012), clay(Paint(len(P), BRICK), P).c[:, :3], 0.0)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#17121d", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), clay(Paint(len(P), BRICK), P).c[:, :3], 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#17121d", 0.0)
        return pt.c
    m.add("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


def R3(yaw=0.0, pitch=0.0, roll=0.0):
    return rot(yaw=yaw, pitch=pitch, roll=roll).astype(np.float64)


def pose(m, p=None):
    p = p or {}
    g = p.get
    n = m.n
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    R1 = R3(yaw, pitch, roll)
    pv = m.joints[0] - np.array([0, 0, m.K["segs"][0][2] * .5])  # it tips about the back of the first brick, low down
    G = {"seg1": (R1, np.array([x, y, z]) + pv - R1 @ pv)}
    # head about the neck (absolute turn), pushed out by `neck`
    Rh = R3(*g("head", (yaw, pitch, 0)))
    nk = G["seg1"][0] @ m.neck + G["seg1"][1] + R1 @ np.array([0, -g("neck", 0.0), 0])
    G["head"] = (Rh, nk - Rh @ m.neck)
    segs = g("segs", [])
    gaps = g("gap", [])
    for i in range(1, n):
        Rp, tp = G[f"seg{i}"]
        J = m.joints[i - 1]
        Ri = R3(*(segs[i - 1] if i - 1 < len(segs) else (yaw, pitch, roll)))
        gp = gaps[i - 1] if i - 1 < len(gaps) else 0.0
        Jw = Rp @ J + tp + Ri @ np.array([0, gp, 0])
        G[f"seg{i + 1}"] = (Ri, Jw - Ri @ J)
    for s in (-1, 1):
        sway, lift = g("ant", (0, 0))
        Ra = Rh @ R3(yaw=s * .1 + sway * .5, pitch=0, roll=-s * lift * .4)
        at = m.bones[f"ant{s}"][1]
        G[f"ant{s}"] = (Ra, Rh @ at + G["head"][1] - Ra @ at)
    if "smoke" in m.bones:
        sm = g("smoke", 0.0)
        at = m.bones["smoke"][1]
        drift = np.array([.06 * math.sin(sm * math.tau), .04 * sm, .10 * sm])
        Rs = Rh @ R3(yaw=.4 * math.sin(sm * math.tau)) * g("smoke_k", 1.0)
        at = at if g("smoke_k", 1.0) == 1.0 or not hasattr(m, "smoke0") else m.smoke0 - np.array([0, 0, .06])  # gone: drawn back down the chimney
        G["smoke"] = (Rs, Rh @ at + G["head"][1] - Rs @ at + drift)
    legs = g("legs", {})
    for i in range(n):
        for s in (-1, 1):
            Rp, tp = G[f"seg{i + 1}"]
            hip, knee, _foot = m.legs[(i, s)]
            sw, lf, kn = legs.get((i, s), (0, 0, 0))
            Rl = Rp @ R3(yaw=0, pitch=sw, roll=-s * lf)
            G[f"leg{i}{s}"] = (Rl, Rp @ hip + tp - Rl @ hip)
            if knee is not None:
                Rk = Rl @ R3(roll=s * kn)
                G[f"shin{i}{s}"] = (Rk, Rl @ knee + G[f"leg{i}{s}"][1] - Rk @ knee)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    if g("ground", True):
        V[:, 2] += m.floor - V[:, 2].min()
    return V, A
