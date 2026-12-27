"""meme_stage.py: Critter Memes' scenes on the REBUILT (rigged) critters. A rigged critter (tools/critter_art/rigged) is
posed by its bones and stood among the modelled props and backgrounds (meme_props.py, meme_places.py) in one Blender scene, so
light, shadow and overlap are real. Four renders: the scene behind the critters with their shadows, the light on
them, their shine, and where each pixel is. The paint is looked up where that bit of skin was at rest."""
import os, sys, math, tempfile, importlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import bpy
from mathutils import Vector
from scipy.spatial import cKDTree
import studio
from sculpt import edge, ell2, line2, curve2, Ball, Frame
from base import hexc
import meme_props as props, meme_places as places
from meme_props import fresh, camera, paint as mat, box, tube, lathe, group, lot, since

SIDE, SS, SMP = int(os.environ.get("SIDE", "480")), int(os.environ.get("SS", "1")), int(os.environ.get("SMP", "12"))
T = float(os.environ.get("T", "0"))
CAST = []
HALF = False
TMP = tempfile.mkdtemp()
CACHE = os.environ.get("CACHE", tempfile.gettempdir())

# where each critter's face is, on its head ball: mouth (b, half width), eyes (a, b, rx, rz), the line colour
WHO = {"pilfurr": dict(mod="raccoon", mouth=(-.208, .062), eye=(.27, .03, .132, .158), ink="#3a2430", brow="#2b2840"),
       "moplet": dict(mod="moplet", mouth=(-.272, .085), eye=(.255, .025, .118, .138), ink="#4a3326", brow="#4a3326"),
       "crumbun": dict(mod="hare", env=("HARE", "crumbun"), mouth=(-.228, .060), eye=(.27, .04, .130, .155), ink="#5a3020", brow="#7a4a22")}
_MODELS = {}


def model(name):
    if name not in _MODELS:
        w = WHO[name]
        if "env" in w:
            os.environ[w["env"][0]] = w["env"][1]
        R = importlib.import_module(w["mod"])
        m = R.build(cache=f"{CACHE}/{name}.npz")
        _MODELS[name] = (R, m, Ball(Frame(), R.HC, R.HR))
    return _MODELS[name]


def _meme_face(name, P, col, fc):
    """The meme's own mouth and brows, laid over the critter's paint (P: points at rest)."""
    R, m, hb = model(name)
    w = WHO[name]
    near = np.linalg.norm((P - hb.c) / (hb.r * 1.25), axis=1) < 1
    if not near.any():
        return col
    a, b = hb.ab(P[near])
    c = col[near]

    def lay(mask, colour, gloss=None):
        k = np.clip(mask, 0, 1)[:, None]
        c[:, :3] = c[:, :3] * (1 - k) + hexc(colour) * k
        if gloss is not None:
            c[:, 3:] = c[:, 3:] * (1 - k) + gloss * k
    mb, mw = w["mouth"]
    how = fc.get("mouth", "smile")
    ink = w["ink"]
    lines = {"smile": [(-1, .05), (-.5, -.33), (0, -.02), (.5, -.33), (1, .05)], "frown": [(-1, -.30), (-.5, .05), (0, .12), (.5, .05), (1, -.30)],
             "flat": [(-.9, -.05), (0, -.05), (.9, -.05)], "smirk": [(-1, -.12), (-.3, -.22), (.3, -.12), (1.05, .38)],
             "wobble": [(-1.1, -.02), (-.7, .14), (-.25, -.14), (.25, .14), (.7, -.14), (1.1, .04)], "grin": [(-1.25, .22), (-.6, -.36), (0, -.48), (.6, -.36), (1.25, .22)]}
    if how in lines:
        pts = curve2([(x * mw, mb + y * mw) for x, y in lines[how]])
        lay(edge(line2(a, b, pts) - .011), ink)
    else:
        rx, ry, top = {"o": (.55, .50, None), "gasp": (.70, 1.0, None), "yell": (1.25, 1.35, .30), "laugh": (1.35, 1.15, .10)}[how]
        cy = mb - ry * mw * (.75 if top is None else .9)
        d = ell2(a, b, 0, cy, rx * mw, ry * mw)
        if top is not None:
            d = np.maximum(d, b - (mb + top * mw))
        lay(edge(d - .008), ink)
        lay(edge(d), "#5b1f2b")
        lay(edge(np.maximum(ell2(a, b, 0, cy - ry * mw * .62, rx * mw * .62, ry * mw * .45), d)), "#f08a96")
        if how in ("yell", "laugh"):
            lay(edge(np.maximum(d, (mb + (top - .34) * mw) - b) + .004), "#fffaf2")
    br = fc.get("brows")
    if br is not None:
        tilt, lift = br[0], br[1]
        ea, eb, rx, rz = w["eye"]
        for s in (-1, 1):
            t = tilt * (br[2] if s < 0 and len(br) > 2 else br[3] if s > 0 and len(br) > 3 else 1)
            cy = eb + rz * 1.28 + lift + (br[4] if len(br) > 4 and s > 0 else 0)
            x0, x1 = s * (ea - rx * .95), s * (ea + rx * .95)   # inner end, outer end
            pts = curve2([(x0, cy - t * rx * .9), (s * ea, cy + .012), (x1, cy + t * rx * .9)])
            lay(edge(line2(a, b, pts) - .024, .008), w["brow"])
    col[near] = c
    return col


