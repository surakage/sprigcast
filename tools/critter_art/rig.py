"""Every Village Critter in pieces that can move: turns rig.js's flat drawings into store/assets/critters/rigs.json.gz,
which src/sprigcast/critter_rig.py poses and paints (see README.md).

    python tools/critter_art/rig.py /tmp/critters.json src/sprigcast/store/assets/critters/rigs.json.gz

Legs, arms and eyes are found by where they are and how they're drawn; the sets below put right the few it can't tell.
"""

import collections
import gzip
import json
import math
import pathlib
import re
import sys

NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def tokens(d):
    """An SVG path's letters, each with its numbers."""
    for m in re.finditer(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)", d):
        yield m.group(1), [float(v) for v in NUM.findall(m.group(2))]


def arc(x0, y0, rx, ry, phi, fa, fs, x, y):
    """An SVG arc as curves."""
    if rx == 0 or ry == 0 or (x0 == x and y0 == y):
        return [("L", x, y)]
    phi = math.radians(phi)
    c, s = math.cos(phi), math.sin(phi)
    dx, dy = (x0 - x) / 2, (y0 - y) / 2
    x1 = c * dx + s * dy
    y1 = -s * dx + c * dy
    rx, ry = abs(rx), abs(ry)
    l = x1 * x1 / rx / rx + y1 * y1 / ry / ry
    if l > 1:
        rx *= math.sqrt(l)
        ry *= math.sqrt(l)
    n = max(0, (rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1) / (rx * rx * y1 * y1 + ry * ry * x1 * x1))
    k = math.sqrt(n) * (-1 if fa == fs else 1)
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    cx = c * cx1 - s * cy1 + (x0 + x) / 2
    cy = s * cx1 + c * cy1 + (y0 + y) / 2
    a0 = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    a1 = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx)
    da = a1 - a0
    if fs and da < 0:
        da += 2 * math.pi
    if not fs and da > 0:
        da -= 2 * math.pi
    n = max(1, math.ceil(abs(da) / (math.pi / 2) - 1e-6))
    out = []
    t = da / n
    al = 4 / 3 * math.tan(t / 4)
    P = lambda u, v: (cx + rx * u * c - ry * v * s, cy + rx * u * s + ry * v * c)
    for i in range(n):
        a = a0 + i * t
        b = a + t
        p1 = P(math.cos(a) - al * math.sin(a), math.sin(a) + al * math.cos(a))
        p2 = P(math.cos(b) + al * math.sin(b), math.sin(b) - al * math.cos(b))
        p3 = P(math.cos(b), math.sin(b))
        out.append(("C", *p1, *p2, *p3))
    return out


