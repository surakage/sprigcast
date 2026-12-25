"""ghostfilm.py <kind> <out dir> [move[/i/i...],...]: every picture of the 13 Chat Walkers moves for Sheetling, Quiltghost
and Hearthaunt, on owlfilm.py's machinery (same frame and pose keys; the cloth arms are the "wings"). A cloth ghost
never touches the ground: it hovers and bobs, drifts along leaning into the way it goes with its hem trailing behind,
billows up big to say boo and lunges for its attack, flattens to dodge, sinks into a soft heap to sleep, and when it
is knocked out it flutters down like a dropped sheet. With STAGE=1 PX=165: Critter Catch's moves and standing loop."""
import math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghost
import owlfilm as OF
from owlfilm import K, keys, mixw, ez, cl, tau, pi

OF.R = ghost
OF.HOVER = 0   # it floats by its own moves, with no wings to beat
OF.APP_TALL = {"sheetling": 1.12, "quiltghost": 1.18, "hearthaunt": 1.62}
OF.SIT.update(swx=0.0, swy=0.0, cL=1, cR=1)  # swx, swy: which way the hem swings (its own right, its own back)
HOVER = .10
A_REST = ((.21, -.01, -.15), (.65, 0, -.76), (-.76, 0, -.65))
A_OUT = ((.27, -.02, .02), (1, 0, .1), (0, 0, -1))        # held out to its sides
A_UP = ((.20, -.04, .20), (.45, 0, .9), (-.9, 0, .45))     # thrown up
A_FWD = ((.10, -.25, .02), (.1, -1, .1), (-1, 0, 0))       # stretched out ahead
A_BOO = ((.22, -.14, .18), (.5, -.4, .77), (-.6, -.5, .6)) # up and forward: boo!
A_BACK = ((.16, .16, -.12), (.3, .8, -.5), (-.9, .3, -.2)) # trailing behind
A_TUCK = ((.10, -.20, -.08), (-.4, -.6, -.7), (-.6, .6, -.5))  # folded in front of itself


