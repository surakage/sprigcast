"""bellowhound: see emberpup.py (the ember dog family)."""
import emberpup as pup
from emberpup import pose, SHAPES  # noqa: F401
HALF = .50
NAME, GAIT = "bellowhound", "gallop"
_c = pup.spec(NAME)
TALL = _c["tall"]
HC, HR = (0, -.02, .81 + _c["dz"] + _c["head"][2]), _c["head"]
FUR = {"length": _c["furlen"], "count": 16000, "kids": 16}


ARM = None  # filled in when it is built (anim_lib reads the arms from here)


def build(cache=None):
    global ARM
    m = pup.make(NAME, cache)
    ARM = m.arms
    return m