def path(d):
    """An SVG path (or rig.js's E ellipse and R rounded box) as M, L, C and Z steps in absolute numbers."""
    out = []
    if d[:1] == "E":
        cx, cy, rx, ry = [float(v) for v in NUM.findall(d[1:])]
        k = 0.5523
        return [
            ("M", cx + rx, cy),
            ("C", cx + rx, cy + k * ry, cx + k * rx, cy + ry, cx, cy + ry),
            ("C", cx - k * rx, cy + ry, cx - rx, cy + k * ry, cx - rx, cy),
            ("C", cx - rx, cy - k * ry, cx - k * rx, cy - ry, cx, cy - ry),
            ("C", cx + k * rx, cy - ry, cx + rx, cy - k * ry, cx + rx, cy),
            ("Z",),
        ]
    if d[:1] == "R":
        x, y, w, h, r = [float(v) for v in NUM.findall(d[1:])]
        if not r:
            return [("M", x, y), ("L", x + w, y), ("L", x + w, y + h), ("L", x, y + h), ("Z",)]
        r = min(r, w / 2, h / 2)
        return path(
            f"M{x + r} {y} L{x + w - r} {y} A{r} {r} 0 0 1 {x + w} {y + r} L{x + w} {y + h - r} A{r} {r} 0 0 1 {x + w - r} {y + h} L{x + r} {y + h} A{r} {r} 0 0 1 {x} {y + h - r} L{x} {y + r} A{r} {r} 0 0 1 {x + r} {y} Z"
        )
    x = y = sx = sy = 0
    last = None
    px = py = 0
    for c, v in tokens(d):
        r = c.islower()
        C = c.upper()
        if C == "Z":
            out.append(("Z",))
            x, y = sx, sy
            last = "Z"
            continue
        n = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}[C]
        if C == "A":  # flags may be glued ("01"); this art keeps them apart
            assert len(v) % 7 == 0, d
        for i in range(0, len(v) - n + 1, n):
            a = v[i : i + n]
            ox, oy = (x, y) if r else (0, 0)
            if C == "M":
                x, y = ox + a[0], oy + a[1]
                if i == 0:
                    sx, sy = x, y
                    out.append(("M", x, y))
                else:
                    out.append(("L", x, y))
            elif C == "L":
                x, y = ox + a[0], oy + a[1]
                out.append(("L", x, y))
            elif C == "H":
                x = ox + a[0]
                out.append(("L", x, y))
            elif C == "V":
                y = oy + a[0]
                out.append(("L", x, y))
            elif C in "CS":
                if C == "C":
                    x1, y1, x2, y2, ex, ey = [(ox, oy)[j % 2] + a[j] for j in range(6)]
                else:
                    x1, y1 = (2 * x - px, 2 * y - py) if last in ("C", "S") else (x, y)
                    x2, y2, ex, ey = [(ox, oy)[j % 2] + a[j] for j in range(4)]
                out.append(("C", x1, y1, x2, y2, ex, ey))
                px, py = x2, y2
                x, y = ex, ey
            elif C in "QT":
                if C == "Q":
                    qx, qy, ex, ey = [(ox, oy)[j % 2] + a[j] for j in range(4)]
                else:
                    qx, qy = (2 * x - px, 2 * y - py) if last in ("Q", "T") else (x, y)
                    ex, ey = ox + a[0], oy + a[1]
                out.append(
                    (
                        "C",
                        x + 2 / 3 * (qx - x),
                        y + 2 / 3 * (qy - y),
                        ex + 2 / 3 * (qx - ex),
                        ey + 2 / 3 * (qy - ey),
                        ex,
                        ey,
                    )
                )
                px, py = qx, qy
                x, y = ex, ey
            elif C == "A":
                ex, ey = ox + a[5], oy + a[6]
                out += arc(x, y, a[0], a[1], a[2], a[3], a[4], ex, ey)
                x, y = ex, ey
            last = C
    return out


def tf(p, m):
    """A path moved by a matrix."""
    a, b, c, d, e, f = m
    return [
        (
            s[0],
            *[
                (a * s[i] + c * s[i + 1] + e, b * s[i] + d * s[i + 1] + f)[j]
                for i in range(1, len(s), 2)
                for j in (0, 1)
            ],
        )
        for s in p
    ]


def mul(m, n):
    """Two matrices as one."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f)


def ptf(t):
    """An SVG transform attribute as a matrix."""
    m = (1, 0, 0, 1, 0, 0)
    for n, v in re.findall(r"(\w+)\(([^)]*)\)", t or ""):
        v = [float(q) for q in NUM.findall(v)]
        if n == "translate":
            q = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif n == "scale":
            q = (v[0], 0, 0, v[-1], 0, 0)
        elif n == "rotate":
            a = math.radians(v[0])
            c, s = math.cos(a), math.sin(a)
            cx, cy = (v[1], v[2]) if len(v) > 2 else (0, 0)
            q = (c, s, -s, c, cx - c * cx + s * cy, cy - s * cx - c * cy)
        else:
            raise SystemExit(t)
        m = mul(m, q)
    return m


def bounds(p):
    """A path's box."""
    xs, ys = [], []
    for s in p:
        if s[0] == "C":  # end points and the curve's middle, near enough
            x0, y0 = xs[-1], ys[-1]
            for t in (0.25, 0.5, 0.75):
                u = 1 - t
                xs.append(u**3 * x0 + 3 * u * u * t * s[1] + 3 * u * t * t * s[3] + t**3 * s[5])
                ys.append(u**3 * y0 + 3 * u * u * t * s[2] + 3 * u * t * t * s[4] + t**3 * s[6])
        for i in range(1, len(s), 2):
            if s[0] != "C" or i == 5:
                xs.append(s[i])
                ys.append(s[i + 1])
    return [min(xs), min(ys), max(xs), max(ys)]


