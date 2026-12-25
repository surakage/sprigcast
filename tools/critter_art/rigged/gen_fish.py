"""gen_fish.py <family> <kind> <out dir>: Pond Cast's angler pictures for the critters with a rig of their own
(family stone, bubble or crab), in the same shape as Hickory's fish.py output: 30 pictures 360x380 seen from behind
and a little left, no rod, plus <critter>-fishing.json (foot, grip, aim, over). Run fish_flip.py on the result.
How each holds the rod (always on its left, so it clears the body):
  stone:  Pebblit and Cairnling in a floating foot pebble lifted to the side; Standstone in a floating stone.
  bubble: in its left fin (Bubblit and Cloudbreach fish from the air, Bubblefin standing).
  crab:   in its left claw; the other claw comes onto the rod for strike and pull.
DRY=1 only writes the json; ONLY=name,name renders some."""
import importlib, json, math, os, sys
import numpy as np
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from brick_film import rotz
from stage import Stage

fam, kind, out = sys.argv[1], sys.argv[2], sys.argv[3]
C = importlib.import_module(fam)
W, H, UNIT, SS = 360, 380, int(os.environ.get("UNIT", 150)), int(os.environ.get("SS", 2))
AT, FRM = np.array([0, 0, float(os.environ.get("ATZ", 1.0))]), np.array([0, -10, 2.1])
YAW = math.radians(212)
tau = math.tau
L = 1  # its left side (+x): the rod side


def beats():
    """name -> (lean back -1..1, holder raised 0..1, rod direction, rod over the shoulder, hop, face, heave 0..1)"""
    o = {}
    for i in range(6):
        b = math.sin(i / 6 * tau)
        o[f"stand{i}"] = (.03 * b, .30 + .04 * b, (0, -.80, .60 + .03 * b), False, 0, {}, 0)
    for i in range(3):
        k = (i + 1) / 3
        o[f"back{i}"] = (.50 * k, .55 + .45 * k, (0, .15 + .35 * k, .95), True, 0, {}, 0)
    ln = [.45, -.30, -.50, -.30, -.12, 0]
    rd = [(0, .1, 1), (0, -.7, .7), (0, -.95, .25), (0, -.9, .40), (0, -.85, .52), (0, -.8, .6)]
    rs = [1.0, .5, .15, .22, .27, .30]
    for i in range(6):
        o[f"throw{i}"] = (ln[i], rs[i], rd[i], i == 0, 0, {"mouth": "open"} if i in (1, 2) else {}, 0)
    for i in range(2):
        o[f"strike{i}"] = (.50 + .15 * i, .75 + .15 * i, (0, -.45 + .1 * i, .9), False, 0, {"mouth": "open"}, .6 + .4 * i)
    for i in range(8):
        a = i / 8 * tau
        hv = .5 - .5 * math.cos(a)
        o[f"pull{i}"] = (.45 + .30 * hv, .65 + .20 * hv, (0, -.60 + .12 * hv, .80 + .08 * hv), False, 0, {"eyes": "shut"} if hv > .7 else {}, .7 + .3 * hv)
    for i in range(3):
        k = (.6, 1, .85)[i]
        o[f"cheer{i}"] = (.10, k, (0, -.10, 1.0), False, (.0, .09, .03)[i], {"eyes": "happy", "mouth": "open"}, 0)
    for i in range(2):
        o[f"droop{i}"] = (-.30 - .08 * i, .0, (0, -.95, .22), False, 0, {"eyes": "half"}, 0)
    return o


def tip(m, bone, origin):
    """The point of a bone's piece furthest from where it joins: where it holds the rod."""
    j = list(m.bones).index(bone)
    idx = np.flatnonzero(m.W[:, j] > .9)
    if not len(idx):
        idx = np.flatnonzero(m.W[:, j] >= m.W[:, j].max() * .8)
    return m.V[idx[np.argmax(np.linalg.norm(m.V[idx] - origin, axis=1))]].astype(float)


def stone_pose(m, lean, up, heave, face):
    n = len(m.stones) - 1
    p = {"root": (0, 0, 0, .25, -.22 * lean, .04 * heave), "stack": [(0, 0, .01 * up, .10 * heave * (1 if j % 2 else -1), -.06 * lean, 0) for j in range(n)],
         "feet": {s: (0, 0, 0, 0) for s in (-1, 1)}, "float": {s: (0, 0, 0, 0) for s in (-1, 1)}, "brow": {s: .8 * up - .5 * heave for s in (-1, 1)}, "glow": .6 + .4 * up, **face}
    if m.floats:
        p["float"][L] = (.02, -.22 + .25 * lean, -.30 + .45 * up, .3 * lean)
        p["float"][-L] = (-.10 * heave * -L, -.20 * heave, -.20 * heave, 0)
        return p, f"float{L}", m.floats[L]
    p["free"] = True
    p["feet"][L] = (L * .22, -.16 + .30 * lean, .30 + .42 * up, -.5 + .9 * lean)
    return p, f"foot{L}", m.feet[L]


