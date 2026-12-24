"""The kit meme_scenes.py is built with: critters as actors (poses, eyes, brows, mouths, arms), a camera, props. SIDE px a
side (960), SMP samples, T where in its loop a moving scene is (0-1)."""
import json, os, sys
os.environ.setdefault("FINER", "1")
os.environ.setdefault("MOST", "7")
from kit import *
import parts, cast, moves
from parts import soft, limb, line, inked, outline_shape
from bpy_extras.object_utils import world_to_camera_view

HERE = os.path.dirname(os.path.abspath(__file__))
SIDE = int(os.environ.get("SIDE", "960"))
T = float(os.environ.get("T", "0"))  # where in its loop a moving one is, 0-1
POSES = json.load(open(os.path.join(HERE, "poses.json")))

_eye = parts.Critter.eye


def wave(k=1, lag=0.0):
    return math.sin((T * k + lag) * math.tau)


def _kept(self, par, loc, r, side=1, yaw=0.0, iris="#6a3f1f", white="#ffffff", lines=None, bead=False, pupil=.45, key=None):
    b = _eye(self, par, loc, r, side, yaw, iris, white, lines, bead, pupil, key)
    self.__dict__.setdefault("made", []).append((b, r, side, iris, white, bead, pupil, lines or self.ink))
    return b


parts.Critter.eye = _kept