def split(p):
    """Its separate lines, one path each."""
    out = []
    cur = []
    for s in p:
        if s[0] == "M" and cur:
            out.append(cur)
            cur = []
        cur.append(s)
    if cur:
        out.append(cur)
    return out


def col(c, o):
    """A CSS colour and opacity as rrggbbaa; None when it can't be seen."""
    if not c or c == "none":
        return None
    v = [float(q) for q in NUM.findall(c)]
    a = (v[3] if len(v) > 3 else 1) * o
    return "%02x%02x%02x%02x" % (int(v[0]), int(v[1]), int(v[2]), round(a * 255)) if a > 0.004 else None


# the art's own moving pieces (CSS animations) worth keeping
NAT = {
    "swing",
    "sway",
    "flick",
    "wagt",
    "wag",
    "fin",
    "rnfin",
    "rntilt",
    "cdnod",
    "cdmane",
    "flapw",
    "flapw2",
    "earl",
    "earr",
    "canopy",
    "skirt",
    "wingflap",
    "buzz",
    "puffsway",
    "swing2",
    "wl2",
    "mwl",
    "mwr",
    "flagw",
    "threads",
}


class Item:
    pass


def load(raw, k):
    """One critter's drawn pieces, back to front."""
    out = []
    for e in raw[k]["items"]:
        if e["t"] == "text":
            continue
        base = tf(path(e["d"]), e["m"])
        sc = math.sqrt(abs(e["m"][0] * e["m"][3] - e["m"][1] * e["m"][2]))
        clips = []
        for c in e["clips"]:
            m = c[-1]["m"]
            q = []
            for s in c[:-1]:
                q += tf(path(s["d"]), mul(m, ptf(s["t"])))
            clips.append(q)
        p, q = e["p"], e["q"]
        subs = split(base) if e["p"]["f"] == "none" and not clips else [base]
        for pth in subs:
            it = Item()
            it.path = pth
            it.clips = clips
            it.cls = e["k"].split()
            it.up = [w for u in e["up"] for w in u.split()]
            it.nat = [(n, x, y) for n, x, y in e["n"] if n in NAT]
            it.w = round(p["w"] * sc, 2)
            it.cap = p["c"]
            it.join = p["j"]
            it.dash = p["d"]

            def paint(s, g):
                f = s["f"]
                if f.startswith("url"):
                    G = g[re.search(r"#([^\")]+)", f).group(1)]
                    f = G
                    fill = {
                        "t": G["t"][0],
                        "a": {a: float(v) for a, v in G["a"].items() if a != "id"},
                        "s": [[float(o), col(c, float(a) * s["o"] * s["fo"]) or "00000000"] for o, c, a in G["s"]],
                    }
                else:
                    fill = col(f, s["o"] * s["fo"])
                gl = s["g"]
                glow = None
                if gl:
                    m = re.search(r"drop-shadow\((rgb\([^)]*\)) 0px 0px (\d+)px", gl)
                    if m and int(m.group(2)):
                        glow = [col(m.group(1), s["o"]), int(m.group(2))]
                return [fill, col(s["s"], s["o"] * s["so"]) if p["w"] else None, glow]

            it.a, it.b = paint(p, raw[k]["grads"]), paint(q, raw[k]["glimmer"])
            if it.a[:2] == [None, None] and it.b[:2] == [None, None]:
                continue
            bb = bounds(pth)
            for c in clips:
                cb = bounds(c)
                bb = [max(bb[0], cb[0]), max(bb[1], cb[1]), min(bb[2], cb[2]), min(bb[3], cb[3])]
            it.bb = bb
            out.append(it)
    return out


def inside(a, b, m=2):
    """Whether box a is in box b, give or take m."""
    return a[0] >= b[0] - m and a[1] >= b[1] - m and a[2] <= b[2] + m and a[3] <= b[3] + m