def bubble_pose(m, lean, up, heave, face):
    walker = m.K["legs"]
    p = {"root": (0, 0, 0, .35, -.30 * lean, .10 * heave), "tail": (.3 * lean + .3 * heave, -.2 * lean), "fluke": (.3 * lean, -.25 * lean),
         "fins": {L: (.25 + .95 * up, .35 - .5 * lean), -L: (.2 + .8 * heave, .3 * heave)}, "legs": {s: (-.3 * lean, 0) for s in (-1, 1)}, "cloud": (0, 0, 0, .04 * heave),
         "bubble": (0, 0, 0, 1, 1), "ground": walker, **face}
    return p, f"fin{L}", tip(m, f"fin{L}", m.fins[L])


def crab_pose(m, lean, up, heave, face):
    p = {"root": (0, 0, 0, .30, -.26 * lean, .03 * heave), "shell": (0, .10 * lean, .04 * heave), "claws": {L: (-(.35 + .95 * up), .15 - .25 * lean, 0), -L: (-(.9 * heave + .1), -.5 * heave, .3 * (1 - heave))},
         "legs": {(s, k): (0, .25 * max(0.0, lean) * (k == 0)) for s in (-1, 1) for k in range(m.K["legs"] // 2)}, "ground": True, "lamp": .6 + .4 * up, **face}
    return p, f"arm{L}", tip(m, f"arm{L}", m.arms[L])


POSE = dict(stone=stone_pose, bubble=bubble_pose, crab=crab_pose)[fam]
HOLD = dict(stone="a floating foot pebble (Standstone: a floating stone) on its left", bubble="its left fin", crab="its left claw; both claws for strike and pull")[fam]


def px(pt):
    f = AT - FRM
    f = f / np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    d = np.asarray(pt, float) - AT
    return [round(W / 2 + float(d @ r) * UNIT, 1), round(H / 2 - float(d @ u) * UNIT, 1)]


def main():
    os.makedirs(out, exist_ok=True)
    m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
    SCALE = m.K["scale"] * float(os.environ.get("FSC", ".82"))
    M = (rotz(YAW) * SCALE).astype(np.float64)
    info = {"foot": px((0, 0, 0)), "tall": H, "hold": HOLD, "grip": {}, "aim": {}, "over": {}}
    only = os.environ.get("ONLY")
    posed = {}
    for name, (lean, up, rod, over, hop, face, heave) in beats().items():
        p, bone, pt = POSE(m, lean, up, heave, face)
        V, A = C.pose(m, p)
        R, t = m.G[bone]
        grip = R @ pt + t + [0, 0, m.dz]
        posed[name] = (V, A, grip, getattr(m, "bub", None), dict(look=(0, 0), blink=0, eyes="open", mouth="shut") | face, rod, over, hop)
    pts = [np.array([px(v) for v in (V @ M.T)[::40]]) for V, *_ in posed.values()]
    for V, A, g, bub, *_ in posed.values():
        if bub:
            c = np.asarray(bub[0]) @ M.T
            pts.append(np.array([px(c + d) for d in ([bub[1] * SCALE, 0, 0], [-bub[1] * SCALE, 0, 0], [0, 0, bub[1] * SCALE], [0, 0, -bub[1] * SCALE])]))
    xs = np.concatenate(pts)
    lo, hi = xs.min(0), xs.max(0)
    f_ = AT - FRM
    right = np.cross(f_ / np.linalg.norm(f_), [0, 0, 1.0])
    right /= np.linalg.norm(right)
    shift = right * ((W - (lo[0] + hi[0])) / 2 / UNIT)
    info["foot"] = px(shift)
    print("pixels used", lo + [shift @ right * UNIT, 0], hi + [shift @ right * UNIT, 0], "of", W, H, flush=True)
    st = None
    for name, (V, A, grip, bub, face, rod, over, hop) in posed.items():
        up_ = np.array([0, 0, hop])
        g = grip @ M.T + shift + up_
        info["grip"][name] = px(g)
        a, b = px(g), px(g + M @ np.asarray(rod, float))
        info["aim"][name] = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 1)
        info["over"][name] = bool(over)
        f = f"{out}/{kind}-{name}.png"
        if os.environ.get("DRY") or os.path.exists(f) or (only and name not in only.split(",")):
            continue
        if st is None:
            st = Stage(m, res=(W, H), ss=SS, samples=14, fur=m.K["fur"], grain=tuple(m.K["grain"]), shadow=False)
            st.camera(tuple(AT), tuple(FRM), W / UNIT)
        m.face.update(face)
        st.shot((V @ M.T + shift + up_).astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32), f + ".tmp.png")
        if bub:
            from PIL import Image
            im = np.array(Image.open(f + ".tmp.png").convert("RGBA"))
            c = px(np.asarray(bub[0]) @ M.T + shift + up_)
            C.bubble_over(im, c[0], c[1], bub[1] * SCALE * UNIT, bub[1] * SCALE * UNIT, bub[2])
            Image.fromarray(im).save(f + ".tmp.png")
        os.replace(f + ".tmp.png", f)
        print(name, flush=True)
    json.dump(info, open(f"{out}/{kind}-fishing.json", "w"), indent=1)


main()
