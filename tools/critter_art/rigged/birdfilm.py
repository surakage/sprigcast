"""birdfilm.py <kind> <out dir> [move[/i/i...],...]: every picture of the 13 Chat Walkers moves for Echick, Chorusparrow
and Harmonicrane, on owlfilm.py's machinery and most of its moves. Their own: a beak peck for the attack (all three),
the chick walks (it cannot fly yet), the sparrow and the crane hover and fly as owlfilm's fly() has every flyer do,
and the crane sleeps standing on one leg with its head laid back. With STAGE=1 PX=165: Critter Catch's moves and standing loop (the owl's)."""
import math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bird
import owlfilm as OF
from owlfilm import K, keys, mixw, ez, cl, tau, pi

OF.R = bird
OF.APP_TALL = {"echick": 1.02, "chorusparrow": 1.20, "harmonicrane": 1.95}
KIND = sys.argv[1] if len(sys.argv) > 1 else "echick"
if KIND == "echick":
    OF.HOVER = 0   # a chick cannot fly yet: it walks
if KIND == "harmonicrane":  # its wings rest with the flight feathers trailing behind: say so in the owl's rest pose
    L = bird.LOOKS[KIND]
    m0 = bird.build(KIND, cache=f"{os.path.dirname(os.path.abspath(__file__))}/{KIND}.npz")
    a = m0.arms[1]
    rest = tuple((a["Wr"] - a["S"]) / (L["size"] * np.array([1, 1, L["wing"]])))
    OF.REST, OF.W_REST = rest, (rest, tuple(a["T0"]), OF.IN)
    OF.SIT.update(aL=rest, aR=rest, tL=tuple(a["T0"]), tR=tuple(a["T0"]))
    OF.W_HALF = ((.16, .10, -.36), (.35, .5, -.8), (-.9, 0, -.45))
owl_move = OF.move


def move(action, i):
    if OF.STAGE and action not in ("idle", "run"):
        return owl_move(action, i)
    n = OF.N[action]
    u = i / n
    f = lambda x: x / (n - 1)
    face = dict(eyes="open", look=(0, 0), blink=0)
    if action == "punch":  # a peck: the head draws back, then the beak jabs out and down
        tab = [(0, K()), (f(2), K(both=OF.W_HALF, lean=-.16, hy=.03, nod=-.30, tuft=.4)), (f(4), K(both=OF.W_BACK, lean=.50, hy=-.12, nod=.30, jaw=.5, tail=-.4, tuft=-.2, sz=1.04)),
               (f(5), K(both=OF.W_BACK, lean=.46, hy=-.12, nod=.36, jaw=.2, tail=-.4, tuft=-.2)), (f(7), K(both=OF.W_HALF, lean=.08, hy=-.02)), (1.0, K())]
        k = keys(tab, u * n / (n - 1))
        face["look"] = (.25, 0)
    elif action == "sleep" and KIND == "harmonicrane":  # on one leg, the other drawn up, its head laid back along its body
        d = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0
        k = K(sz=1 + .008 * br, turn=1.15 * d, nod=.28 * d + .02 * br, tilt=.16 * d, fR=(0, -.03 * d, .26 * d), cR=d, thR=.9 * d, roll=.03 * d, tuft=-.4 * d)
        face["eyes"] = "half" if i == 0 else "shut"
    else:
        return owl_move(action, i)
    return k, face


OF.move = move
if __name__ == "__main__":
    OF.main()
