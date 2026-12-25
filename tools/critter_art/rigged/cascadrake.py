"""cascadrake: see newt.py (the brook family)."""
import newt
from newt import pose, SHAPES  # noqa: F401
HALF = .52
NAME, GAIT = "cascadrake", "upright"
_c = newt.spec(NAME)
TALL = _c["tall"]
HC, HR = (0, -.02, .81 + _c["dz"] + _c["neck"] + _c["head"][2]), _c["head"]
FUR = None


ARM = None  # filled in when it is built (anim_lib reads the arms from here)


def build(cache=None):
    global ARM
    m = newt.make(NAME, cache)
    ARM = m.arms
    return m
HOVER, FLAP, FLY = .42, 8, ("run",)  # the river dragon has legs: it stands and walks, and flies when it runs
