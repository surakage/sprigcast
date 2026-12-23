"""Puts a critter into one of Chat Walkers' poses (critter_rig.Pose, the same frames the drawn critters use)."""
from kit import *

ART = .0112  # one unit of the drawn art, here
SIDE = ("walk", "run", "guard", "punch", "hit", "dodge", "ko")
LAUGH = {"wave", "cheer", "dance", "call"}


def show(objects, on):
    for o in objects:
        o.hide_render = not on


def _tube_verts(o, ps, rs, n, seg):
    """Lay an arm's tube along ps (same corners as tube() made)."""
    t = tube("tmp", None, ps, rs, o.data.materials[0], n=n, seg=seg)
    co = np.empty(len(t.data.vertices) * 3, np.float32)
    t.data.vertices.foreach_get("co", co)
    me = t.data
    bpy.data.objects.remove(t)
    bpy.data.meshes.remove(me)
    o.data.vertices.foreach_set("co", co)
    o.data.update()


def _height(P):
    return P["up"] + P["lift"] + 60 * (P["sy"] - 1)


def pose(c, action, i, run):
    """action's i-th picture; run: all its Poses, as dicts."""
    P = run[i]
    if action == "sleep":  # level, whatever the drawn one did
        P = {**P, "tilt": 0, "lean": 0}
    if action == "ko" and c.belly_up and -100 < run[-1]["tilt"] < -60:  # a beetle rolls right over, legs in the air
        over = min(1.0, P["tilt"] / run[-1]["tilt"])
        P = {**P, "tilt": P["tilt"] * 2.1, "lift": P["lift"] - over * (c.tall - c.belly_up) / ART}
    loops = action in ("walk", "run", "idle", "sleep", "dance", "guard", "cheer", "flail")
    before = run[i - 1] if i or loops else P
    earlier = run[i - 2] if i > 1 or loops else before
    # what hangs loose follows a moment behind: ears and tails fly up as it drops, and flop as it rises
    trail = max(-1.6, min(1.6, -.16 * (.6 * (_height(P) - _height(before)) + .4 * (_height(before) - _height(earlier)))))
    b, rest = c.b, c.rest
    for o, (loc, rot) in rest.items():
        o.location, o.rotation_euler, o.scale = loc, rot, (1, 1, 1)
    side = action in SIDE
    H = c.tall
    yaw = c.side_yaw if side or action == "sleep" and c.tuck else .85 if action == "sleep" and c.poses_ else c.front_yaw
    if action == "dance" and i >= 16:  # the spin, really turning
        yaw += min(1.0, (i - 16 + .5) / 15) * math.tau
    b["place"].location = (P["along"] * ART, 0, P["lift"] * ART)
    tilt = math.radians(P["tilt"])
    mid = Vector((0, 0, H * .5))
    b["tilt"].rotation_euler = (0, tilt, 0)
    b["tilt"].location = mid - Euler((0, tilt, 0)).to_matrix() @ mid
    b["sq"].scale = (P["sx"], P["sx"], P["sy"])
    b["sq"].rotation_euler = (0, P["lean"] * .0095, 0)
    b["yaw"].rotation_euler = (0, 0, yaw)
    b["hips"].location.z += P["up"] * ART
    if action == "ko" and c.belly_up:  # its horn or feelers fold down in front of it, along the ground
        for o in rest:
            if o.name.startswith(("fern", "antenna")):
                o.rotation_euler.x += 1.35 * min(1.0, P["tilt"] / -170)
            elif o.name.startswith("flame"):  # and a fire on its back burns low
                o.scale = [1 - .85 * min(1.0, P["tilt"] / -170)] * 3
    turn = P["turn"] * (.0 if side else .30)
    if c.head:
        b[c.head].rotation_euler.z += turn
        b[c.head].rotation_euler.x += -.05 if side else 0
    else:
        b["hips"].rotation_euler.z += turn * .8
    if P.get("nod"):  # looking up (Critter Catch: a call, the Basket overhead)
        b[c.head or "hips"].rotation_euler.x -= P["nod"] * (.75 if c.head else .30)
    beat = P["sway"]
    for o, x, y, z, lag in c.swayers:
        v = 1.35 * beat * math.cos(lag) + math.sin(lag) * math.sin(i / len(run) * math.tau * max(1, round(len(run) / 8))) + trail
        o.rotation_euler = [a + v * q for a, q in zip(o.rotation_euler, (x, y, z), strict=True)]
    ph = (i - 4) / 12 * math.tau if action == "wave" and 4 <= i < 16 else None
    if ph is not None:  # it waves with its whole self
        b["sq"].rotation_euler.y += .06 * math.sin(ph)
        b["hips"].location.z += .035 * abs(math.sin(ph))
        if c.head:
            b[c.head].rotation_euler.y += .11 * math.sin(ph - .6)
    if ph is not None or action == "cheer":
        w = 2 * ph if ph is not None else i / len(run) * math.tau * 2
        for name in ("tail", "tail-1", "tail1"):
            t = b.get(name)
            if t is not None and all(t is not o for o, *_ in c.wavers):  # a happy tail wags
                t.rotation_euler.z += .60 * math.sin(w)
                t.rotation_euler.y += .45 * math.sin(w)
    if action in ("walk", "run") and P["step"] is not None and not c.creeps:  # its weight goes from foot to foot
        a = P["step"] * math.tau
        k = P["stride"]
        b["hips"].rotation_euler.y += .075 * k * math.sin(a)
        b["hips"].rotation_euler.z += .10 * k * math.sin(a)
        if c.head:
            b[c.head].rotation_euler.z -= .10 * k * math.sin(a)
            b[c.head].rotation_euler.x += .07 * math.cos(2 * a)
    if action == "sleep":
        _asleep(c, min(1.0, (.45, .85, 1)[min(i, 2)]), beat)
    # eyes and mouth
    how = P["eyes"]
    if how == "happy" and c.wide_eyed:
        how = "open"
    for e, looks in c.eyes:
        for name, objects in looks.items():
            show(objects, name == ("open" if how == "half" else how))
        e.scale = (1.04, 1, .5) if how == "half" else (1, 1, 1)
    laugh = action in LAUGH and how != "shut" or action == "jump" and 4 <= i <= 11 or how == "hurt" or action == "dodge" and i > 3 or action == "spawn" and 2 <= i <= 15
    for smile, wide in c.mouths:
        show(smile, not laugh)
        if wide is not smile:
            show(wide, laugh)
    if c.brows is None:
        c.brows = [o for o in bpy.data.objects if o.get("brow") == 1]
    show(c.brows, not side)  # going past, the far brow would stick out beyond its face
    # legs
    step, stride, tuck = P["step"], P["stride"], P["tuck"]
    legs = c.legs
    if c.poses_:
        lies = action == "sleep" and i > 0  # curled up like a loaf, paws tucked under its chest
        up = step is not None or lies
        show(c.poses_[0], not up)
        show(c.poses_[1], up)
        if up:  # off its haunches: body level, head up, along on all fours
            legs, level = c.stands, 1.12
            b["hips"].rotation_euler.x += level
            b["hips"].location.z += c.up_high - rest[b["hips"]][0].z + .03
            for name in (c.head, "tail"):
                if name in b:
                    b[name].rotation_euler.x -= level * (.98 if name != "tail" else .75)
            if lies:
                b["hips"].location.z -= .25
                b["hips"].rotation_euler.x += .25
                b[c.head].location.z -= .14
                for leg, foot, _p in legs:
                    leg.location.z -= .25
                    leg.scale.z = .54
                    foot.scale.z = 1 / .54
            b[c.head].location.z += .10
            b[c.head].location.y += -.10
    for leg, foot, phase in legs:
        if step is not None and stride and leg in c.sideways:
            a = (step + phase) * math.tau
            leg.rotation_euler.z += (1 if leg.location.x > 0 else -1) * .38 * stride * math.sin(a)
            leg.location.z += .05 * max(0.0, math.cos(a)) * stride
        elif step is not None and stride:
            a = (step + phase) * math.tau
            up = max(0.0, math.cos(a)) * stride
            leg.rotation_euler.x += -.72 * stride * math.sin(a) + (0 if not c.creeps else 0)
            foot.rotation_euler.x += .72 * stride * math.sin(a) if c.kind == "web" else .45 * stride * math.sin(a) - .35 * up
            leg.location.z += .09 * up
        elif tuck:
            leg.location.z += .10 * max(0.0, tuck)
            leg.rotation_euler.x += (-.45 if phase % 1 < .5 else .35) * max(0.0, tuck)
            foot.rotation_euler.x += .5 * max(0.0, -tuck)
    if c.creeps:
        c.creeps(b, step, stride, beat)
    front, back = P["front"], P["back"]
    raised = max(0.0, (front[1] - .40) / .58) if front else 0.0
    other = max(0.0, (back[1] - .40) / .58) if back else 0.0
    if not c.arms and front:  # nothing but what it has: ears, wings, stalks, a leaf
        swing = (front[0] - .50) * 3.0 if action == "wave" else 0.0
        for o, axis, amount, which in c.wavers:
            v = (raised if which > 0 or action == "wave" and which == 0 else other)
            if action == "wave" and which < 0:
                v = 0.0
            o.rotation_euler = [a + q * (amount * v + swing * abs(amount) * .9 * (v > .3)) for a, q in zip(o.rotation_euler, axis, strict=True)]
        if c.poses_ and side and step is None:  # boxing: the near paw jabs, the far one keeps guard
            near, far = (o for o, _a, _n, _s in sorted((w for w in c.wavers if w[0].name.startswith("leg")), key=lambda w: w[3]))
            jab = max(0.0, min(1.0, (front[0] - .25) / .40)) if action == "punch" else .35
            near.rotation_euler.x = -1.75 * jab
            far.rotation_euler.x = -.9
    for w, s, amount in c.wings:
        v = {1: raised, -1: other}[s] if front or back else 0.0
        flap = (front[0] - .50) * 3.0 if action == "wave" and s > 0 else 0.0
        if step is not None or action in ("jump", "dance", "cheer"):
            flap += .35 * beat
        w.rotation_euler.y -= s * (amount * v + .5 * flap)
        if s in c.unfold:
            folded, wide = c.unfold[s]
            show(folded, v < .3)
            show(wide, v >= .3)
    bpy.context.view_layer.update()
    if c.arms:
        _arms(c, action, i, P, side)
        bpy.context.view_layer.update()


