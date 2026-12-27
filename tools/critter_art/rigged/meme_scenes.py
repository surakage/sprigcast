"""meme_scenes.py <scene> <out.png>: Critter Memes' six critter templates, staged with the rebuilt critters. Scenes: back,
no, yes (the two halves of "No, Yes"), yell, buttons, boat, mind. SIDE (640), SMP (14) set the size and the samples."""
import sys, math
import numpy as np
import meme_stage as stage2
from meme_stage import *
import film

K = .98


def up(name, s, k=1.0, swing=0.0):
    h, po = film.raised(model(name)[1], s, k, swing)
    return h, po


def back():
    """Looking Back: the raccoon turns to look at a passing star; the bunny beside it is not pleased."""
    fresh()
    places.village()
    placed(props.star, (-1.02, -.80, -.02), (0, 0, .5), .62)
    critter("pilfurr", (.0, 0, 0), K, .45, face={"mouth": "o", "brows": (-.35, .03)}, head=(-1.05, .03, -.08), chest=(-.25, 0, 0), look=(-.8, -.1),
            leg={-1: .30, 1: -.30}, tail=(.5, .2), hand={1: (.28, -.22, -.30), -1: (-.22, .10, -.36)})
    critter("crumbun", (.92, .12, 0), K * .92, -.50, face={"mouth": "gasp", "brows": (.95, -.02)}, head=(-.45, 0, .10), look=(-.7, .1), ear={-1: -.12, 1: .12},
            hand={-1: (-.30, -.20, -.05), 1: (.26, -.10, -.34)}, open={-1: 1.0})
    cam((-.16, -5.6, 1.20), (-.16, 0, .80), 80)


def _sloth(no):
    fresh()
    props.studio("#e9a08e" if no else "#a8cf8a")
    if no:
        h, po = up("moplet", -1, .95, -.2)
        critter("moplet", (.12, 0, 0), .92, .30, face={"mouth": "frown", "brows": (.55, -.02)}, head=(.75, .05, .10), eyes="shut",
                hand={-1: h}, pole={-1: po}, roll={-1: math.pi}, open={-1: 1.0})
    else:
        critter("moplet", (-.02, 0, 0), .92, -.22, face={"mouth": "laugh", "brows": (-.3, .04)}, head=(-.30, -.03, -.09), look=(-.5, 0), eyes="happy",
                hand={1: (.42, -.25, .12)}, open={1: .2})
    cam((0, -7.5, .93), (0, 0, .85), 96, None)
    stage2.HALF = True


def no():
    _sloth(True)


def yes():
    _sloth(False)


def yell():
    """Yelling At A Sloth: the raccoon shouts and points; the sloth sits at its salad, unbothered."""
    fresh()
    places.room()
    t = props.table()
    t.location, t.scale, t.rotation_euler = (1.08, -.38, 0), (.80, .80, .80), (0, 0, -.06)
    props.salad((1.02, -.52, .728), .62)
    critter("pilfurr", (-.62, -.30, 0), K * 1.0, .42, face={"mouth": "yell", "brows": (1.0, -.03)}, hips=(0, 0, 0, 0, .14), head=(.40, -.10, .07), look=(.7, -.05),
            hand={1: (.44, -.16, .10), -1: (-.20, .16, -.30)}, open={1: .1, -1: .0}, leg={-1: .3, 1: -.2}, tail=(-.4, .3))
    w = props.wood("#b87a48", "#8a5630", "Z")
    lathe([(0, 0), (.24, 0), (.26, .02), (.26, .05), (.24, .07), (0, .07)], props.wood("#c98f5c", "#9a6034"), (1.05, .36, .30), segs=64, bevel=.012)
    for i in range(4):
        q = math.tau * (i + .5) / 4
        tube([(1.05 + .17 * math.cos(q), .36 + .17 * math.sin(q), .31), (1.05 + .23 * math.cos(q), .36 + .23 * math.sin(q), 0)], [.028, .022], w, n=8)
    critter("moplet", (1.05, .40, .16), K * 1.08, -.22, face={"mouth": "flat", "brows": (.0, -.03)}, head=(-.25, .05, -.05), look=(-.75, -.05), blink=.42,
            leg={-1: 1.25, 1: 1.25}, hand={-1: (-.10, -.34, -.22), 1: (.10, -.34, -.22)})
    cam((0, -5.4, 1.25), (.10, 0, .86), 66)


def buttons():
    """Two Buttons: the raccoon sweats over a red and a blue button."""
    fresh()
    places.control()
    c = props.console()
    c.location, c.scale = (0, -.72, 0), (.78, .78, .78)
    side = max(-1.0, min(1.0, 1.6 * math.cos(T * math.tau)))
    critter("pilfurr", (0, .17, .0), 1.32, 0, face={"mouth": "wobble", "brows": (-.95, .05)}, head=(-.16 * side, .16, .07 * side), hips=(0, 0, 0, 0, .10),
            look=(-.55 * side, -.75), hand={-1: (-.10 - .04 * side, -.42, -.10), 1: (.22, -.20, -.34)}, open={-1: .9}, ear={-1: -.08, 1: .08})
    for x, z, k, tl in ((-.66, 1.72, 1.5, .3), (.70, 1.62, 1.7, -.3), (-.78, 1.32, 1.2, .35), (.80, 1.24, 1.1, -.35)):
        drop((x, -.45, z), k, tl)
    cam((0, -5.2, 1.75), (0, 0, 1.02), 66)


def boat():
    """Calm In A Storm: the sloth sips its drink in a boat that is taking on water."""
    fresh()
    places.sea(T)
    tip = .10 + .04 * math.sin(T * math.tau)
    g = props.boat()
    g.location, g.rotation_euler = (0, .1, -.16), (.02, tip, -.10)
    k = critter("moplet", (.12, .08, .02), K * 1.1, .12, face={"mouth": "smile", "brows": (-.2, .04)}, head=(.25, -.04, -.07), eyes="shut",
                hand={1: (.26, -.30, .02), -1: (-.22, -.10, -.34)}, open={1: .0})
    w = paw(k, 1)
    props.mug("#f1ebdd", True, (w.x - .10, w.y - .12, w.z - .10), .66, 2.6)
    cam((0, -5.6, 1.75), (.05, 0, .98), 72)


def mind():
    """Change My Mind: the bunny sits behind a table with a blank sign, smug, sure of itself."""
    fresh()
    places.park()
    st = props.stand()
    st.location, st.scale = (0, -.95, 0), (.86, .86, .86)
    critter("crumbun", (-.1, .18, 0), K * 1.45, .10, face={"mouth": "smirk", "brows": (.15, .0, -.55, .5, .03)}, head=(-.25, 0, -.10), look=(-.35, .0), blink=.30,
            hand={-1: (-.16, -.40, -.10), 1: (.16, -.40, -.10)})
    cam((0, -5.6, 1.45), (0, 0, .90), 64)


if __name__ == "__main__":
    globals()[sys.argv[1]]()
    shoot(sys.argv[2])
