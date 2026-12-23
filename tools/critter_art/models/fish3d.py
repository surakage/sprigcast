"""Pond Cast's fish in the critters' cartoon paint, built from the same numbers SprigCast's own drawings use
(pond_art.FORMS for the body and fins, each species' palette and markings from pond_fish).

    python fish3d.py <out dir> real|ours|all [kind ...]

<kind>.png, 640 x 384, side view, nose to the left. Needs PySide6 beside bpy (for the fin outlines) and
src/ on the path. Run with QT_QPA_PLATFORM=offscreen."""
import math, os, random, sys
import numpy as np
from kit import *
from parts import limb, outline_shape, soft, inked

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
from PySide6.QtGui import QGuiApplication  # noqa: E402
_APP = QGuiApplication.instance() or QGuiApplication([])
from sprigcast import pond_art, pond_fish  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/fish3d/out"
WHICH = sys.argv[2] if len(sys.argv) > 2 else "real"
WANT = sys.argv[3:]
os.makedirs(OUT, exist_ok=True)

S = 1.6  # a fish is 1.6 units nose to tail
W, H = 640, 384
# How thick a fish is (of its height), side to side: a sunfish is a plate, a catfish is round, an eel a tube.
THICK = {"sunfish": .30, "crappie": .32, "tilapia": .34, "shad": .32, "drum": .38, "bass": .44, "perch": .44,
         "walleye": .48, "trout": .48, "salmon": .46, "grayling": .44, "pike": .60, "carp": .48, "goldfish": .52,
         "minnow": .50, "catfish": .85, "bullhead": .85, "eel": .80, "gar": .75, "bowfin": .62, "burbot": .70,
         "sturgeon": .80, "paddlefish": .70, "loach": .75}


def scene():
    s = reset(W, 16)
    s.render.resolution_x, s.render.resolution_y = W, H
    s.cycles.max_bounces = 0
    s.cycles.transparent_max_bounces = 16
    for l in list(bpy.data.lights):
        bpy.data.lights.remove(l)
    cam = s.camera
    cam.data.ortho_scale = S * 1.10
    cam.location = (0, -10, .9)
    cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s


def rgb(c):
    """A colour (tuple 0-255 or #hex) as linear floats."""
    if isinstance(c, str):
        return np.array(lin(c))
    return np.array(lin("#%02x%02x%02x" % tuple(int(v) for v in c[:3])))


def hx(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c[:3])


