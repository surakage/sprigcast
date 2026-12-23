"""render.py <critter> <out dir> [action[/i/i...],...]: every picture of every move, 75 pixels a unit."""
import json, os, sys, time
from kit import *
import cast, moves
from bpy_extras.object_utils import world_to_camera_view

PX = int(os.environ.get("PX", "75"))
W, H = round(4.6 * PX / 4) * 4, round(3.4 * PX / 4) * 4


def setup(samples):
    s = reset(100, samples)
    s.cycles.transparent_max_bounces = 16
    s.render.threads_mode, s.render.threads = "FIXED", int(os.environ.get("THR", "1"))
    s.cycles.max_bounces = 0
    s.cycles.use_denoising = False  # (three times quicker, and it looks the same)
    s.render.resolution_x, s.render.resolution_y = W, H
    cam = s.camera
    cam.data.ortho_scale = W / PX
    aim = Vector((0, 0, 1.22))
    cam.location = (0, -10, 2.35)
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    for l in list(bpy.data.lights):  # (the paint carries its own light)
        bpy.data.lights.remove(l)
    return s


def _tail(c):
    """A tail that curls out to one side goes on the side away from the way it faces: seen walking and waving."""
    t = c.b.get("tail")
    if t is None:
        return
    bpy.context.view_layer.update()
    into = t.matrix_world.inverted()
    parts = [o for o in t.children_recursive if o.type == "MESH"]
    far = [(into @ o.matrix_world @ v.co).x for o in parts for v in o.data.vertices]
    if not far or max(far) + min(far) < .12:
        return
    for o in [t, *t.children_recursive]:
        o.location.x *= -1
        o.rotation_euler.y *= -1
        o.rotation_euler.z *= -1
        if o.type == "MESH":
            for v in o.data.vertices:
                v.co.x *= -1
            o.data.flip_normals()


def build(name):
    cast.WHO[0] = name
    c = cast.ALL[name]()
    _tail(c)
    loose = [o for o, *_ in (*c.wavers, *c.swayers, *c.wings)]  # (some are a leaf or an ear, not a bone)
    c.rest = {o: (o.location.copy(), o.rotation_euler.copy()) for o in (*c.b.values(), *loose)}
    if c.tuck and "shell" in c.b:  # how far a shell is off the ground: let down that far when it sleeps in it
        bpy.context.view_layer.update()
        parts = [o for o in c.b["shell"].children_recursive if o.type == "MESH"]
        c.low = min((o.matrix_world @ v.co).z for o in parts for v in o.data.vertices)
    return c


def main():
    name, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    s = setup(int(os.environ.get("SMP", "8")))
    data = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.environ.get("POSES", "poses.json"))))[name]["actions"]
    c = build(name)
    os.makedirs(out, exist_ok=True)
    jobs = []
    for a in (want.split(",") if want else data):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(len(data[a]))]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    t, spots = time.time(), {}
    for a, i in jobs[share::of]:
        moves.pose(c, a, i, data[a])
        bone_, at = c.crown
        spot = world_to_camera_view(s, s.camera, c.b[bone_].matrix_world @ Vector(at))
        spots[f"{a}-{i:02d}"] = (round(spot.x * W, 1), round((1 - spot.y) * H, 1))
        shoot(f"{out}/{name}-{a}-{i:02d}.png")
    foot = world_to_camera_view(s, s.camera, Vector((0, 0, 0)))
    json.dump(dict(foot=(foot.x * W, (1 - foot.y) * H), heads=spots, half=c.half * PX, tall=c.tall * PX, px=PX), open(f"{out}/{name}.{share}.json", "w"))
    print("S/frame", round((time.time() - t) / max(1, len(jobs[share::of])), 2), len(jobs[share::of]))


main()
