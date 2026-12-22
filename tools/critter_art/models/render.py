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
    s.cycles.max_bounces = 3
    s.cycles.denoising_quality, s.cycles.denoising_prefilter = "FAST", "NONE"  # (three times quicker, and it looks the same)
    s.render.resolution_x, s.render.resolution_y = W, H
    cam = s.camera
    cam.data.ortho_scale = W / PX
    aim = Vector((0, 0, 1.22))
    cam.location = (0, -10, 2.35)
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    for l in bpy.data.lights:
        l.energy *= .86
    return s


def build(name):
    c = cast.ALL[name]()
    c.rest = {o: (o.location.copy(), o.rotation_euler.copy()) for o in c.b.values()}
    return c


def main():
    name, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    s = setup(int(os.environ.get("SMP", "10")))
    data = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "poses.json")))[name]["actions"]
    c = build(name)
    os.makedirs(out, exist_ok=True)
    jobs = []
    for a in (want.split(",") if want else data):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(len(data[a]))]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    t, spots = time.time(), {}
    for a, i in jobs[share::of]:
        moves.pose(c, a, i, data[a][i])
        bone_, at = c.crown
        spot = world_to_camera_view(s, s.camera, c.b[bone_].matrix_world @ Vector(at))
        spots[f"{a}-{i:02d}"] = (round(spot.x * W, 1), round((1 - spot.y) * H, 1))
        shoot(f"{out}/{name}-{a}-{i:02d}.png")
    foot = world_to_camera_view(s, s.camera, Vector((0, 0, 0)))
    json.dump(dict(foot=(foot.x * W, (1 - foot.y) * H), heads=spots, half=c.half * PX, tall=c.tall * PX, px=PX), open(f"{out}/{name}.{share}.json", "w"))
    print("S/frame", round((time.time() - t) / max(1, len(jobs[share::of])), 2), len(jobs[share::of]))


main()
