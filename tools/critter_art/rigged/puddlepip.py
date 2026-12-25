"""puddlepip: see newt.py (the brook family)."""
import newt
from newt import pose, SHAPES  # noqa: F401
HALF = .50
NAME, GAIT = "puddlepip", "upright"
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