def _asleep(c, k, beat):
    """Settles down: into its shell if it has one, else its legs fold and its head sinks. k: how far, 0..1."""
    b = c.b
    if c.tuck:
        for o, to in c.tuck:
            o.scale = [max(.001, 1 - k)] * 3
            if to:
                o.location = o.location.lerp(Vector(to), k)
        b["hips"].location.z -= c.settle * k
        if not c.settle:
            b["shell"].location.z -= c.low * k
        return
    if c.legs and not c.creeps and not c.poses_:
        z = b["hips"].location.z
        high = max(leg.location.z + z for leg, _f, _p in c.legs)
        down = (.62 if high > .30 else .40) * k
        for leg, foot, _p in c.legs:
            leg.scale.z = 1 - down
            foot.scale.z = 1 / (1 - down)  # (its paws stay as thick as they are)
        b["hips"].location.z -= (high - .05) * down
    if c.head:
        b[c.head].rotation_euler.x += (.17 + .02 * beat) * k
        b[c.head].location.z -= .03 * k


def _arms(c, action, i, P, side):
    H, frame = c.tall, c.b["sq"].matrix_world
    # the hand the drawn poses call "front" is the one nearer the way it faces: on your right when it faces you,
    # and the near one when it goes past
    lead = -1 if side else 1
    for s, a in c.arms.items():
        want = P["front"] if s == lead else P["back"]
        body = a["par"].matrix_world
        shoulder = body @ a["at"]
        L = a["long"]
        look = "relax"
        if want is None:
            swing = 0.0
            if P["step"] is not None:
                swing = math.sin((P["step"] + (0 if s > 0 else .5)) * math.tau) * P["stride"]
            out, fwd, drop = (*a["rest"], .93)[:3]
            hang = Vector((s * L * (out + .05 * P["sway"]), L * (fwd + .62 * swing), -L * (drop - .16 * abs(swing))))
            wrist = body @ (a["at"] + hang)
            pole = body.to_3x3() @ Vector((s * .5, .8, -.2))
        else:
            fwd, up = want
            if action == "wave" and s == lead:
                k = min(1.0, max(0.0, (up - .5) / .3))
                swing = (fwd - .50) / .13 if i >= 4 else 0.0  # -1 .. 1 across
                x = (c.half * 1.02 + .20 + .13 * swing) * (.75 + .25 * k)
                wrist = frame @ Vector((x, -.30, H * (.36 + (.20 + c.wave_up) * k) + .02 * (1 - abs(swing))))
                pole = Vector((.55, -.1, -1))
                look = "open" if k > .4 else "relax"
            else:
                reach = c.reach if up > .6 else 1.0 + (c.reach - 1) * .4
                x = min(fwd * H * reach, c.half + .60) if side else fwd * H * reach
                y = -.28 if s == lead or not side else .18
                if side and s == lead:  # past a round body, not inside it
                    y = min(y, shoulder.y - .10, -1.08 * c.half)
                z = up * H * (.92 if up > .7 else 1)
                if side and s == lead and not c.head and up < .7:  # its face is on its body: the arm swings below it
                    x, z = x * .72, min(z * .55, H * .26)
                wrist = frame @ Vector((x, y, z))
                pole = Vector((.4 * (1 if x > 0 else -1), -.9 if side and s == lead else .1, -1))
                look = "fist" if action in ("guard", "punch", "hit", "dodge") else "open" if up > .55 else "relax"
        reachv = wrist - shoulder
        most = L * (1.55 if action == "punch" and s == lead else 1.35)  # (it steps in to land one: no rubber arms)
        if reachv.length > most:
            wrist = shoulder + reachv.normalized() * most
            reachv = wrist - shoulder
        d = reachv.length
        way = reachv.normalized()
        pole = pole - way * pole.dot(way)
        pole = pole.normalized() if pole.length > 1e-4 else Vector((0, 0, -1))
        bend = math.sqrt(max(0.0, (L / 2) ** 2 - (d / 2) ** 2)) if d < L else 0.0
        elbow = shoulder + reachv * .5 + pole * (bend * .95 + .015)
        if want is not None and side and s == lead:
            elbow.y = min(elbow.y, -1.02 * c.half)
        _tube_verts(a["o"], [shoulder, shoulder.lerp(elbow, .55) + pole * bend * .10, elbow, elbow.lerp(wrist, .5) + pole * bend * .06, wrist], a["rs"], a["n"], a["seg"])
        # the hand carries on from the forearm; a waving hand tips further over at each end, palm to you
        down = (wrist - elbow).normalized()
        if look == "open":
            tip = .50 * ((P["front"][0] - .50) / .13) if action == "wave" and i >= 4 else 0.0
            down = (Vector((.22 + tip, -.05, 1.0)) if action == "wave" else (down + Vector((s * .15, 0, .5)))).normalized()
            palm = Vector((0, -1, 0))
        elif look == "fist":
            palm = Vector((0, 0, -1)) if abs(down.z) < .8 else Vector((0, -1, 0))
            palm = palm + Vector((0, -.8, 0))
        else:
            palm = body.to_3x3() @ Vector((-s, .25, 0))
        z = -down
        y = -(palm - down * palm.dot(down)).normalized()
        x = y.cross(z)
        k = 1.0 + (P.get("fist", 1.0) - 1.0) * .55 if look == "fist" and s == lead else 1.0
        m = Matrix((x, y, z)).transposed().to_4x4()
        a["hand"].matrix_world = Matrix.Translation(wrist) @ m @ Matrix.Scale(k, 4)
        seen = {id(o) for o in a["looks"][look]}
        for objects in a["looks"].values():
            for o in objects:
                o.hide_render = id(o) not in seen