class Actor:
    """A critter in a scene: where it stands, which way it and its head face, its arms, its face."""

    def __init__(self, name, at=(0, 0, 0), size=1.0, action="idle", frame=0, yaw=None):
        cast.WHO[0] = name
        self.name = name
        self.c = c = cast.ALL[name]()
        loose = [o for o, *_ in (*c.wavers, *c.swayers, *c.wings)]
        c.rest = {o: (o.location.copy(), o.rotation_euler.copy()) for o in (*c.b.values(), *loose)}
        c.brows = [o for o in c.b["place"].children_recursive if o.get("brow") == 1]
        run = POSES[name]["actions"][action]
        moves.pose(c, action, frame, run)
        self.head = c.b[c.head] if c.head else c.b["hips"]
        if yaw is not None:
            c.b["yaw"].rotation_euler = (0, 0, yaw)
        self.root = bone("root", None, at)
        self.root.scale = (size,) * 3
        c.b["place"].parent = self.root
        c.b["place"].location = (0, 0, 0)
        for a in c.arms.values():
            a["o"].parent = a["hand"].parent = self.root
        bpy.context.view_layer.update()

    def turn(self, x=0.0, y=0.0, z=0.0):
        """The head, round its own neck: x nods (+ down), y tips to a side, z looks round (+ to your right)."""
        self.head.rotation_euler = [a + b for a, b in zip(self.head.rotation_euler, (x, y, z))]
        bpy.context.view_layer.update()

    def lean(self, x=0.0, y=0.0):
        q = self.c.b["sq"]
        q.rotation_euler = (q.rotation_euler.x + x, q.rotation_euler.y + y, q.rotation_euler.z)
        bpy.context.view_layer.update()

    def look(self, x=0.0, z=0.0, wide=1.0, small=1.0):
        """Where its eyes go (x + to your right, z + up), how wide they are, and how small the dark of them gets."""
        for b, r, side, iris, white, bead, pupil, _l in self.c.made:
            b.scale = (wide, 1, wide)
            eb = next(o for o in b.children if o.name.startswith("eb"))
            tint = eb.data.color_attributes["tint"]
            for i, v in enumerate(eb.data.vertices):
                q = v.co / r
                if bead:
                    continue
                d = math.hypot(q.x + side * .16 - x, q.z / 1.08 - z) / small
                k = mix(white, "#150c10", step(.80, .77, d))
                k = mix(k, mix("#1b0f10", iris, .35 + .65 * step(.45, -.6, q.z - z)), step(.71, .68, d))
                tint.data[i].color = (*mix(k, "#0d0708", step(pupil, pupil - .03, d)), 1)
            for g in b.children:
                if g.name.startswith(("g1", "g2")) and not bead:
                    g.location = (x * r * .8, -r * .02, z * r * .8)

    def lids(self, low=0.0, tilt=0.0, col="#9aa0bd", under=0.0):
        """Eyelids: low 0-1 (how far down), tilt + is cross (inner end down)."""
        for b, r, side, *_ in self.c.made:
            for part, sign in ((low, 1), (under, -1)):
                if part <= 0:
                    continue
                edge = r * 1.14 * (1 - 2 * part)

                def shape(n, p, e=edge, s=side, sg=sign):
                    z = max(p.z * sg, e + s * tilt * p.x) if sg > 0 else max(-p.z, e)
                    return Vector((p.x, p.y, z * sg))
                soft(b, (0, -.004, 0), (r * 1.05, r * .64, r * 1.20), col, shape, det=5, w=.012)

    def brows(self, tilt=0.0, up=0.0, w=1.0, thick=.026, col=None, lift=(0, 0)):
        """tilt + is cross, - is worried; lift raises one of them."""
        for b, r, side, *_r, ink in self.c.made:
            z = r * (1.42 + up) + lift[0 if side < 0 else 1] * r
            ps = [(-side * r * .95 * w, -r * .55, z - tilt * r), (0, -r * .62, z + r * .12), (side * r * .95 * w, -r * .45, z + tilt * r)]
            limb(b, ps, [thick * .7, thick, thick * .6], col or ink, n=12, seg=10, w=.006)

    def eyes(self, how):
        for _e, looks in self.c.eyes:
            for name, objects in looks.items():
                moves.show(objects, name == how)

    def mouth(self, kind, y, z, w=.1, x=0.0, h=1.0):
        """frown, flat, o (a gasp), yell, smirk; y and z where its own mouth is."""
        for smile, wide in self.c.mouths:
            moves.show(smile, kind == "smile")
            moves.show(wide, kind == "laugh")
        if kind in ("smile", "laugh"):
            return
        p, ink = self.head, self.c.ink
        if kind == "frown":
            line(p, [(x - w, y + .035, z - .045 * h), (x - w * .5, y + .006, z + .012), (x, y, z + .028), (x + w * .5, y + .006, z + .012), (x + w, y + .035, z - .045 * h)], .016, ink, 30)
        elif kind == "flat":
            line(p, [(x - w, y + .03, z), (x, y, z), (x + w, y + .03, z)], .016, ink, 20)
        elif kind == "smirk":
            line(p, [(x - w, y + .03, z - .02), (x, y, z - .03), (x + w * .7, y + .015, z + .005), (x + w * 1.15, y + .045, z + .06)], .016, ink, 24)
        elif kind == "o":
            soft(p, (x, y + .015, z - .02), (w * .5, .035, w * .62 * h), "#5a1626", det=4, w=.013)
        elif kind == "yell":
            def col(q):
                k = mix("#5a1626", "#ff7d86", step(-.02, -.045, q.z - z + .02 + .10 * h - .1 * h))
                return mix(k, "#ffffff", step(E, -E, z + .062 * h - q.z) * .96)
            E = .006
            soft(p, (x, y + .02, z - .03), (w, .05, .125 * h), col,
                 lambda n, q: Vector((q.x * (1 - .22 * max(0, n.z)), q.y, min(q.z, .085 * h))), det=5, w=.014)

    def arm(self, s, to, look="relax", palm=(0, -1, 0), pole=(0, .2, -1), aim=None, size=1.0, stretch=1.35):
        """Arm s (-1 its right, your left) reaching to a world point; aim: which way its hand then points."""
        a = self.c.arms[s]
        mw = self.root.matrix_world
        into = mw.inverted()
        shoulder = into @ (a["par"].matrix_world @ a["at"])
        wrist = into @ Vector(to)
        L = a["long"]
        v = wrist - shoulder
        if v.length > L * stretch:
            wrist = shoulder + v.normalized() * L * stretch
            v = wrist - shoulder
        d, way = v.length, v.normalized()
        pole = Vector(pole)
        pole = (pole - way * pole.dot(way)).normalized()
        bend = math.sqrt(max(0.0, (L / 2) ** 2 - (d / 2) ** 2)) if d < L else 0.0
        elbow = shoulder + v * .5 + pole * (bend * .95 + .015)
        moves._tube_verts(a["o"], [shoulder, shoulder.lerp(elbow, .55) + pole * bend * .10, elbow, elbow.lerp(wrist, .5) + pole * bend * .06, wrist], a["rs"], a["n"], a["seg"])
        down = Vector(aim).normalized() if aim else (wrist - elbow).normalized()
        palm = Vector(palm)
        z = -down
        y = -(palm - down * palm.dot(down)).normalized()
        x = y.cross(z)
        a["hand"].matrix_world = mw @ (Matrix.Translation(wrist) @ Matrix((x, y, z)).transposed().to_4x4() @ Matrix.Scale(size, 4))
        seen = {id(o) for o in a["looks"][look]}
        for objects in a["looks"].values():
            for o in objects:
                o.hide_render = id(o) not in seen
        bpy.context.view_layer.update()