def rig(raw, k):
    """Its pieces, sorted into eyes (e0, e1), legs (l0...) and arms (a0, a1); the rest is body."""
    its = load(raw, k)
    for it in its:
        it.part = "body"
        it.shadow = "shadow" in it.cls
        if it.shadow:
            it.part = "shadow"
        if it.clips and it.path == path("R0 0 200 200 0"):
            it.path = it.clips[0]
            it.clips = it.clips[1:]
    live = [i for i in its if not i.shadow]
    G = max(
        i.bb[3]
        for i in live
        if {"ol", "lol", "in", "limb", "feet"} & set(i.cls)
        or (k in ("brickling", "grumbleweed") and "line" in i.cls)
        or k == "grumbleweed"
    )
    ups = {u for i in its for u in i.up}
    sh = [i for i in its if i.shadow]
    parts = {}
    T = min(i.bb[1] for i in live)
    H = G - T
    # eyes
    n = 0
    prev = None
    for i in live:
        if "eye" in i.up or "eye" in i.cls:
            c = ((i.bb[0] + i.bb[2]) / 2, (i.bb[1] + i.bb[3]) / 2)
            for q, pv in parts.items():
                if (
                    q[0] == "e"
                    and pv["b"][0] - 1 <= c[0] <= pv["b"][2] + 1
                    and pv["b"][1] - 1 <= c[1] <= pv["b"][3] + 1
                ):
                    i.part = q
                    pv["b"] = [
                        min(pv["b"][0], i.bb[0]),
                        min(pv["b"][1], i.bb[1]),
                        max(pv["b"][2], i.bb[2]),
                        max(pv["b"][3], i.bb[3]),
                    ]
                    break
            else:
                q = "e%d" % n
                n += 1
                parts[q] = {"b": list(i.bb)}
                i.part = q
    # legs
    ground = sh[0].bb if sh else [0, 0, 0, 0]
    float_ = G < (ground[1] - 6 if sh else 0) or bool(ups & {"hover", "float"})
    cand = []
    if not float_:
        for i in live:
            if i.part != "body":
                continue
            w, h = i.bb[2] - i.bb[0], i.bb[3] - i.bb[1]
            limb = {"limb", "lol", "legc", "feet"} & set(i.cls)
            if (
                i.bb[3] >= G - (12 if limb else 5)
                and w <= (48 if limb else 36)
                and h <= (80 if limb else 40)
                and i.bb[1] > T + 0.4 * H
                and (h >= 4 or w >= 4)
            ):
                cand.append(i)
    legs = []

    def lap(a, b):
        return min(a[2], b[2]) - max(a[0], b[0])

    for i in sorted(cand, key=lambda i: -(i.bb[2] - i.bb[0])):
        for L in legs:
            if lap(L["b"], i.bb) >= 0.5 * min(L["b"][2] - L["b"][0], i.bb[2] - i.bb[0]):
                L["i"].append(i)
                L["b"] = [
                    min(L["b"][0], i.bb[0]),
                    min(L["b"][1], i.bb[1]),
                    max(L["b"][2], i.bb[2]),
                    max(L["b"][3], i.bb[3]),
                ]
                break
        else:
            legs.append({"b": list(i.bb), "i": [i]})
    legs = [
        L for L in legs if any({"ol", "lol", "in", "limb", "feet"} & set(i.cls) or k == "brickling" for i in L["i"])
    ]
    if len(legs) == 1:
        legs = []
    legs.sort(key=lambda L: (L["b"][0] + L["b"][2]) / 2)
    for n, L in enumerate(legs):
        for i in L["i"]:
            i.part = "l%d" % n
        tall = L["b"][3] - L["b"][1] > 16
        parts["l%d" % n] = {"b": L["b"], "tall": tall}
        for i in live:
            if i.part == "body" and inside(i.bb, L["b"]) and not {"eye"} & set(i.up):
                i.part = "l%d" % n
    # arms: outlined things in mirrored pairs at the body's sides
    cx = (ground[0] + ground[2]) / 2 if sh else 100
    ol = [i for i in live if i.part == "body" and {"ol", "lol"} & set(i.cls)]
    pairs = []
    for a in ol:
        for b in ol:
            wa, wb = a.bb[2] - a.bb[0], b.bb[2] - b.bb[0]
            ha, hb = a.bb[3] - a.bb[1], b.bb[3] - b.bb[1]
            if (
                a.bb[0] < b.bb[0]
                and abs(wa - wb) < 4
                and abs(ha - hb) < 4
                and abs(a.bb[1] - b.bb[1]) < 5
                and b.bb[0] >= a.bb[2] - 6
            ):
                m = (a.bb[0] + b.bb[2]) / 2
                y = (a.bb[1] + a.bb[3]) / 2
                if abs(m - cx) < 9:
                    pairs.append((a, b, y, max(wa, ha), (y - T) / H))
    arms = [
        p
        for p in pairs
        if p[4] > 0.42
        and p[3] <= 46
        and p[3] >= 8
        and (p[1].bb[2] - p[0].bb[0]) > 0.4 * max(i.bb[2] - i.bb[0] for i in ol)
    ]
    arms.sort(key=lambda p: -(p[1].bb[2] - p[0].bb[0]))
    if arms:
        a, b, *_ = arms[0]
        for q, s in (("a0", a), ("a1", b)):
            parts[q] = {"b": list(s.bb)}
            for i in live:
                if i.part == "body" and inside(i.bb, s.bb, 2.5):
                    i.part = q
    return its, parts, dict(G=G, T=T, cx=cx, ups=ups, fl=float_, pairs=pairs)