def critter(name, at=(0, 0, 0), size=1.0, spin=0.0, face=None, **p):
    """A rebuilt critter standing at `at` (its feet), turned `spin`, posed by `p` (the rig's own pose keys)."""
    R, m, _hb = model(name)
    V, A = R.pose(m, p)
    k = size * 1.5 / m.tall
    c, s = math.cos(spin), math.sin(spin)
    M = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float64) * k
    at = np.asarray(at, np.float64)
    Vw = (V @ M.T + at).astype(np.float32)
    Aw = np.einsum("ij,vjk->vik", M, A)
    me = bpy.data.meshes.new(name)
    Fc = np.asarray(m.Fc, np.int32)
    me.vertices.add(len(m.V))
    me.vertices.foreach_set("co", np.ascontiguousarray(m.V * k, np.float32).ravel())
    me.loops.add(Fc.size)
    me.loops.foreach_set("vertex_index", Fc.ravel())
    me.polygons.add(len(Fc))
    me.polygons.foreach_set("loop_start", np.arange(0, Fc.size, 3, dtype=np.int32))
    me.update()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    a = me.color_attributes.new("gloss", "FLOAT_COLOR", "POINT")
    a.data.foreach_set("color", np.repeat(m.gloss[:, None], 4, 1).astype(np.float32).ravel())
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    f = getattr(R, "FUR", None) if os.environ.get("FUR", "1") == "1" else None
    if f:
        studio._fur(o, me, np.clip(1 - m.gloss / .04, 0, 1), {**f, "length": f["length"] * k, "width": f.get("width", .0045) * k}, m.V, m.sc.short)
    studio.GRAIN[:] = (70 / k, .22)
    me.vertices.foreach_set("co", Vw.ravel())
    me.update()
    d = {"name": name, "m": m, "o": o, "me": me, "Vw": Vw, "Aw": Aw, "face": dict(m.face), "meme": face or {}, "R": R,
         "mats": {q: studio._mat(q) for q in "DGP"}, "k": k, "M": M, "at": at, "G": None}
    me.materials.append(d["mats"]["D"])
    CAST.append(d)
    return d


def _colour(k, Pm):
    """The critter's paint at rest points, with its own mouth line left out and the meme's face on top."""
    R, m = k["R"], k["m"]
    m.face.clear()
    m.face.update(k["face"])
    mods = [sys.modules[n] for n in {R.__name__, "raccoon"} if n in sys.modules]
    old = [(md, md.line2) for md in mods if hasattr(md, "line2")]
    for md, fn in old:
        md.line2 = (lambda fn: lambda x, y, pts: np.full(x.shape, 1e9, np.float32) if len(pts) > 8 else fn(x, y, pts))(fn)
    try:
        col = m.sc.colour(Pm)
    finally:
        for md, fn in old:
            md.line2 = fn
    return _meme_face(k["name"], Pm, col.copy(), k["meme"])


def _exr(s, name, samples, denoise=True):
    s.cycles.samples, s.cycles.use_denoising = samples, denoise
    s.render.image_settings.file_format, s.render.image_settings.color_mode, s.render.image_settings.color_depth = "OPEN_EXR", "RGBA", "32"
    s.render.filepath = f"{TMP}/{name}.exr"
    bpy.ops.render.render(write_still=True)
    return studio._read(s.render.filepath)


