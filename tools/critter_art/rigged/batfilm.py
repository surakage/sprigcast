"""batfilm.py <kind> <out dir> [move[/i/i...],...]: every picture of the 13 Chat Walkers moves for Dozebat, Lullaflap and
Dreamwing, on owlfilm.py's machinery (same frame, same pose keys, the wings are the arms), with a bat's own moves:
it walks on its feet like the owl and flies flat out to run (the user's rule for anything with legs and wings), sleeps wrapped up in its wings with
its ears drooped, guards behind its wings held like a cloak, and attacks with a swoop and a nip.
With STAGE=1 PX=165: Critter Catch's moves and standing loop."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bat
import owlfilm as OF
from owlfilm import K, keys, mixw, beat, ez, cl, W_HIGH, W_LOW, W_BACK, W_REST, W_HALF, W_OUT, tau, pi

OF.R = bat
OF.APP_TALL = {"dozebat": 1.02, "lullaflap": 1.26, "dreamwing": 1.52}
WRAP = ((.04, -.27, -.16), (-.45, -.1, -.9), (.2, 1, 0))   # a wing folded across its front, inner face to its chest
CLOAK = ((.05, -.29, .02), (-.45, -.1, -.9), (.2, 1, 0))    # held up in front like a cloak
TUCK = dict(fL=(0, .03, .05), fR=(0, .03, .05), cL=1, cR=1, thL=.9, thR=.9)
owl_move = OF.move


def move(action, i):
    if OF.STAGE and action not in ("idle", "run"):
        return owl_move(action, i)
    n = OF.N[action]
    u = i / n
    f = lambda x: x / (n - 1)
    face = dict(eyes="open", look=(0, 0), blink=0)
    if action == "run":  # flight, flat out: stretched forward, feet tucked up behind (owlfilm's fly() holds it in the air)
        ph = (2 * u) % 1
        bob = math.cos(tau * ph)
        k = K(both=beat(ph), lean=.62, nod=-.56, hz=.012 * bob, tuft=-.4, tail=-.3, jaw=.5, lift=.04 * bob, fL=(0, .08, .05), fR=(0, .08, .05), cL=1, cR=1, thL=1.2, thR=1.2)
        face["look"] = (.25, 0)
    elif action == "sleep":  # 0-3 it wraps itself in its wings and its ears droop; 4-11 slow breaths
        d = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0
        k = K(both=mixw(W_REST, WRAP, d), hz=-.02 * d, sz=1 - .04 * d + .012 * br, sx=1 + .04 * d, nod=.24 * d + .02 * br, tilt=.10 * d, tuft=-.7 * d)
        face["eyes"] = "half" if i == 0 else "shut"
    elif action == "guard":  # behind its wings, held up in front like a cloak, peeping over
        w = math.sin(tau * u)
        k = K(both=mixw(CLOAK, WRAP, .15 + .08 * w), hz=-.04 + .005 * w, lean=.08, nod=.10, tuft=.5, sx=1.03, sz=.97, fL=(.02, 0, 0), fR=(.02, 0, 0))
        face["look"] = (.25, .1)
    elif action == "punch":  # a swoop and a nip: up with a beat of the wings, then it darts in head first, wings swept back, and bites
        up_ = dict(fL=(0, .08, .04), fR=(0, .08, .04), cL=1, cR=1, thL=1.0, thR=1.0)
        tab = [(0, K()), (f(2), K(both=W_HIGH, lean=-.18, hy=.03, nod=.14, tuft=.4, lift=.20, **up_)),
               (f(4), K(both=W_BACK, lean=.60, hy=-.16, nod=-.50, jaw=1.0, tuft=-.3, lift=.14, **up_)),
               (f(5), K(both=W_BACK, lean=.56, hy=-.17, nod=-.46, jaw=.1, tuft=-.3, lift=.13, **up_)),
               (f(7), K(both=W_LOW, lean=.05, hy=-.03, lift=.05)), (1.0, K())]
        k = keys(tab, u * n / (n - 1))
        face["look"] = (.25, 0)
    elif action == "wave":  # 0-3 a wing comes up and out to its side, clear of its cheek; 4-15 it waves
        up = ez(cl(i / 4))
        w = math.sin(max(0.0, (i - 4) / 12) * tau * 2) * up
        wv = ((.31 + .03 * w, -.10, .30), (.80 + .25 * w, 0, .6), (0, -1, 0))
        k = K(R_=mixw(W_REST, wv, up), tilt=.08 * up + .04 * w, roll=-.04 * up, twist=-.06 * up, tuft=.3 * up, jaw=.4 * up, hz=.01 * up)
        face["eyes"] = "happy" if i >= 5 else "open"
    else:
        return owl_move(action, i)
    return k, face


def sleepy(action, i):  # Dozebat can hardly keep its eyes open
    k, face = move(action, i)
    if face.get("eyes", "open") == "open" and not (OF.STAGE and action in ("alarm", "flail", "burst")):
        face["eyes"] = "half"
    return k, face


OF.move = sleepy if len(sys.argv) > 1 and sys.argv[1] == "dozebat" else move
if __name__ == "__main__":
    OF.main()