def move(action, i):
    n = OF.N[action]
    u = i / n
    f = lambda x: x / (n - 1)
    face = dict(eyes="open", look=(0, 0), blink=0, mouth="shut")
    if OF.STAGE and action not in ("idle", "run"):
        return stage_move(action, i)
    if action == "idle":
        # 0-7 a slow bob in the air, the hem stirring; 8-23 it looks about, turning its top; 24-25 the first picture, eyes shut
        if 8 <= i < 24:
            w = math.sin(tau * (i - 8) / 16)
            k = K(both=A_REST, turn=.55 * w, tilt=.10 * w, twist=.10 * w, swx=-.04 * w, lift=HOVER + .012 * math.sin(tau * (i - 8) / 8))
            face["look"] = (.6 * w, 0)
            face["eyes"] = "shut" if i == 16 else "open"
        else:
            b = .5 - .5 * math.cos(tau * i / 8) if i < 8 else 0.0
            k = K(both=A_REST, lift=HOVER + .010 * b, sz=1 + .008 * b, swy=.012 * b)
            face["eyes"] = "shut" if i >= 24 else "open"
    elif action == "walk":  # a drift: leaning into it, bobbing gently, hem and arms trailing
        b = math.sin(tau * 2 * u)
        k = K(both=mixw(A_REST, A_BACK, .45 + .1 * b), lean=.16, nod=-.12, lift=HOVER + .025 * b, swy=.09 - .03 * b, swx=.03 * math.sin(tau * u), sz=1 + .015 * b, tuft=-.2)
        face["look"] = (.25, 0)
    elif action == "run":  # a whoosh: stretched out flat, arms reaching ahead, the hem streaming behind
        b = math.sin(tau * 2 * u)
        k = K(both=A_FWD, lean=.50, nod=-.40, lift=HOVER + .05 + .02 * b, swy=.20 + .05 * b, swx=.04 * math.sin(tau * 2 * u + 1), sz=1.07, sx=.96, tuft=-.5)
        face["look"] = (.25, 0)
        face["mouth"] = "open"
    elif action == "jump":  # the game lifts it: 0-3 gathers itself, 4-11 stretched tall with arms up and the hem flared, 12-13 squash, 14-15 settled
        air = K(both=A_UP, sz=1.10, sx=.95, lift=HOVER, swy=0, tuft=.4)
        tab = [(0, K(both=A_REST, lift=HOVER)), (f(2.5), K(both=A_TUCK, sz=.84, sx=1.10, lift=HOVER - .05, nod=.08)), (f(4.5), air), (f(8), K(**{**air, "sz": 1.06, "sx": .98})), (f(11), air),
               (f(12.5), K(both=A_OUT, sz=.86, sx=1.09, lift=HOVER - .05)), (1.0, K(both=A_REST, lift=HOVER))]
        k = keys(tab, u * n / (n - 1))
        face["eyes"] = "happy" if 5 <= i <= 11 else "open"
    elif action == "wave":  # 0-3 an arm comes up; 4-15 it waves, the whole ghost swaying a little with it
        up = ez(cl(i / 4))
        w = math.sin(max(0.0, (i - 4) / 12) * tau * 2) * up
        wv = ((.24 + .03 * w, -.05, .16), (.45 + .40 * w, -.1, .85), (-.85, 0, .45))
        k = K(L=A_REST, R_=mixw(A_REST, wv, up), tilt=.08 * up + .05 * w, roll=-.04 * up, lift=HOVER + .01 * w, swx=.03 * w, tuft=.3 * up)
        face["eyes"] = "happy" if i >= 5 else "open"
    elif action == "dance":  # swings side to side, an arm flung out each way in turn
        b = u * 8
        hop = abs(math.sin(pi * b))
        side = 1 if int(b) % 2 == 0 else -1
        k = K(L=mixw(A_REST, A_OUT, hop if side > 0 else .2), R_=mixw(A_REST, A_OUT, hop if side < 0 else .2), lift=HOVER + .05 * hop, sz=.95 + .09 * hop, sx=1.03 - .05 * hop,
              roll=.14 * side * hop, tilt=.10 * side * hop, swx=-.08 * side * hop, tuft=.3 * hop)
        face["eyes"] = "happy"
    elif action == "sleep":  # 0-3 it sinks to the ground and settles into a soft heap; 4-11 slow breaths
        d = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0
        k = K(both=mixw(A_REST, A_TUCK, .5 * d), lift=HOVER * (1 - d), sz=1 - .22 * d + .015 * br, sx=1 + .12 * d, nod=.18 * d + .02 * br, tilt=.10 * d, tuft=-.7 * d)
        face["eyes"] = "half" if i == 0 else "shut"
    elif action == "guard":  # shrinks back behind its raised arms
        w = math.sin(tau * u)
        k = K(both=mixw(A_BOO, A_TUCK, .35 + .06 * w), lean=-.10, hy=.03, lift=HOVER + .006 * w, sz=.95, sx=1.04, swy=-.05, tuft=.3)
        face["look"] = (.25, .1)
    elif action == "punch":  # boo: it billows up big with its arms high, then lunges, mouth wide
        tab = [(0, K(both=A_REST, lift=HOVER)), (f(2), K(both=A_UP, sz=1.16, sx=1.12, lean=-.16, hy=.04, lift=HOVER + .06, swy=-.06, tuft=.6)),
               (f(4), K(both=A_BOO, sz=1.06, sx=1.10, lean=.42, hy=-.17, nod=-.30, lift=HOVER + .04, swy=.16, tuft=.4)),
               (f(5), K(both=A_BOO, sz=1.04, sx=1.08, lean=.38, hy=-.18, nod=-.26, lift=HOVER + .04, swy=.10, tuft=.4)),
               (f(7), K(both=A_OUT, lean=.06, hy=-.04, lift=HOVER + .01)), (1.0, K(both=A_REST, lift=HOVER))]
        k = keys(tab, u * n / (n - 1))
        face["look"] = (.25, 0)
        face["mouth"] = "open" if 2 <= i <= 6 else "shut"
    elif action == "hit":  # blown back like washing in a gust
        j = (1.0, .85, .6, .35, .15, .05)[i]
        k = K(both=mixw(A_REST, A_OUT, .8 * j), lean=-.30 * j, hy=.08 * j, nod=-.16 * j, sx=1 - .06 * j, sz=1 + .05 * j, lift=HOVER + .02 * j, swy=-.16 * j, tuft=-.5 * j)
        face["eyes"] = "hurt" if i < 4 else "open"
        face["mouth"] = "open" if i < 3 else "shut"
    elif action == "dodge":  # flattens right down, low and wide, and slips back
        j = (.5, 1.0, 1.0, .7, .35, .1)[i]
        k = K(both=mixw(A_REST, A_OUT, .5 * j), hy=.10 * j, sz=1 - .30 * j, sx=1 + .14 * j, lean=.10 * j, lift=HOVER * (1 - .7 * j), swy=-.05 * j, tuft=-.6 * j)
        face["look"] = (.25, .2)
    elif action == "ko":  # goes limp and flutters down like a dropped sheet, and lies flat (the game makes the dust)
        j = (0, .2, .5, .85, 1.03, 1.0, 1.0)[min(i, 6)]
        sl = cl(j * 1.5)
        k = K(both=mixw(A_REST, A_OUT, .8 * sl), lean=-1.55 * j, hy=.10 * j, nod=-.08 * sl, sz=1 - .38 * cl(j * 1.2 - .2), sx=1 + .08 * sl, lift=HOVER * (1 - sl) if i < 4 else 0, swy=-.10 * sl * (1 - cl(j)), tuft=-.6 * sl)
        face["eyes"] = "hurt" if i < 3 else "out"
        face["mouth"] = "open"
    else:  # cheer: bobbing up and down with both arms thrown up
        hop = abs(math.sin(pi * u * 2))
        k = K(both=mixw(A_OUT, A_UP, .3 + .7 * hop), sz=.94 + .12 * hop, sx=1.04 - .06 * hop, lift=HOVER + .12 * hop, tilt=.06 * math.sin(tau * u * 2), swy=0, tuft=.4)
        face["eyes"] = "happy"
        face["mouth"] = "open"
    return k, face


