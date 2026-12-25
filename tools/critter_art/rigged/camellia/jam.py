"""Jamling and Jamboree (KIND=jamling|jamboree): a wobbly blob of berry jam peeping out of its glass jar under a
gingham lid, and the bigger blob it grows into, in a clay crock with whole berries bobbing in it, a wooden spoon and
a gingham cloth cap. Its arms are drips of jam. No fur anywhere: glass, jam, clay and cloth."""
import os
from ckit import *
import raccoon
from cmoves import hop

KIND = os.environ.get("KIND", "jamling")
BIG = KIND == "jamboree"
NAME, GAIT = KIND, "upright"
TALL = 1.80 if BIG else 1.58
JAM, JAM2, JAMHI, BLUSH, GLASS, CREAM, BERRY, LEAF, PINKG, REDG, CLAY, CLAY2, CLAYHI, WOOD = "#a8348a", "#7c1f68", "#d268b6", "#ff8fc0", "#d9c8e6", "#fff6e4", "#5a2a9a", "#6fb84e", "#ff8f9f", "#e0475a", "#d99a64", "#b06e3c", "#edb884", "#c98a4a"
FUR = None
if BIG:
    HC, HR = (0, -.02, 1.24), (.54, .50, .50)
    ARM = {s: dict(S=np.array([s * .47, -.12, 1.06]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.23) for s in (-1, 1)}
else:
    HC, HR = (0, -.02, 1.26), (.39, .37, .42)
    ARM = {s: dict(S=np.array([s * .33, -.12, 1.05]), d=np.array([s * .766, 0, -.643]), L1=.21, L2=.20) for s in (-1, 1)}


def rcyl(P, z0, z1, R0, R1, r=.06):
    """An upright round pot from z0 to z1, radius R0 at the bottom to R1 at the top, edges rounded by r."""
    t = np.clip((P[:, 2] - z0) / (z1 - z0), 0, 1)
    R = R0 + (R1 - R0) * t
    q = np.stack([np.hypot(P[:, 0], P[:, 1]) - (R - r), np.abs(P[:, 2] - (z0 + z1) / 2) - ((z1 - z0) / 2 - r)], 1)
    return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0) - r


def gingham(P):
    u, v = (P[:, 0] * 6.5) % 1 < .5, (P[:, 1] * 6.5) % 1 < .5
    pt = Paint(len(P), "#fff6f2", .0)
    pt.lay(.55 * (u != v), PINKG)
    pt.lay(1.0 * (u & v), PINKG)
    return pt.c