def smooth01(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Fish:
    def __init__(self, spec):
        self.spec = spec
        self.f = pond_art.FORMS.get(spec["form"], pond_art.FORMS["minnow"])
        self.top, self.bottom = pond_art._outline(self.f, 96)
        if self.f.get("flat"):  # pond_art drops a catfish's head in one step; ease it in instead
            hd = self.f["head"]
            plain = dict(self.f, flat=False)
            self.top = [(x, y * (.6 + .4 * float(smooth01(hd * .45, hd * 1.35, x))))
                        for x, y in pond_art._outline(plain, 96)[0]]
        self.k = THICK.get(spec["form"], .48)
        self.root = bone("fish")
        self.dots = []  # spots, laid on the skin as little discs once the body is made

    # where things are ----------------------------------------------------------------------------------------
    def t(self, x):  # the back's height above the middle line (pond units, positive)
        return max(0.0, -pond_art._y_at(self.top, min(max(x, 0.0), self.f["end"])))

    def b(self, x):
        return max(0.0, pond_art._y_at(self.bottom, min(max(x, 0.0), self.f["end"])))

    def w(self, x):
        k = self.k
        if self.f.get("flat"):  # a catfish's wide flat head, easing into its body
            hd = self.f["head"]
            k *= 1 + .25 * (1 - float(smooth01(hd * .7, hd * 1.5, x)))
        return k * (self.t(x) + self.b(x)) / 2

    def at(self, x, y, out=0.0):
        """A point on the near side of the body at pond (x, y), y down; out lifts it off the skin."""
        h = self.t(x) if y < 0 else self.b(x)
        q = min(1.0, abs(y) / h) if h > 1e-6 else 1.0
        front = -self.w(x) * math.sqrt(max(0.0, 1 - q ** 2.2)) - out
        return ((x - .5) * S, front * S, -y * S)

    # the body ------------------------------------------------------------------------------------------------
    def body(self):
        f = self.f
        end, N, M = f["end"], 280, 88
        xs = [end * (i / N) ** 1.15 for i in range(1, N + 1)]
        vs = [((0 - .5) * S, 0, -self.top[0][1] * S)]
        for x in xs:
            t, b, w = self.t(x), self.b(x), self.w(x)
            for j in range(M):
                a = j / M * math.tau
                s, c = math.sin(a), math.cos(a)
                z = (t if s > 0 else b) * s
                vs.append(((x - .5) * S, -w * c * S, z * S))
        vs.append(((end - .5) * S, 0, 0))
        fs = [[0, 1 + (j + 1) % M, 1 + j] for j in range(M)]
        for i in range(N - 1):
            r0, r1 = 1 + i * M, 1 + (i + 1) * M
            for j in range(M):
                fs.append([r0 + j, r0 + (j + 1) % M, r1 + (j + 1) % M, r1 + j])
        last, tip = 1 + (N - 1) * M, len(vs) - 1
        fs += [[last + j, last + (j + 1) % M, tip] for j in range(M)]
        o = mesh("body", self.root, vs, fs, mat("soft", rough=.5, attr=True))
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        P = np.array([v.co[:] for v in o.data.vertices])
        X, Y = P[:, 0] / S + .5, -P[:, 2] / S
        cols = self.paint(X, Y)
        a = o.data.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
        a.data.foreach_set("color", np.hstack([cols, np.ones((len(cols), 1))]).ravel())
        inked(o, .012)
        for x, y, r, c, halo in self.dots:
            X, Yf, Z = self.at(x, y, .0015)
            if halo:
                soft(self.root, (X, Yf, Z), (r * 1.5 * S, .002 * S, r * 1.5 * S), "#d6e2ec", det=3, w=0)
                Yf -= .003
            soft(self.root, (X, Yf - .001, Z), (r * S, .002 * S, r * .9 * S), c, det=3, w=0)

    def paint(self, X, Y):
        sp, f = self.spec, self.f
        T = np.array([self.t(x) for x in X])
        B = np.array([self.b(x) for x in X])
        u = np.clip((Y + T) / np.maximum(T + B, 1e-6), 0, 1)  # 0 the back .. 1 the belly
        back, side, belly = rgb(sp["back"]), rgb(sp["side"]), rgb(sp["belly"])
        stops = [(0, back), (.38, back + (side - back) * .8), (.55, side), (.78, side + (belly - side) * .75), (1, belly)]
        col = np.zeros((len(X), 3))
        for (u0, c0), (u1, c1) in zip(stops, stops[1:]):
            m = (u >= u0) & (u <= u1)
            t = ((u[m] - u0) / (u1 - u0))[:, None]
            col[m] = c0 + (c1 - c0) * t
        rng = random.Random(repr(sp))
        head, end = f["head"], f["end"]
        TOP = lambda x: -self.t(x)
        BOT = lambda x: self.b(x)

        def lay(mask_alpha, c):
            nonlocal col
            a = np.clip(mask_alpha, 0, 1)[:, None]
            col = col + (rgb(c) - col) * a

        def disc(x, y, rx, ry, c, alpha):
            d = ((X - x) / rx) ** 2 + ((Y - y) / ry) ** 2
            lay(alpha * (1 - smooth01(.75, 1.0, d)), c)

        for mark in str(sp.get("marks") or "").split(";"):
            bits = mark.split(":")
            kind = bits[0]
            c = bits[1] if len(bits) > 1 and bits[1].startswith("#") else "#191919"
            if kind in ("spots", "halo", "speckle"):
                amount = float(bits[2]) if len(bits) > 2 else .5
                size = float(bits[3]) if len(bits) > 3 else 1.0
                count = 70 if kind == "speckle" else 34
                for _ in range(int(count * (1 + amount))):
                    x = rng.uniform(head * .4 if kind != "halo" else head, end + (.12 if kind == "spots" else 0))
                    xe = min(x, end)
                    y0, y1 = TOP(xe), BOT(xe)
                    y = y0 + (y1 - y0) * rng.uniform(0, .25 + .55 * amount)
                    r = (.005 if kind == "speckle" else .0085) * size * rng.uniform(.6, 1.3) * 1.15
                    if x > end - .01:
                        continue
                    self.dots.append((x, y, r, c, kind == "halo"))
            elif kind == "saddles":  # a leopard shark's dark saddles over the back
                for i in range(12):
                    x = head + (end - head) * (i + .5) / 12
                    lay((1 - smooth01(.006, .014, np.abs(X - x))) * (1 - smooth01(.25, .55, u)) * .85, c)
                    disc(x + .02, TOP(x) * .2, .01, .008, c, .8)
            elif kind == "bars":
                n = int(bits[2]) if len(bits) > 2 else 6
                wid = (end - head) / n * .42
                for i in range(n):
                    x = head + (end - head) * (i + .6) / (n + .4)
                    left = x - wid / 2 + (-.6 * wid + wid / 2) * u
                    right = x + wid / 2 + (.2 * wid - wid / 2) * u
                    inside = smooth01(-wid * .12, wid * .12, X - left) * smooth01(-wid * .12, wid * .12, right - X)
                    fade = np.interp(u, [0, .65, 1], [.67, .35, 0])
                    lay(inside * fade, c)
            elif kind in ("band", "stripe"):
                rows = (0.0,) if kind == "band" else ((-.5, -.1, .3) if len(bits) > 2 and bits[2] == "many" else (0.0,))
                xe = np.minimum(X, end)
                Tn = np.array([-self.t(x) for x in xe])
                Bn = np.array([self.b(x) for x in xe])
                for row in rows:
                    mid = Tn * .18 + Bn * .1 + row * f["depth"] * .25
                    span = np.clip((X - head * .4) / (end + .02 - head * .4), 0, 1)
                    th = f["depth"] * (.13 if kind == "band" else .035) * (1 - .5 * span)
                    d = np.abs(Y - mid) / th
                    on = (X > head * .4)
                    if kind == "band":
                        lay(on * np.clip(1 - d, 0, 1) * .65, c)
                    else:
                        lay(on * (1 - smooth01(.8, 1.1, d)) * .69, c)
            elif kind == "worms":
                for _ in range(46):
                    x = rng.uniform(head * .5, end)
                    y0 = TOP(x)
                    y = y0 + (BOT(x) - y0) * rng.uniform(.02, .42)
                    x1, y1 = x + rng.uniform(-.03, .03), y + rng.uniform(-.015, .015)
                    vx, vy = x1 - x, y1 - y
                    L2 = vx * vx + vy * vy or 1e-9
                    t = np.clip(((X - x) * vx + (Y - y) * vy) / L2, 0, 1)
                    d = np.hypot(X - (x + vx * t), Y - (y + vy * t))
                    lay((1 - smooth01(.003, .006, d)) * .7, c)
            elif kind == "mottle":
                big = float(bits[2]) if len(bits) > 2 else 1.0
                for _ in range(int(40 / big)):
                    x = rng.uniform(head * .6, end + .05)
                    xe = min(x, end)
                    y0, y1 = TOP(xe), BOT(xe)
                    y = y0 + (y1 - y0) * rng.uniform(.05, .75)
                    disc(x, y, .022 * big * rng.uniform(.6, 1.3), .012 * big * rng.uniform(.6, 1.3), c, rng.randint(90, 170) / 255)
            elif kind == "koi":
                for _ in range(5):
                    x = rng.uniform(head * .3, end - .05)
                    y = TOP(x) * rng.uniform(.1, .9)
                    disc(x, y, rng.uniform(.05, .11), rng.uniform(.04, .08), c, .95)
            elif kind == "redbelly":
                lay((X > head * .5) * np.clip(Y / (f["depth"] / 2), 0, 1) * .8, c)
            elif kind == "dark":
                lay(np.clip(-Y / (f["depth"] / 2), 0, 1) * .8, c)
            elif kind == "scaleshine":
                for _ in range(60):
                    x = rng.uniform(head, end)
                    disc(x, TOP(x) * rng.uniform(-.6, .8), .008, .005, "#ffffff", rng.randint(20, 60) / 255 * 2)
        s = f.get("scales")
        if s:  # rows of scales: a dark rim on each
            row = np.floor(Y / (s * .72))
            cx = (X - head + (row % 2) * s * .5) / (s * .95)
            fx = cx - np.floor(cx) - .5
            fy = Y / (s * .72) - row - .5
            d = np.hypot(fx, fy * .8)
            rim = (np.abs(d - .5) < .09) & (fx > .05) & (X > head)
            col = col * np.where(rim, .84, 1.0)[:, None]
        shade = 1 - .14 * smooth01(head, end, X)  # a little darker towards the tail
        col = col * shade[:, None]
        if "shimmer" in str(sp.get("marks")):
            hue = np.stack([.6 + .4 * np.sin(X * 14), .6 + .4 * np.sin(X * 14 + 2), .6 + .4 * np.sin(X * 14 + 4)], 1)
            col = col + (hue - col) * .12
        return np.clip(col, 0, 1)

    # fins ----------------------------------------------------------------------------------------------------
    def path_pts(self, path, n=90):
        return [((pt.x() - .5) * S, -pt.y() * S) for pt in (path.pointAtPercent(i / n) for i in range(n))]

    def fin(self, path, rays, y=0.0, thick=.010, alpha_dark=.45):
        fins = rgb(self.spec["fins"])
        box = path.boundingRect()
        zt, zb = -box.top() * S, -box.bottom() * S
        light = fins + (1 - fins) * .25
        tips = next((m.split(":")[1] for m in str(self.spec.get("marks")).split(";") if m.startswith("tips:")), None)
        reach = max(abs(zt), abs(zb)) or 1

        def paint(p):
            t = (p.z - zt) / ((zb - zt) or 1)
            if tips and abs(p.z) > reach * .72:  # a blacktip's dark fin ends
                return tuple(rgb(tips))
            return tuple(fins + (light - fins) * max(0, min(1, t)))
        outline_shape(self.root, (0, y, 0), self.path_pts(path), thick, paint, puff=.25, w=.008)
        ray = "#%02x%02x%02x" % tuple(int(v) for v in pond_art._mix(self.spec["fins"], (10, 10, 10), alpha_dark))
        for (x0, y0), (x1, y1) in rays:
            limb(self.root, [((x0 - .5) * S, y - thick - .003, -y0 * S),
                             ((x0 + (x1 - x0) * .9 - .5) * S, y - thick - .003, -(y0 + (y1 - y0) * .9) * S)],
                 [.0035, .0025], ray, n=6, seg=6, w=0)

    def fins(self):
        f, top, bottom = self.f, self.top, self.bottom
        tail = pond_art._tail(f)
        shark = bool(f.get("slits"))  # (a shark's fins are smooth skin, no rays)
        rays = [] if shark else [((f["end"], t * f["ped"] / 2), (.985, t * f["tail"][1] / 2 * .95)) for t in ((i - 4) / 4 for i in range(9))]
        self.fin(tail, rays, 0, .010)
        eel = f["tail"][0] == "eel"  # an eel's long fins taper into its tail tip rather than sweep past it
        for start, end, height, kind in f["dorsal"]:
            end = min(end, .90) if eel else end
            path, rays = pond_art._fin(top, start, end, height * (1.6 if kind == "sail" else 1.0), kind, True)
            self.fin(path, [] if shark else rays)
        if f.get("anal"):
            a0, a1, ah = f["anal"]
            a1 = min(a1, .90) if eel else a1
            path, rays = pond_art._fin(bottom, a0, a1, ah, "soft", False)
            self.fin(path, [] if shark else rays)
        if f.get("adipose"):
            x = f["adipose"]
            y = pond_art._y_at(top, x)
            soft(self.root, ((x - .5) * S, 0, (-y + .012) * S), (.03 * S, .006 * S, .022 * S),
                 hx(pond_art._mix(self.spec["back"], self.spec["fins"], .4)), det=4, w=.008)
        # a pelvic fin, then the near pectoral, over the body
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPainterPath
        px = f["head"] + .12
        by = pond_art._y_at(bottom, px)
        pel = QPainterPath(QPointF(px, by - .01))
        pel.lineTo(QPointF(px + .08, by + f["depth"] * .22))
        pel.lineTo(QPointF(px + .06, pond_art._y_at(bottom, px + .06) - .005))
        pel.closeSubpath()
        self.fin(pel, [] if shark else [((px + .01 * i, by), (px + .07, by + f["depth"] * .2)) for i in range(4)],
                 -self.w(px) * S * .55, .008)
        qx, qy = f["head"] + .03, f["depth"] * .08
        k = f.get("pec", 1.0)  # a shark's long pectoral fins
        pec = QPainterPath(QPointF(qx, qy - .012))
        if k > 1:  # swept back and down
            pec.cubicTo(QPointF(qx + .05 * k, qy - .01), QPointF(qx + .09 * k, qy + .04 * k), QPointF(qx + .10 * k, qy + .07 * k))
            pec.cubicTo(QPointF(qx + .06 * k, qy + .06 * k), QPointF(qx + .03, qy + .05), QPointF(qx, qy + .02))
        else:
            pec.cubicTo(QPointF(qx + .06, qy - .03), QPointF(qx + .11, qy), QPointF(qx + .10, qy + .03))
            pec.cubicTo(QPointF(qx + .06, qy + .04), QPointF(qx + .02, qy + .02), QPointF(qx, qy + .012))
        pec.closeSubpath()
        rays = [] if k > 1 else [((qx, qy), (qx + .1, qy - .01 + .01 * i)) for i in range(5)]
        self.fin(pec, rays, self.at(qx + .05, qy)[1] - .02, .007)

    # the face ------------------------------------------------------------------------------------------------
    def face(self):
        f, sp = self.f, self.spec
        dark = "#%02x%02x%02x" % tuple(pond_art._mix(sp["back"], (0, 0, 0), .55))
        ex, ey, er = f["eye"]
        X, Yf, Z = self.at(ex, ey, .004)
        r = er * S
        iris = "#e6e2c8" if f.get("glass") else "#e2b246"
        soft(self.root, (X, Yf, Z), (r, r * .35, r), lambda p: mix(iris, "#7a5418", step(.0, -r, p.z - Z)), det=4, w=.006)
        soft(self.root, (X + r * .05, Yf - r * .3, Z), (r * .58, r * .2, r * .58), "#0a0a0c", det=4, w=0)
        soft(self.root, (X - r * .28, Yf - r * .45, Z + r * .3), (r * .2, r * .06, r * .2), "#ffffff", det=3, w=0, emit=1)
        mx, my = f["mouth"]
        x0 = mx * .4 if f.get("slits") and f["snout"] < .8 else .006  # (a shark's mouth sits under its snout)
        pts = [self.at(x, my + .006 * x / max(mx, .01), .002) for x in np.linspace(x0, mx, 5)]
        limb(self.root, pts, [.004 * S] * 2, dark, n=10, seg=6, w=0)
        gill = [(f["head"] - .02 + .045 * math.sin(t * math.pi) - .005 * t, (1 - t) * pond_art._y_at(self.top, f["head"]) * .72
                 + t * pond_art._y_at(self.bottom, f["head"]) * .62) for t in np.linspace(0, 1, 9)]
        if f.get("slits"):  # five gill slits
            for i in range(f["slits"]):
                x = f["head"] - .01 + i * .016
                top_, bot_ = pond_art._y_at(self.top, x), pond_art._y_at(self.bottom, x)
                limb(self.root, [self.at(x - .004, top_ * .35, .002), self.at(x + .004, bot_ * .25, .002)],
                     [.0035 * S] * 2, dark, n=6, seg=6, w=0)
        else:
            limb(self.root, [self.at(x, y, .002) for x, y in gill], [.0045 * S] * 3, dark, n=24, seg=6, w=0)
        line = []
        for i in range(11):
            x = f["head"] + .02 + (f["end"] - f["head"] - .02) * i / 10
            line.append(self.at(x, pond_art._y_at(self.top, x) * .42 + pond_art._y_at(self.bottom, x) * .05, .001))
        limb(self.root, line, [.0022 * S] * 2, "#%02x%02x%02x" % tuple(pond_art._mix(sp["back"], (0, 0, 0), .3)), n=30, seg=5, w=0)
        if f.get("ear"):
            red = "ear:red" in str(sp.get("marks"))
            X, Yf, Z = self.at(f["head"] - .01, -f["depth"] * .05, .003)
            soft(self.root, (X, Yf, Z), (.025 * S, .006 * S, .018 * S), "#14141e", det=4, w=0)
            soft(self.root, (X + .016 * S, Yf - .004, Z), (.008 * S, .004 * S, .012 * S), "#e6503c" if red else "#c8783c", det=3, w=0)
        if f.get("eyespot") or "eyespot" in str(sp.get("marks")).split(";"):
            X, Yf, Z = self.at(f["end"] - .02, -f["ped"] * .2, .003)
            big = 1.8 if "eyespot" in str(sp.get("marks")).split(";") else 1.0
            soft(self.root, (X, Yf, Z), (.016 * S * big, .005 * S, .016 * S * big), "#f0c850", det=4, w=0)
            soft(self.root, (X, Yf - .004, Z), (.010 * S * big, .004 * S, .010 * S * big), "#0f0f0f", det=3, w=0)
        if f.get("scutes"):
            pale = hx(pond_art._mix(sp["side"], (255, 255, 255), .35))
            for i in range(14):
                x = f["head"] + (f["end"] - f["head"]) * i / 14
                for y in (pond_art._y_at(self.top, x) * .82, 0.0, pond_art._y_at(self.bottom, x) * .6):
                    soft(self.root, self.at(x, y, .002), (.010 * S, .006 * S, .007 * S), pale, det=3, w=.005)
        if f.get("hammer"):  # the hammer: a wide flat head, an eye at each end
            body = lambda p: mix(sp["back"], sp["belly"], step(.0, -.02, p.z))
            soft(self.root, ((.05 - .5) * S, 0, .0), (.045 * S, .17 * S, .02 * S), body,
                 lambda n, p: Vector((p.x * (1 - .5 * abs(n.y) ** 2), p.y, p.z)), det=5, w=.010)
            for side in (-1, 1):
                soft(self.root, ((.05 - .5) * S, side * .168 * S, .004 * S), (.013 * S, .008 * S, .013 * S), "#0a0a0c", det=3, w=.004)
                soft(self.root, ((.045 - .5) * S, side * .175 * S, .009 * S), (.004 * S, .003 * S, .004 * S), "#ffffff", det=3, w=0, emit=1)
        if f.get("beak"):
            soft(self.root, ((f["head"] * .35 - .5) * S, 0, -.004 * S), (f["head"] * .42 * S, .016 * S, .016 * S),
                 hx(sp["back"]), det=5, w=.008)
        if f.get("paddle"):
            soft(self.root, ((f["head"] * .3 - .5) * S, 0, .0), (f["head"] * .40 * S, .012 * S, .034 * S),
                 lambda p: mix(tuple(sp["side"]), tuple(sp["back"]), .4), det=5, w=.008)
        for i in range(f.get("barbels", 0)):
            long = .11 if f.get("flat") else .06
            drop = (.4 + i * .35) * long
            x0, y0 = .01 + .012 * i, my + .004
            pts = [self.at(x0, y0, .004), ((x0 + drop * .2 - .5) * S, self.at(x0, y0)[1] - .01, -(y0 + drop * .6) * S),
                   ((x0 + drop * .7 - .5) * S, self.at(x0, y0)[1] - .01, -(y0 + drop * (.5 + .3 * (i % 2))) * S)]
            limb(self.root, pts, [.0035 * S, .002 * S], dark, n=12, seg=6, w=0)


def mix(a, b, t):  # (colour tuples 0-255 or #hex) -> linear
    a = rgb(a) if not isinstance(a, np.ndarray) else a
    b = rgb(b) if not isinstance(b, np.ndarray) else b
    t = max(0, min(1, t))
    return tuple(a + (b - a) * t)


def fit(form):
    f = pond_art.FORMS.get(form, pond_art.FORMS["minnow"])
    tall = max(f["depth"] * 1.25, f["tail"][1] * (1.35 if f["tail"][0] == "shark" else 1.0)) + .12
    wide = 1.30 if form == "eel" else 1.10  # (an eel's long fins sweep back past its tail)
    bpy.context.scene.camera.data.ortho_scale = max(S * wide, tall * S * 1.08 * W / H)


def make(row):
    spec = pond_art.spec_of(row)
    fit(spec["form"])
    for k in ("back", "side", "belly", "fins"):
        spec[k] = tuple(int(v) for v in spec[k])
    fish = Fish(spec)
    fish.body()
    fish.fins()
    fish.face()
    if fish.f.get("hammer"):  # seen a little from above and in front, so its hammer shows
        fish.root.rotation_euler = (1.05, 0, 0.30)


def rows():
    real = {}
    for r in pond_fish.real_rows():
        real.setdefault(r["kind"], r)
    ours = {r["id"]: r for r in pond_fish.fish_rows()}
    return {"real": real, "ours": ours, "all": {**real, **ours}}[WHICH]


if __name__ == "__main__":
    for kind, row in rows().items():
        if WANT and kind not in WANT:
            continue
        scene()
        make(row)
        shoot(f"{OUT}/{kind}.png")
        print(kind, "done", flush=True)