def stage_move(action, i):
    """Critter Catch (the game moves and lifts it; nothing here leaves the spot)."""
    n = OF.SN[action]
    u = i / (n - 1)
    f = lambda x: x / (n - 1)
    face = dict(eyes="open", look=(0, 0), blink=0, mouth="shut")
    rest = K(both=A_REST, lift=HOVER)
    air = K(both=A_UP, lift=HOVER, sz=1.10, sx=.95, tuft=.4)
    glide = K(both=A_OUT, lift=HOVER, sz=1.03, sx=1.03, swy=.05, lean=-.06)
    squash = K(both=A_OUT, lift=HOVER - .06, sz=.84, sx=1.10, nod=.08)
    if action == "spawn":  # unfolds out of a little bundle, billows up, floats down and settles
        low = K(both=A_TUCK, lift=0, sz=.60, sx=.92, nod=.30, tuft=-.5)
        tab = [(0, low), (f(1.2), K(both=A_TUCK, lift=HOVER * .5, sz=1.12, sx=.94, tuft=.3)), (f(3), air), (f(5), K(**{**air, "sz": 1.05, "sx": 1.0})), (f(7), air), (f(9), glide),
               (f(10), squash), (f(12), K(both=A_OUT, lift=HOVER + .02, sz=1.05, sx=.98, tuft=.3)), (f(14.5), K(both=A_REST, lift=HOVER, sz=.99, sx=1.005)), (1.0, rest)]
        k = keys(tab, u)
        face["eyes"] = "shut" if i in (0, 10) else "happy" if 3 <= i <= 13 else "open"
    elif action == "burst":  # bursts out, drops, and shakes its cloth straight
        tab = [(0, air), (f(2.5), glide), (f(4), squash), (f(6), K(both=A_REST, lift=HOVER - .02, sz=.97, sx=1.02)), (f(13), K(both=A_REST, lift=HOVER - .01, sz=.98, sx=1.01)),
               (f(14.5), K(both=A_OUT, lift=HOVER + .01, sz=1.03, sx=.98, tuft=.3)), (1.0, rest)]
        k = keys(tab, u)
        if 5 <= i <= 13:
            s_ = math.sin(tau * (i - 5) / 4) * (1 - .1 * abs(i - 9))
            fl = mixw(A_REST, A_OUT, .5 + .4 * abs(s_))
            k.update(turn=.5 * s_, tilt=.12 * s_, twist=.14 * s_, roll=.05 * s_, swx=-.07 * s_, aL=fl[0], tL=fl[1], nL=fl[2], aR=fl[0], tR=fl[1], nR=fl[2], sx=1.04)
        face["eyes"] = "happy" if i < 3 else "shut" if i <= 13 else "open"
    elif action == "call":  # a long "oooo": it swells up tall, arms lifting, mouth round
        c = math.sin(pi * u) ** .8
        k = K(both=mixw(A_REST, A_BOO, .7 * c), lift=HOVER + .03 * c, sz=1 + .08 * c, sx=1 + .03 * c, nod=-.22 * c, lean=-.05 * c, tuft=.4 * c, swy=-.03 * c)
        face["mouth"] = "open" if c > .25 else "shut"
        face["eyes"] = "happy" if c > .6 else "open"
    elif action == "alarm":  # a start: it shoots up thin and stiff, arms out; then stares up, trembling
        j = (0, .5, .9, 1.0)[i] if i < 4 else 1.0
        t_ = (1, 0, -1, 0)[i - 4] if i >= 4 else 0
        k = K(both=mixw(A_REST, A_OUT, .8 * j), lift=HOVER + .03 * j, sz=1 + .12 * j, sx=1 - .08 * j, nod=-.28 * j, lean=-.06 * j, tuft=.6 * j, roll=.02 * t_, tilt=.03 * t_, swx=.02 * t_)
        face["mouth"] = "open" if j > .4 else "shut"
    elif action == "flail":  # shut in: it flaps its arms in turn and twists about
        w = math.sin(tau * i / n)
        k = K(L=mixw(A_REST, A_UP, .5 + .5 * w), R_=mixw(A_REST, A_UP, .5 - .5 * w), lift=HOVER + .02 * abs(w), roll=.12 * w, tilt=.10 * w, turn=.2 * w, swx=-.08 * w, lean=-.06, tuft=-.2)
        face["eyes"] = "hurt"
        face["mouth"] = "open"
    elif action == "stand":
        # the standing loop (72, seamless; 0 = the plain pose): a slow bob, the hem swaying, a drift of its top to each
        # side with the eyes leading and a blink in each, and one little lift of its arms
        u = i / n
        b2 = .5 - .5 * math.cos(tau * 2 * u)
        sway = math.sin(tau * u)
        turn = [(0, {"v": 0}), (.13, {"v": 0}), (.27, {"v": .55}), (.42, {"v": .62}), (.58, {"v": -.50}), (.72, {"v": -.58}), (.86, {"v": 0}), (1, {"v": 0})]
        yaw = float(keys(turn, u)["v"])
        eye = float(keys([(max(0.0, w - .035), v) for w, v in turn], u)["v"])
        far = math.exp(-((u - .36) / .05) ** 2) - math.exp(-((u - .66) / .05) ** 2)
        ruf = math.exp(-((u - .93) / .03) ** 2)
        k = K(both=mixw(A_REST, A_OUT, .6 * ruf), lift=HOVER + .014 * b2 + .01 * ruf, sz=1 + .008 * b2 + .02 * ruf, turn=yaw, tilt=.14 * far + .02 * sway, roll=.02 * sway, twist=.08 * yaw,
              swx=.025 * sway - .03 * yaw, swy=.012 * b2, tuft=.3 * ruf)
        face["look"] = (cl((eye - yaw) * 3 + eye * .6, -1, 1), 0)
        face["eyes"] = "shut" if i in (14, 15, 36, 37) else "open"
    else:  # look: 0-7 peers far to one side and back with a blink; 8-14 swings round into the run's first pose, facing screen-left
        if i < 8:
            w = -math.sin(pi * i / 7) ** .8 if 0 < i < 7 else 0.0
            k = K(both=A_REST, lift=HOVER, turn=.7 * w, tilt=.12 * w * abs(w), twist=.10 * w, swx=.04 * w)
            face["look"] = (cl(w, -1, 1), 0)
            face["eyes"] = "shut" if i == 6 else "open"
        else:
            q = ez((i - 8) / 6)
            go, gf = move("run", 0)
            k = keys([(0, rest), (1, go)], q)
            k["spin"] = -1.40 * q
            k["turn"] = -.5 * math.sin(pi * q)
            face["look"] = (-.6 * math.sin(pi * q), 0)
            face["mouth"] = "open" if q > .7 else "shut"
    return k, face


OF.move = move
owl_frame = OF.pose_frame


def pose_frame(m, action, i):
    """The owl's, then the cloth: the lower it hangs, the more the hem swings the way the move says."""
    V, A = owl_frame(m, action, i)
    k, _ = OF.move(action, i)
    sx_, sy_ = float(k.get("swx", 0)), float(k.get("swy", 0))
    if sx_ or sy_:
        kk = m.L["size"]
        w = np.clip((.50 * kk - m.V[:, 2]) / (.40 * kk), 0, 1) ** 2
        yaw = (1.0 if action in OF.SIDE else .40) + float(k.get("spin", 0))
        c, s = math.cos(yaw), math.sin(yaw)
        v = np.array([c * sx_ - s * sy_, s * sx_ + c * sy_, 0.0]) * OF.APP_TALL[m.kind] / m.tall * kk
        V = V + (w[:, None] * v).astype(V.dtype)
    return V, A


OF.pose_frame = pose_frame
if __name__ == "__main__":
    OF.main()