# drawn facing left
LEFT = {
    "rillnewt",
    "cascadrake",
    "lichenail",
    "terrashell",
    "greenhaven",
    "hedgewyrm",
    "florabelle",
    "puffpaw",
    "galefluff",
    "prismander",
}
# what looks like arms are its front feet
AS_LEGS = {"forgemaw", "foldrake", "prismander", "foghare", "rillnewt"}
# what looks like arms is part of the body
NO_ARMS = {
    "steamacaque",
    "myceliath",
    "chandelord",
    "embermoth",
    "petalskirt",
    "masquelet",
    "ancestree",
    "tulipuff",
    "frondrhino",
    "tuliploft",
    "kettlekit",
}
# what looks like legs is part of the body (None: all of them)
NO_LEGS = {"chimnipede": None, "burrguard": {"l0", "l3"}}
# how it gets about, where its feet don't tell
STYLE = {
    "moplet": "hop",
    "cocoonrose": "hop",
    "origamouse": "hop",
    "myceliath": "hop",
    "foghare": "walk",
    "kettlekit": "hop",
    "gemko": "hop",
    "chimnipede": "creep",
    "inchrose": "creep",
    "glowgrub": "creep",
    "cascadrake": "creep",
    "glaciseal": "creep",
    "frostlet": "creep",
}
CAP = ["round", "butt", "square"]
JOIN = ["round", "miter", "bevel"]


def flat(p):
    """A path as the file keeps it: one list, tenths."""
    o = []
    for s in p:
        o.append(s[0])
        o += [round(v * 10) for v in s[1:]]
    return o