def _fill(P, rounds=4):
    P = P.copy()
    for _ in range(rounds):
        got = P[..., 3] > .5
        acc, n = np.zeros_like(P), np.zeros(P.shape[:2], np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            q, g = np.roll(P, (dy, dx), (0, 1)), np.roll(got, (dy, dx), (0, 1))
            acc += q * g[..., None]
            n += g
        new = ~got & (n > 0)
        P[new] = acc[new] / n[new][:, None]
        P[new, 3] = 1
    return P


def shoot(out, expo=1.0, lift=.06):
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = SIDE * SS, SIDE * SS // (2 if HALF else 1)
    s.cycles.use_adaptive_sampling = False
    ours = {k["o"] for k in CAST}
    rest = [o for o in s.objects if o.type in ("MESH", "CURVE") and o not in ours]
    bg = s.world.node_tree.nodes["Background"].inputs[1]
    sky = bg.default_value
    for k in CAST:
        k["o"].visible_camera = False
    B = _exr(s, "B", SMP)[..., :3]
    if not CAST:
        return _save(B, out)
    dof = s.camera.data.dof.use_dof
    for k in CAST:
        k["o"].visible_camera = True
    for o in rest:
        o.is_holdout = True
    s.render.film_transparent = True
    L = _exr(s, "L", SMP)
    for k in CAST:
        k["me"].materials[0] = k["mats"]["G"]
    bg.default_value = sky * .25
    G = _exr(s, "G", max(SMP // 2, 6))
    for k in CAST:
        k["me"].materials[0] = k["mats"]["P"]
    bg.default_value = 0
    s.cycles.filter_width, s.camera.data.dof.use_dof = .01, False
    P = _fill(_exr(s, "P", 1, False))
    s.camera.data.dof.use_dof = dof
    al = np.clip(L[..., 3], 0, 1)
    m = (P[..., 3] > .5) & (al > .004)
    W = P[m][:, :3]
    Px, Py = np.zeros_like(P[..., :3]), np.zeros_like(P[..., :3])
    Px[:, 1:-1], Py[1:-1] = (P[:, 2:, :3] - P[:, :-2, :3]) / 2, (P[2:, :, :3] - P[:-2, :, :3]) / 2
    step = np.linalg.norm(Px, axis=2)[m] + np.linalg.norm(Py, axis=2)[m]
    flat_ = (step < 6 * np.median(step))[:, None]
    dx, dy = Px[m] * flat_, Py[m] * flat_
    near = [cKDTree(k["Vw"]).query(W, workers=-1) for k in CAST]
    best = np.stack([d for d, _i in near]).argmin(0)
    col = np.zeros((len(W), 4), np.float32)
    for i, k in enumerate(CAST):
        sel = best == i
        if not sel.any():
            continue
        idx = near[i][1][sel]
        u = np.unique(idx)
        Ai = np.linalg.inv(k["Aw"][u])
        lut = np.zeros(len(k["Vw"]), np.int64)
        lut[u] = np.arange(len(u))
        Ai = Ai[lut[idx]]
        acc = 0
        for ax, ay in ((-.25, -.25), (.25, -.25), (-.25, .25), (.25, .25)):
            w = W[sel] + ax * dx[sel] + ay * dy[sel]
            Pm = (k["m"].V[idx] + np.einsum("nij,nj->ni", Ai, w - k["Vw"][idx])).astype(np.float32)
            acc = acc + _colour(k, Pm)
        c = acc / 4
        q = Pm * 95
        mot = np.sin(q[:, 0] * 1.3 + np.sin(q[:, 1] * 1.7) * 2) * np.sin(q[:, 1] * 1.1 + np.sin(q[:, 2] * 1.9) * 2) * np.sin(q[:, 2] * 1.5 + np.sin(q[:, 0]) * 2)
        c[:, :3] *= (1 + .07 * mot * (1 - np.clip(c[:, 3] * 2, 0, 1)))[:, None]
        col[sel] = c
    pa = col[:, :3]
    a = al[m][:, None]
    Dm = L[m][:, :3] / np.maximum(a, 1e-4) * expo
    img = B * (1 - al[..., None])
    img[m] += pa * (Dm + lift * np.sqrt(pa) * np.clip(1.2 - Dm, 0, 1)) * a + G[m][:, :3] * expo
    return _save(img, out)


def _save(img, out):
    from PIL import Image
    n = SIDE
    img = img.reshape(n // (2 if HALF else 1), SS, n, SS, 3).mean((1, 3))
    img = np.clip(img, 0, None)
    srgb = np.where(img <= .0031308, img * 12.92, 1.055 * np.clip(img, 1e-6, None) ** (1 / 2.4) - .055)
    Image.fromarray((np.clip(srgb, 0, 1) * 255 + .5).astype(np.uint8), "RGB").save(out)


def cam(at, to, lens, stop=2.8):
    return camera(at, to, lens, None if os.environ.get("SHARP") else stop)


def placed(make, at=(0, 0, 0), rot=(0, 0, 0), size=1.0):
    was = lot()
    make()
    return group(since(was), at, rot, size)


def paw(k, s):
    """Where a critter's paw ended up, in the scene."""
    m = k["m"]
    a = m.arms[s]
    i = int(np.argmin(np.linalg.norm(m.V - (a["Wr"] + .06 * a["d"]), axis=1)))
    return Vector([float(x) for x in k["Vw"][i]])


def drop(at, size=1.0, tilt=0.0):
    m = mat("#bfe6ff", .05, coat=1)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Transmission Weight"].default_value, b.inputs["IOR"].default_value = .85, 1.33
    o = lathe([(0, 0), (.030, .006), (.046, .030), (.045, .056), (.030, .090), (.012, .125), (0, .150)], m, at, smooth_n=40, segs=48, rot=(0, tilt, 0))
    o.scale = (size, size, size)
    return o