def build(cache=None):
    m = Model(NAME)
    hb = Ball(I, HC, HR)
    f = m.face
    legs = {s: ((s * .1, 0, .12), (s * .1, 0, .05)) for s in (-1, 1)}
    tp = [(0, .1, .3 + .01 * i) for i in range(13)]
    capz = HC[2] + HR[2] - .02
    skeleton(m, ARM, hips=(0, 0, .04), chest=(0, 0, .50), head=(0, 0, .92), ears={1: (0, 0, capz - .05), -1: (-.2, 0, capz)}, legs=legs, tail=tp)
    A = m.add

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), JAM, .5)
        pt.lay(np.clip((P[:, 2] - HC[2]) / HR[2], 0, 1) * .55, JAMHI, .5)
        if BIG:  # whole berries bobbing inside
            for bx, bz, r in ((-.42, .16, .075), (.46, .12, .07), (.34, -.20, .06), (-.30, -.22, .055), (.05, .36, .06)):
                pt.lay(.85 * edge(np.hypot(a - bx, b - bz) - r, .012), JAM2, .5)
                pt.lay(.6 * edge(np.hypot(a - bx + r * .3, b - bz - r * .3) - r * .28, .01), JAMHI, .5)
        pt.lay(.85 * edge(ell2(x, b, .30 if BIG else .25, -.06, .085, .05), .035), BLUSH, .5)
        mouth(pt, f, a, b, -.10, w=.060, dip=.026, col="#2a0a22", open_r=(.06, .065))
        return pt.c

    if BIG:
        def crock(P):
            z = P[:, 2]
            pt = Paint(len(P), CLAY, .12)
            pt.lay(np.clip((.35 - z) / .4, 0, 1) * .7, CLAY2, .12)
            pt.lay(.8 * edge(np.abs((z + .05) % .22 - .11) - .010, .006), CLAY2, .12)
            th = np.arctan2(P[:, 0], -P[:, 1]) * .52
            d = np.maximum(np.abs(th) - .19, np.abs(z - .42) - .10) - .03
            pt.lay(edge(d, .008) * (P[:, 1] < 0), CREAM, .05)
            sq = np.abs(z - .42 - .035 * np.sin(th * 34)) - .014
            pt.lay(edge(np.maximum(sq, np.abs(th) - .15), .006) * (P[:, 1] < 0), BERRY, .05)
            return pt.c
        A("hips", lambda P: rcyl(P, .0, .84, .44, .58, .08), crock, k=.02)
        A("hips", lambda P: torus(P, (0, 0, .86), .575, .075, I), flat(CLAYHI, .12), k=.02, soft=.004)
        sp0, sp1 = np.array([-.46, .10, .70]), np.array([-.74, .12, 1.36])  # a wooden spoon standing in the crock
        A("hips", lambda P: cone(P, sp0, sp1, .040, .034), flat(WOOD, .1), k=.02, soft=.004)
        sfr = Frame(tuple(sp1 + (-.05, 0, .13)), rot(roll=-.40))
        A("hips", lambda P: ellipsoid(P, (0, 0, 0), (.115, .055, .16), sfr), lambda P: Paint(len(P), WOOD, .1).lay(edge(ell2(sfr.local(P)[:, 0], sfr.local(P)[:, 2], 0, 0, .075, .115), .01) * (sfr.local(P)[:, 1] < 0), JAM2, .5).c, k=.02, soft=.004)
    else:
        def jar(P):
            a = np.arctan2(P[:, 0], -P[:, 1])
            z = P[:, 2]
            pt = Paint(len(P), JAM, .6)
            pt.lay(np.clip((.40 - z) / .5, 0, 1) * .6, JAM2, .6)
            pt.lay(.55 * edge(np.maximum(np.abs(a + .95) - .09, np.abs(z - .50) - .26) - .02, .03), "#e9b6dd", .6)  # the glass's shine
            th = a * .44
            d = np.maximum(np.abs(th) - .17, np.abs(z - .46) - .15) - .035
            pt.lay(edge(d, .008) * (P[:, 1] < 0), CREAM, .05)
            for bx, bz in ((-.055, .47), (.055, .47), (0, .385)):
                pt.lay(edge(np.hypot(th - bx, z - bz) - .05, .008) * (P[:, 1] < 0), BERRY, .05)
            pt.lay(edge(ell2(th, z, .03, .555, .05, .022, .5), .008) * (P[:, 1] < 0), LEAF, .05)
            return pt.c
        A("hips", lambda P: rcyl(P, .0, .90, .45, .45, .13), jar, k=.02)
        A("hips", lambda P: torus(P, (0, 0, .93), .385, .05, I), flat(GLASS, .6), k=.02, soft=.004)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.03)
    A("chest", lambda P: ellipsoid(P, (0, 0, .92 if not BIG else .88), ((.37, .36, .12) if not BIG else (.52, .50, .14)), I), flat(JAM, .5), k=.05)
    for s in (-1, 1):
        _eye(m, hb, s, .21 if BIG else .17, .06, .105 if BIG else .092, .128 if BIG else .112, lid_col=JAM2, iris=("#2a0a22", "#8a2a72"))
        arm(m, s, flat(JAM, .5), r=(.095, .080, .070) if BIG else (.085, .072, .064), palm=(.085, .075, .085) if BIG else (.075, .066, .075), pad=None, ntoe=0, kS=.07)
    # the lid: a gingham cloth cap with a wavy hem, held by a red band; it rides the ear bone so it can bounce
    cr = (.50, .47, .15) if BIG else (.43, .41, .13)

    def cap(P):
        th = np.arctan2(P[:, 0], P[:, 1])
        k = 1 + .05 * np.cos(th * 11)
        Q = P * np.array([1, 1, 1.0], F)
        Q = np.stack([P[:, 0] / k, P[:, 1] / k, P[:, 2]], 1)
        return np.maximum(ellipsoid(Q, (0, 0, capz), cr, I), (capz - .07) - P[:, 2])
    A("ear1", cap, gingham, k=.012, soft=.004)
    A("ear1", lambda P: torus(P, (0, 0, capz - .015), cr[0] * .80, .028, I), flat(REDG, .1), k=.008, soft=.003)
    if BIG:
        for a_ in (.5, -.5):
            bf = Frame((.44, -.20, capz - .01), rot(roll=a_ + 1.2))
            A("ear1", lambda P, bf=bf: ellipsoid(P, (0, 0, .09), (.06, .03, .10), bf), flat(PINKG, .05), k=.02, soft=.004)
        A("ear1", lambda P: ellipsoid(P, (.44, -.20, capz - .01), (.045, .04, .045), I), flat(REDG, .1), k=.01, soft=.003)
    m.box = ((-1.15, -.9, -.04), (1.15, .9, 2.10))
    return m.build(m.box, cache=cache)


def pose(m, p=None):
    p = dict(p or {})
    p["leg"] = {-1: 0.0, 1: 0.0}
    return raccoon.pose(m, p)


def TWEAK(FL, action, i, n, p, M, t):
    """A jar has no feet: it gets about in heavy wobbling hops, the jam sloshing and the lid bouncing a beat late."""
    return hop(FL, action, i, n, p, M, t, .12, .22, wobble=.07)
