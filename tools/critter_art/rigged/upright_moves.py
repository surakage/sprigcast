"""upright_moves.py: moves for upright critters on the raccoon's rig that do not run on all fours or slash with claws
(clay.py's golems, mask.py's spirits and tree). Each is a MOVES hook for family_film.py: f(m, i, n) -> (pose, film
values). stomp_run: a heavy pounding run. slam: both fists up over the head and down. drift / dash: a legless spirit
floating along, slow and fast. butt: a spirit rears back and rams with its mask."""
import math

tau, pi = math.tau, math.pi
ez = lambda x: x * x * (3 - 2 * x)
cl = lambda x, a=0.0, b=1.0: max(a, min(b, x))


def keyed(keys, u):
    for (u0, v0), (u1, v1) in zip(keys[:-1], keys[1:]):
        if u <= u1:
            return v0 + (v1 - v0) * ez((u - u0) / (u1 - u0))
    return keys[-1][1]


def stomp_run(heavy=1.0):
    def f(m, i, n):
        u = i / n
        a = tau * u
        sw = math.sin(a)
        land = abs(math.cos(a)) ** 3  # each foot comes down hard: twice a loop
        fly = abs(math.sin(a)) ** 1.5
        p = {"hips": (0, 0, -.035 * land * heavy, .10 * sw, .20), "chest": (-.16 * sw, .06 * land, 0), "head": (.06 * sw, -.10 + .05 * land, 0),
             "hand": {s: (s * .26, -.10 + .26 * sw * s, -.30 + .08 * abs(sw)) for s in (-1, 1)}, "open": {1: .2, -1: .2},
             "leg": {s: .20 - .80 * sw * s for s in (-1, 1)}, "tail": (.3 * sw, .5), "ear": {1: -.08 * land, -1: .08 * land},
             "look": (.25, 0), "eyes": "open", "mouth": "open" if fly > .5 else "shut"}
        return p, dict(lift=6 * fly / heavy, sx=1 + .05 * land * heavy, sy=1 - .05 * land * heavy)
    return f


def slam(reach=1.0):
    def f(m, i, n):
        u = i / (n - 1)
        up = keyed([(0, 0), (.30, 1), (.40, 1), (.52, 0), (1, 0)], u)
        dn = keyed([(0, 0), (.38, 0), (.52, 1), (.70, 1), (1, 0)], u)
        rest = (.24, -.10, -.36)
        high = (.20, -.12, .50)
        low = (.13, -.50, -.22)
        hand = {s: tuple((r + (h - r) * up + (l - r) * dn) * (s if k == 0 else 1) for k, (r, h, l) in enumerate(zip(rest, high, low))) for s in (-1, 1)}
        lean = -.16 * up + .34 * dn
        p = {"hips": (0, .04 * up - .10 * dn, .03 * up - .07 * dn, 0, lean), "chest": (0, -.10 * up + .20 * dn, 0), "head": (0, .10 * up - .16 * dn, 0),
             "hand": hand, "pole": {s: (s * .9, .5, .1) for s in (-1, 1)}, "open": {1: .0, -1: .0},
             "leg": {1: lean + .40 * dn - .10 * up, -1: lean - .30 * dn}, "tail": (0, .5 + .5 * dn), "look": (.25, -.2 * dn),
             "eyes": "open", "mouth": "open" if .25 < u < .8 else "shut"}
        return p, dict(along=(13 * dn - 4 * up) * reach, lift=5 * up * (1 - dn), sx=1 + .07 * dn - .03 * up, sy=1 - .06 * dn + .04 * up)
    return f


def drift(m, i, n):
    u = i / n
    a = tau * u
    s1, c1 = math.sin(a), math.cos(a)
    p = {"hips": (0, 0, 0, .06 * s1, .10), "chest": (.06 * s1, 0, 0), "head": (.05 * s1, .03 * c1, .04 * s1),
         "hand": {s: (s * .24, -.08 - .08 * s1 * s, -.34 + .03 * c1) for s in (-1, 1)}, "open": {1: .5, -1: .5}, "leg": {1: 0.0, -1: 0.0},
         "tail": (.7 * math.sin(a - .8), .45 + .15 * c1), "ear": {1: .06 * s1, -1: -.06 * s1}, "look": (.25, 0), "eyes": "open", "mouth": "shut"}
    return p, dict(lift=4 * math.sin(a - .5), tilt=2.5 * s1, sy=1 + .015 * c1, sx=1 - .008 * c1)


def dash(m, i, n):
    u = i / n
    a = tau * 2 * u
    s1 = math.sin(a)
    p = {"hips": (0, 0, 0, 0, .42), "chest": (0, .08, 0), "head": (0, -.30, 0),
         "hand": {s: (s * .27, .22 + .03 * s1 * s, -.20) for s in (-1, 1)}, "open": {1: .8, -1: .8}, "leg": {1: 0.0, -1: 0.0},
         "tail": (.5 * math.sin(a - 1), 1.2 + .2 * s1), "ear": {1: -.25, -1: .25}, "look": (.3, 0), "eyes": "open", "mouth": "open"}
    return p, dict(lift=3 * s1, sx=1.04, sy=.97, tilt=1.5 * math.sin(a + .6))


def butt(m, i, n):
    u = i / (n - 1)
    back = keyed([(0, 0), (.26, 1), (.40, 0), (1, 0)], u)
    go = keyed([(0, 0), (.28, 0), (.46, 1), (.64, 1), (1, 0)], u)
    lean = -.22 * back + .50 * go
    p = {"hips": (0, 0, 0, 0, lean), "chest": (0, -.08 * back + .12 * go, 0), "head": (0, .12 * back - .22 * go, 0),
         "hand": {s: (s * (.24 + .06 * go), -.08 + .30 * go - .10 * back, -.34 + .12 * go) for s in (-1, 1)}, "open": {1: .9, -1: .9}, "leg": {1: 0.0, -1: 0.0},
         "tail": (0, .4 + 1.0 * go - .3 * back), "ear": {1: -.2 * go, -1: .2 * go}, "look": (.25, 0), "eyes": "open", "mouth": "open" if go > .4 else "shut"}
    return p, dict(along=17 * go - 5 * back, lift=4 * back - 3 * go, sx=1 + .06 * go - .03 * back, sy=1 - .05 * go + .03 * back, tilt=-4 * back + 3 * go)