def main(raw, out):
    res = {}
    for k in raw:
        its, ps, inf = rig(raw, k)

        def move(f, t):
            for i in its:
                if i.part == f:
                    i.part = t
            v = ps.pop(f, None)
            if v and t != "body":
                ps[t] = v

        if k == "beaconclaw":  # its claws stand on stalks: they go together
            for i in its:
                if (
                    i.part == "body"
                    and {"lol", "limb"} & set(i.cls)
                    and i.bb[1] > 110
                    and (i.bb[2] < 50 or i.bb[0] > 150)
                ):
                    i.part = a = "a0" if i.bb[2] < 50 else "a1"
                    b = ps[a]["b"]
                    ps[a]["b"] = [min(b[0], i.bb[0]), min(b[1], i.bb[1]), max(b[2], i.bb[2]), max(b[3], i.bb[3])]
        if k in NO_ARMS:
            for a in ("a0", "a1"):
                move(a, "body")
        if k in NO_LEGS:
            for l in [q for q in ps if q[0] == "l"]:
                if NO_LEGS[k] is None or l in NO_LEGS[k]:
                    move(l, "body")
        if k in AS_LEGS:
            n = len([q for q in ps if q[0] == "l"])
            for j, a in enumerate(("a0", "a1")):
                move(a, "L%d" % (n + j))
        legs = sorted([q for q in ps if q[0] in "lL"], key=lambda q: ps[q]["b"][0] + ps[q]["b"][2])
        for j, l in enumerate(legs):
            move(l, "T%d" % j)
        for j in range(len(legs)):
            move("T%d" % j, "l%d" % j)
        u = inf["ups"]
        st = STYLE.get(k) or (
            "creep"
            if u & {"creep"} and len(legs) < 2
            else "walk"
            if len(legs) >= 2
            else "float"
            if inf["fl"] or u & {"hover", "float"}
            else "hop"
        )
        live = [i for i in its if not i.shadow]
        solid = [i for i in live if i.part == "body" and {"ol"} & set(i.cls)] or live
        big = max(solid, key=lambda i: (min(i.bb[2] - i.bb[0], 150)) * (i.bb[3] - i.bb[1]))
        mid = (
            inf["cx"]
            if st != "walk" or len(legs) > 2
            else (ps["l0"]["b"][0] + ps["l%d" % (len(legs) - 1)]["b"][2]) / 2
        )
        G = max([ps[l]["b"][3] for l in ps if l[0] == "l"] or [max(i.bb[3] for i in live)])

        def area(i):
            return (i.bb[2] - i.bb[0]) * (i.bb[3] - i.bb[1])

        feet = [i for i in live if i.part[0] == "l" and isinstance(i.a[0], str) and not {"ol", "lol"} & set(i.cls)]
        lines = [i for i in live if i.part[0] == "l" and "limb" in i.cls]
        skin = [
            i
            for i in live
            if isinstance(i.a[0], str) and i.a[0][6:] == "ff" and not {"ol", "ink", "shine"} & set(i.cls)
        ]
        armf = [
            i
            for i in live
            if i.part[0] == "a" and isinstance(i.a[0], str) and not {"ol", "lol", "ink", "shine"} & set(i.cls)
        ]
        arml = [i for i in live if i.part[0] == "a" and "limb" in i.cls]
        hand = (
            [(i.a[0], i.b[0]) for i in armf[:1]]
            or [(i.a[1], i.b[1]) for i in arml[:1]]
            or [(i.a[0], i.b[0]) for i in feet[-1:]]
            or [(i.a[1], i.b[1]) for i in lines[-1:]]
            or [(i.a[0], i.b[0]) for i in [max([i for i in skin if "f1" in i.cls] or skin, key=area)]]
        )
        ol = [i for i in live if "ol" in i.cls]
        ink = (ol[0].a[0] or ol[0].a[1], ol[0].b[0] or ol[0].b[1]) if ol else ("2a1c12ff", "2a1c12ff")
        T0 = min(i.bb[1] for i in solid)
        home = {}
        for i in live:
            if "ol" in i.cls or "lol" in i.cls:
                for n, x, y in i.nat:
                    home.setdefault(n, (x, y))
        for i in live:
            i.nat = [(n, *home.get(n, (x, y))) for n, x, y in i.nat]
        up = [i for i in solid if i.bb[1] < (G + T0) / 2]
        span = min(0.42 * (G - T0), max(i.bb[2] for i in up) - mid, mid - min(i.bb[0] for i in up))
        items = []
        for i in live:
            items.append(
                [
                    i.part,
                    flat(i.path),
                    i.w,
                    CAP.index(i.cap),
                    JOIN.index(i.join),
                    [float(v) for v in NUM.findall(i.dash)] if i.dash != "none" else [],
                    i.a,
                    i.b if i.b != i.a else None,
                    [flat(c) for c in i.clips],
                    i.nat,
                    [round(v) for v in i.bb],
                ]
            )
        T = min(i.bb[1] - (4 if "ol" in i.cls else 0) for i in live if i.bb[3] - i.bb[1] > 6)
        res[k] = {
            "items": items,
            "parts": {q: [round(x, 1) for x in v["b"]] for q, v in ps.items()},
            "style": st,
            "left": int(k in LEFT),
            "ground": round(G + 3, 1),
            "top": round(T, 1),
            "middle": round(mid, 1),
            "half": round(min(big.bb[2] - mid, mid - big.bb[0]) if big.bb[2] > mid > big.bb[0] else 40, 1),
            "span": round(max(span, 10), 1),
            "hand": hand[0],
            "ink": ink,
        }
    s = json.dumps(res, separators=(",", ":"))
    out.write_bytes(gzip.compress(s.encode(), 9, mtime=0))
    print(
        len(res),
        "critters,",
        out.stat().st_size,
        "bytes,",
        dict(collections.Counter(r["style"] for r in res.values())),
    )


if __name__ == "__main__":
    main(json.loads(pathlib.Path(sys.argv[1]).read_text()), pathlib.Path(sys.argv[2]))