def camera(wide, at, high=1.13):
    s = reset(SIDE, int(os.environ.get("SMP", "24")))
    s.cycles.transparent_max_bounces = 16
    s.cycles.max_bounces = 0
    s.render.threads_mode, s.render.threads = "FIXED", int(os.environ.get("THR", "4"))
    for l in list(bpy.data.lights):
        bpy.data.lights.remove(l)
    cam = s.camera
    cam.data.ortho_scale = wide
    aim = Vector((at[0], 0, at[1]))
    cam.location = aim + Vector((0, -10, high))
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s


def box(par, at, size, col, round_=.03, rot=(0, 0, 0), w=.016):
    """A box with soft edges; size is its half width, depth, height."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=round_, segments=4, profile=.5, affect="EDGES")
    bm.verts.index_update()
    vs, fs = [v.co.copy() for v in bm.verts], [[v.index for v in f.verts] for f in bm.faces]
    bm.free()
    paint = parts._paint(col)
    o = inked(mesh("box", par, vs, fs, mat("box", attr=True), smooth=False, tint=lambda p, n: paint(p)), w)
    o.location, o.rotation_euler = at, rot
    return o


def turned(par, at, prof, col, segs=64, w=.014, rot=(0, 0, 0)):
    """Something turned on a wheel: (radius, height) from the bottom's middle, up the outside, and in again."""
    vs, fs = [], []
    for r, z in prof:
        vs += [(math.cos(i / segs * math.tau) * max(r, 1e-4), math.sin(i / segs * math.tau) * max(r, 1e-4), z) for i in range(segs)]
    for k in range(len(prof) - 1):
        fs += [[k * segs + i, k * segs + (i + 1) % segs, (k + 1) * segs + (i + 1) % segs, (k + 1) * segs + i] for i in range(segs)]
    paint = parts._paint(col)
    o = inked(mesh("turned", par, vs, fs, mat("turned", attr=True), tint=lambda p, n: paint(p)), w)
    o.location, o.rotation_euler = at, rot
    return o


def mug(at, col="#f4efe4", k=1.0, tea="#8a4f28", turn=0.0, steam=True):
    m = bone("mug", None, at)
    m.rotation_euler.z = turn
    m.scale = (k,) * 3
    turned(m, (0, 0, 0), [(0, 0), (.105, 0), (.125, .02), (.13, .24), (.122, .255), (.112, .24), (.108, .20)], col)
    turned(m, (0, 0, 0), [(.110, .205), (0, .207)], tea, w=0)
    limb(m, [(.12, 0, .20), (.20, 0, .19), (.21, 0, .10), (.125, 0, .06)], [.022, .024, .024, .022], col, n=16, seg=12, w=.012)
    if steam:
        for x, h in ((-.045, .20), (.04, .26)):
            o = tube("steam", m, [(x, 0, .27), (x + .03 * wave(1, .25), 0, .27 + h * .4), (x - .02 * wave(1, .1), 0, .27 + h * .7), (x + .02 * wave(1, 0), 0, .27 + h)], [.008, .016, .014, .004], mat("line", "#ffffff"), n=16, seg=8)
            o["steam"] = 1
    return m


def drop(par, at, k=1.0, tilt=0.0):
    """A bead of sweat, or rain."""
    o = soft(par, at, (.045 * k, .035 * k, .070 * k), lambda p: mix("#8fd3ff", "#e8f8ff", step(.0, .03 * k, p.z - at[2])),
             lambda n, p: Vector((p.x * (1 - .85 * max(0, n.z) ** 1.2), p.y * (1 - .85 * max(0, n.z) ** 1.2), p.z)), det=4, w=.010)
    return o


def hide(actor, *names):
    """What it carries that this scene hasn't room for."""
    for name in names:
        b = actor.c.b.get(name)
        if b:
            for o in [b, *b.children_recursive]:
                o.hide_render = True
