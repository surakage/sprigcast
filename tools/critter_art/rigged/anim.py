import sys, os, math, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import raccoon as R
from stage import Stage
tau = math.tau
ez = lambda x: x * x * (3 - 2 * x)
cl = lambda x: max(0.0, min(1.0, x))


def wave(i, n=32):
    """A dip, the elbow comes up and out first, the forearm follows, the paw opens and turns palm out; then the
    forearm swings from the elbow, the paw trailing a beat behind; and down again, the paw last."""
    u = i / n
    up = ez(cl((u - .06) / .20)) * (1 - ez(cl((u - .84) / .16)))  # the upper arm
    fore = ez(cl((u - .12) / .20)) * (1 - ez(cl((u - .80) / .16)))  # the forearm, a beat later
    dip = math.sin(cl(u / .12) * math.pi) * .04
    ph = (u - .30) / .50 * tau * 2
    w = math.sin(ph) if .30 < u < .80 else 0.0
    wl = math.sin(ph - .7) if .33 < u < .84 else 0.0  # the paw follows the wrist
    S = R.ARM[-1]
    e0, e1 = np.array([-.60, -.05, -.80]), np.array([-.92, -.34, .28])
    ed = e0 * (1 - up) + e1 * up
    ed /= np.linalg.norm(ed)
    th = -.85 + .30 * w  # the forearm's swing about the elbow
    f0, f1 = np.array([-.45, -.20, -.87]), np.array([math.sin(th), -.38, math.cos(th)])
    fd = f0 * (1 - fore) + f1 * fore
    fd /= np.linalg.norm(fd)
    hand = S["L1"] * ed + S["L2"] * fd
    k = up
    return {"hips": (.02 * w * k, 0, -dip + .025 * k * abs(w), 0, -.02 * k), "chest": (0, 0, .06 * k + .03 * w * k),
            "head": (-.05 * k, -.03 * k, -.09 * k + .04 * wl * k), "hand": {-1: tuple(hand), 1: (.24 + .03 * k, -.07, -.38)}, "pole": {-1: tuple(ed)},
            "roll": {-1: (math.pi - .35 * wl) * fore}, "open": {-1: .5 + .5 * fore},
            "tail": (.8 * math.sin(ph - 1.2) * k, .5 * k), "ear": {1: .06 * wl * k, -1: -.06 * wl * k},
            "eyes": "happy" if .34 < u < .78 else "open", "mouth": "open" if .26 < u < .82 else "shut", "blink": 1 if i in (2, 29) else 0}


def walk(i, n=16):
    """Weight goes from foot to foot: the hips drop as a foot lands and rise as the legs pass, the body rolls over the
    standing foot, arms swing against the legs with the paws trailing, the head stays level, the tail follows late."""
    a = i / n * tau
    s, c = math.sin(a), math.cos(a)
    return {"hips": (0, 0, .03 * abs(c) - .012, 1.05 + .10 * s, .07), "chest": (-.16 * s, 0, .05 * c), "head": (-.22 + .08 * s, -.02 + .025 * math.cos(2 * a), -.04 * c),
            "leg": {1: .58 * s, -1: -.58 * s},
            "hand": {1: (.21, -.07 - .19 * s, -.37 + .06 * abs(s)), -1: (-.21, -.07 + .19 * s, -.37 + .06 * abs(s))},
            "roll": {1: .25 * math.sin(a - .8), -1: .25 * math.sin(a - .8)}, "open": {1: .45, -1: .45},
            "tail": (.7 * math.sin(a - 1.1), .45 * math.sin(2 * a - 1.1)), "ear": {1: .06 * math.sin(2 * a - .9), -1: -.06 * math.sin(2 * a - .9)},
            "blink": 1 if i == 11 else 0}


def turn(i, n=4):
    return {"hips": (0, 0, 0, (0, .8, 1.57, 3.14)[i], 0)}


def paws(i):
    if i < 4:
        return {"hips": (0, 0, 0, (0, .8, 1.57, 3.14)[i], 0)}
    return wave((7, 13, 15, 17, 19, 27)[i - 4])


CLIPS = {"paws": (paws, 10), "one": (lambda i: {"hips": (0, 0, 0, .35, 0), "head": (-.15, 0, .05)}, 1), "wave": (wave, 32), "walk": (walk, 16), "turn": (turn, 4)}
name = sys.argv[1]
fn, n = CLIPS[name]
part, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
PXL = int(os.environ.get("PX", "448"))
m = R.build(cache=os.path.dirname(os.path.abspath(__file__)) + "/pilfurr.npz")
st = Stage(m, res=(PXL, PXL), ss=2, samples=16, fur=R.FUR, wall="#cdd9d3")
st.camera((0, 0, 1.02), (-2.2, -9, 3.0) if name != "turn" else (0, -10, 2.6), 2.5)
if os.environ.get("ZOOM"):
    st.camera((-.62, 0, 1.0), (-2.2 - .62, -9, 3.0), 1.15)
    name_out = name + "-zoom"
name_out = globals().get("name_out", name)
os.makedirs(f"out/{name_out}", exist_ok=True)
ONLY = os.environ.get('ONLY')
for i in ([int(v) for v in ONLY.split(',')] if ONLY else list(range(n))[part::of]):
    f = f"out/{name_out}/{i:03d}.png"
    if os.path.exists(f):
        continue
    V, A = R.pose(m, fn(i))
    st.shot(V, A, f)
    print(name, i, flush=True)
