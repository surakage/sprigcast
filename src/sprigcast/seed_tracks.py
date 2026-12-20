"""Seed Race's maps and the rolling itself (no Qt): tracks of our own down a hill, and seeds that roll under gravity,
bump each other, bounce off the walls and pegs, speed up on boost pads and bog down in mud.

A map is a line of points from the top of its hill to the bottom, a width, and what stands on the track. `Track`
turns it into a smooth line with its slope and bends; `run` rolls a field of seeds down it ahead of time, in small
steps, and keeps where each seed is 24 times a second, so showing the race is only looking those places up.

Modes: "race" (first home wins), "knockout" (at three gates down the track the last seeds are knocked out).
"""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np

SEED_R = 1.5  # how big a seed is to the track (it is drawn a little bigger)
FPS = 24
STEPS_PER_FRAME = 2  # the rolling is worked out 48 times a second
PUSH, PULL, DRAG = 2.4, 26.0, 0.5  # a steady push, how hard the slope pulls, how the air holds back
BANK, SWING = 0.9, 0.55  # the track's dish brings seeds back to the middle; bends throw them outward
BOUNCE = 0.7
MOST_S = 150.0
RUN_UP, RUN_OFF = 14.0, 16.0  # level track behind the start line and past the finish
KNOCKOUT_GATES = (0.3, 0.52, 0.74)
KNOCKOUT_SHARE = 0.2
MODES = ("race", "knockout", "grand_prix")

# Each map: where it is, its look, its line (x across, z away: far and high first) and what stands on it:
# (how far down 0-1, side -1..1, "peg" | "bumper" | "boost" | "mud").
MAPS: tuple[dict[str, Any], ...] = (
    {"id": "tumble", "name": "Tumble Ridge", "theme": "meadow", "wide": 10.0, "drop": 30.0,
     "line": ((-30, 52), (-6, 54), (20, 50), (34, 40), (30, 28), (10, 26), (-12, 30), (-30, 24), (-36, 10),
              (-22, 0), (0, 2), (20, 6), (34, -4), (30, -18), (10, -22), (-8, -16), (-26, -22), (-30, -36),
              (-12, -44), (10, -40), (26, -46), (30, -54)),
     # how high the track is on the way down (how far 0-1, height): a plunge, a hump to climb, a ledge, a last dive
     "high": ((0.0, 30), (0.05, 29), (0.16, 17), (0.24, 15.5), (0.31, 19), (0.36, 18.5), (0.47, 9), (0.55, 8.5),
              (0.62, 11), (0.66, 10.5), (0.8, 3.5), (0.88, 3.2), (1.0, 0)),
     "wides": ((0.0, 10), (0.4, 10), (0.44, 15), (0.52, 15), (0.56, 10), (0.7, 10), (0.74, 6.6), (0.79, 6.6),
               (0.83, 11), (1.0, 11)),
     "on": ((0.1, 0.0, "boost"), (0.2, 0.0, "ramp"), (0.275, 1.0, "peg"), (0.275, -1.0, "peg"), (0.345, 0.0, "ramp"),
            (0.44, 0.0, "wall"), (0.47, 0.62, "peg"), (0.5, -0.62, "bumper"), (0.535, 0.0, "slider"),
            (0.645, 0.0, "ramp"), (0.7, 0.4, "boost"), (0.845, 0.0, "slider"), (0.875, 0.0, "slider"),
            (0.92, 0.5, "mud"), (0.92, -0.5, "boost"), (0.96, 0.0, "peg"))},
    {"id": "clover", "name": "Clover Hill", "theme": "meadow", "wide": 10.0, "drop": 17.0,
     "line": ((0, 52), (20, 40), (26, 24), (4, 10), (-22, 2), (-26, -14), (-6, -26), (18, -32), (20, -44), (6, -52)),
     "on": ((0.22, 0.0, "peg"), (0.3, -0.5, "boost"), (0.44, 1.0, "peg"), (0.44, -1.0, "peg"), (0.6, 0.0, "mud"),
            (0.74, 1.0, "bumper"), (0.86, -0.3, "boost"))},
    {"id": "switchback", "name": "Dusty Switchbacks", "theme": "canyon", "wide": 9.5, "drop": 19.0,
     "line": ((-30, 50), (10, 52), (32, 44), (30, 32), (-6, 28), (-30, 22), (-32, 10), (-4, 5), (26, 0),
              (28, -12), (0, -18), (-24, -24), (-24, -36), (-4, -42), (12, -50)),
     "on": ((0.12, 0.2, "boost"), (0.26, -1.0, "peg"), (0.36, 1.0, "peg"), (0.5, 0.0, "bumper"), (0.6, -0.5, "mud"),
            (0.7, 1.0, "peg"), (0.8, 0.0, "boost"), (0.9, -1.0, "peg"), (0.9, 1.0, "peg"))},
    {"id": "frost", "name": "Frost Drop", "theme": "snow", "wide": 10.5, "drop": 21.0,
     "line": ((4, 52), (-22, 44), (-34, 28), (-22, 12), (4, 12), (28, 16), (36, 2), (24, -14), (-2, -16),
              (-22, -24), (-22, -38), (-2, -46), (10, -52)),
     "on": ((0.15, 0.0, "boost"), (0.3, 1.0, "bumper"), (0.3, -1.0, "bumper"), (0.46, 0.0, "peg"),
            (0.55, 0.4, "boost"), (0.68, -1.0, "peg"), (0.68, 1.0, "peg"), (0.8, 0.0, "mud"), (0.92, 0.0, "peg"))},
    {"id": "lantern", "name": "Lantern Lane", "theme": "night", "wide": 9.0, "drop": 16.0,
     "line": ((22, 52), (6, 42), (22, 32), (8, 22), (22, 12), (2, 4), (-22, 10), (-34, -2), (-24, -18), (-2, -20),
              (16, -28), (16, -40), (0, -50)),
     "on": ((0.1, 0.0, "peg"), (0.2, 0.5, "boost"), (0.33, -1.0, "peg"), (0.45, 0.0, "bumper"), (0.58, 1.0, "peg"),
            (0.58, -1.0, "peg"), (0.7, 0.0, "boost"), (0.82, 0.3, "mud"), (0.93, -0.2, "bumper"))},
    {"id": "tide", "name": "Tide Run", "theme": "beach", "wide": 12.0, "drop": 15.0,
     "line": ((-28, 50), (-32, 34), (-28, 18), (-8, 8), (16, 8), (30, -4), (20, -20), (-6, -22), (-24, -32),
              (-14, -46), (4, -52)),
     "on": ((0.1, -1.0, "peg"), (0.14, 1.0, "peg"), (0.18, 0.0, "peg"), (0.22, -1.0, "peg"), (0.22, 1.0, "peg"),
            (0.36, 0.0, "boost"), (0.5, 0.4, "mud"), (0.5, -0.4, "mud"), (0.62, 0.0, "bumper"), (0.76, -0.4, "boost"),
            (0.88, 1.0, "peg"), (0.88, -1.0, "peg"))},
)


def _whirl() -> dict[str, Any]:
    """Whirl Hollow: in from the rim, two and a quarter turns down a bowl, into a burrow at the bottom, out of the
    hillside below and a last dash to the line."""
    line: list[tuple[float, float]] = [(-44.0, 50.0), (-30.0, 52.0)]
    turns, steps = 2.25, 30
    for k in range(steps + 1):
        angle = math.radians(115) - 2 * math.pi * turns * k / steps
        reach = 39.0 - 32.0 * k / steps
        line.append((round(reach * math.cos(angle), 2), round(12.0 + 0.78 * reach * math.sin(angle), 2)))
    burrow = len(line) - 1
    line += [(14.0, -20.0), (26.0, -34.0), (14.0, -44.0), (-8.0, -42.0), (-22.0, -50.0), (-12.0, -58.0)]
    return {"id": "whirl", "name": "Whirl Hollow", "theme": "canyon", "wide": 8.5, "drop": 26.0, "line": tuple(line),
            "high": ((0.0, 26), (0.06, 24.5), (0.72, 9.0), (0.8, 6.0), (0.9, 3.5), (1.0, 0.0)),
            "burrow": (burrow, burrow + 1),  # between these points of the line the seeds are underground
            "view": (0.0, 0.62, -0.8),
            "on": ((0.04, 0.0, "boost"), (0.14, 1.0, "peg"), (0.2, -1.0, "peg"), (0.27, 0.0, "slider"),
                   (0.36, 1.0, "bumper"), (0.44, 0.0, "boost"), (0.52, -1.0, "peg"), (0.58, 1.0, "peg"),
                   (0.64, 0.0, "slider"), (0.86, 0.0, "ramp"), (0.91, 1.0, "peg"), (0.91, -1.0, "peg"),
                   (0.95, 0.0, "slider"))}


MAPS = (MAPS[0], _whirl()) + MAPS[1:]
MAP_BY_ID = {m["id"]: m for m in MAPS}
# A theme's colours: sky top and bottom, ground low and high, the track and its edge, the far haze, tree kinds.
THEMES: dict[str, dict[str, Any]] = {
    "meadow": {"sky": ("#7cc4e8", "#e6f4dc"), "ground": ((96, 168, 84), (126, 190, 94)), "track": (158, 122, 84),
               "edge": (94, 70, 48), "bank": (126, 112, 96), "haze": (214, 236, 222), "far": (110, 170, 112),
               "trees": ("fir", "fir", "round", "rock", "flowers"), "leaf": (64, 146, 84)},
    "canyon": {"sky": ("#f2b56b", "#fbe6c2"), "ground": ((206, 150, 96), (226, 178, 118)), "track": (150, 96, 70),
               "edge": (104, 60, 44), "bank": (170, 104, 72), "haze": (246, 222, 190), "far": (196, 124, 84),
               "trees": ("cactus", "rock", "cactus", "mesa", "rock"), "leaf": (88, 150, 96)},
    "snow": {"sky": ("#9fc8ee", "#f2f8ff"), "ground": ((226, 236, 246), (250, 252, 255)), "track": (150, 196, 226),
             "edge": (96, 140, 180), "bank": (176, 196, 216), "haze": (236, 244, 252), "far": (206, 222, 240),
             "trees": ("fir", "fir", "rock", "fir", "snowman"), "leaf": (58, 118, 96)},
    "night": {"sky": ("#161a3a", "#3a3466"), "ground": ((40, 72, 78), (58, 98, 92)), "track": (104, 88, 140),
              "edge": (60, 48, 96), "bank": (70, 64, 100), "haze": (52, 50, 96), "far": (48, 70, 96),
              "trees": ("mushroom", "fir", "mushroom", "lantern", "rock"), "leaf": (44, 104, 96)},
    "beach": {"sky": ("#5fc2ee", "#dff4f6"), "ground": ((232, 212, 160), (244, 228, 184)), "track": (176, 136, 92),
              "edge": (120, 86, 54), "bank": (196, 170, 124), "haze": (222, 240, 240), "far": (96, 190, 206),
              "trees": ("palm", "rock", "palm", "umbrella", "palm"), "leaf": (72, 160, 96)},
}
PEG_R = {"peg": 0.7, "bumper": 1.0, "slider": 1.0, "post": 0.45}
RAMP_LONG, WALL_LONG = 5.0, 16.0  # a jump ramp, and the wall that splits the track in two for a stretch
SLIDER_S = 2.6  # a moving bumper crosses the track and comes back in this long
LIFT = 22.0  # how hard a jumping seed is pulled back down
PAD_LONG, PAD_WIDE = 5.0, 3.6  # a boost pad or a mud patch along and across the track


def _smooth(points, per: int = 36) -> np.ndarray:
    """A smooth line through the points (Catmull-Rom), `per` steps between each pair."""
    pts = np.asarray(points, dtype=np.float64)
    pts = np.vstack((2 * pts[0] - pts[1], pts, 2 * pts[-1] - pts[-2]))
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for k in range(per):
            t = k / per
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(pts[-2])
    return np.array(out)


class Track:
    """One map made ready: a smooth line with its height, slope and bends, and its pegs and pads in track terms."""

    def __init__(self, spec: dict[str, Any]):
        self.spec = spec
        self.id, self.name, self.theme = spec["id"], spec["name"], spec["theme"]
        self.wide = float(spec["wide"])
        flat = _smooth([(x, z * 0.88 + 4.0) for x, z in spec["line"]])  # room below the line for the run-off
        step = np.linalg.norm(np.diff(flat, axis=0), axis=1)
        rough = np.concatenate(((0.0,), np.cumsum(step)))
        self.long = float(rough[-1])
        self._marks = rough[::36] / self.long  # how far down (0-1) each of the map's own points is
        self.cum = np.linspace(0.0, self.long, len(flat))  # evenly spaced, so a step along is the same everywhere
        flat = np.column_stack((np.interp(self.cum, rough, flat[:, 0]), np.interp(self.cum, rough, flat[:, 1])))
        part = self.cum / self.long
        height = float(spec["drop"]) * (1.0 - part) ** 1.15  # steeper at the top, easing out at the bottom
        if spec.get("high"):  # the map's own ups and downs, rounded off so nothing is a sharp corner
            marks = np.asarray(spec["high"], dtype=np.float64)
            height = np.interp(part, marks[:, 0], marks[:, 1])
            pad = 14
            height = np.convolve(np.pad(height, pad, mode="edge"), np.hanning(2 * pad + 1) / np.hanning(2 * pad + 1).sum(),
                                 mode="valid")
        widths = np.asarray(spec.get("wides") or ((0.0, self.wide), (1.0, self.wide)), dtype=np.float64)
        self.half = np.interp(part, widths[:, 0], widths[:, 1]) / 2  # half the track's width all the way down
        self.xyz = np.column_stack((flat[:, 0], height, flat[:, 1]))
        tangent = np.gradient(flat, axis=0)
        tangent /= np.linalg.norm(tangent, axis=1)[:, None]
        self.tangent = tangent
        self.normal = np.column_stack((-tangent[:, 1], tangent[:, 0]))
        self.slope = -np.gradient(height, self.cum)
        heading = np.unwrap(np.arctan2(tangent[:, 1], tangent[:, 0]))
        self.bend = np.gradient(heading, self.cum)
        self.count = len(flat)
        self.widest = float(self.half.max())
        self._ground: np.ndarray | None = None
        self.pegs = [(d * self.long, side * (self.half_at(d) - 0.9), kind) for d, side, kind in spec["on"]
                     if kind in ("peg", "bumper")]
        for d, _side, kind in spec["on"]:  # a wall down the middle is a row of posts to the rolling
            if kind == "wall":
                self.pegs += [(d * self.long + k, 0.0, "post") for k in np.arange(0.0, WALL_LONG + 0.1, 0.8)]
        self.view = spec.get("view")
        self.burrows = []
        if spec.get("burrow"):  # how far down (0-1) the seeds go underground and come out again
            lo, hi = spec["burrow"]
            self.burrows.append((float(self._marks[lo]), float(self._marks[hi])))
        self.walls = [d * self.long for d, _side, kind in spec["on"] if kind == "wall"]
        self.pads = [(d * self.long, side * (self.half_at(d) - PAD_WIDE / 2 - 0.3), kind) for d, side, kind in spec["on"]
                     if kind in ("boost", "mud")]
        self.ramps = [d * self.long for d, _side, kind in spec["on"] if kind == "ramp"]
        self.sliders = [(d * self.long, self.half_at(d) - PEG_R["slider"] - 0.2, k * 1.7)
                        for k, (d, _side, kind) in enumerate(spec["on"]) if kind == "slider"]

    def hidden(self, d: float) -> bool:
        """Is a seed at d underground (in a burrow)?"""
        return any(lo < d < hi for lo, hi in self.burrows)

    def half_at(self, d: float) -> float:
        lo, part = self._at(d)
        return float(self.half[lo] + (self.half[lo + 1] - self.half[lo]) * part)

    @staticmethod
    def slider_side(reach: float, phase: float, t: float) -> float:
        """Where a moving bumper is across the track at race time t."""
        return reach * math.sin(2 * math.pi * t / SLIDER_S + phase)

    def _at(self, d: float) -> tuple[int, float]:
        i = min(1.0, max(0.0, d)) * (self.count - 1)
        lo = min(self.count - 2, int(i))
        return lo, min(1.0, i - lo)

    def point(self, d: float, lane: float = 0.0) -> tuple[float, float, float]:
        """The place d (0 top to 1 bottom) down the track, `lane` units to the side of its middle."""
        lo, part = self._at(d)
        x, y, z = self.xyz[lo] + (self.xyz[lo + 1] - self.xyz[lo]) * part
        nx, nz = self.normal[lo]
        if d < 0:  # the run-up behind the start line: straight back and level
            x += self.tangent[0, 0] * d * self.long
            z += self.tangent[0, 1] * d * self.long
        elif d > 1:  # the run-off past the finish line
            x += self.tangent[-1, 0] * (d - 1) * self.long
            z += self.tangent[-1, 1] * (d - 1) * self.long
        return float(x + nx * lane), float(y), float(z + nz * lane)

    def near(self, x: float, z: float) -> tuple[float, float]:
        """(the track's height at its nearest point to (x, z), how far away that point is)."""
        if self._ground is None:  # the line with its run-up and run-off, for the ground under them
            ends = [self.point(-RUN_UP * k / 4 / self.long) for k in range(4, 0, -1)]
            tail = [self.point(1 + RUN_OFF * k / 4 / self.long) for k in range(1, 5)]
            self._ground = np.vstack((np.array(ends), self.xyz, np.array(tail)))
        line = self._ground
        away = np.hypot(line[:, 0] - x, line[:, 2] - z)
        i = int(away.argmin())
        return float(line[i, 1]), float(away[i])


_TRACKS: dict[str, Track] = {}


def track(map_id: str) -> Track:
    if map_id not in _TRACKS:
        _TRACKS[map_id] = Track(MAP_BY_ID.get(map_id, MAPS[0]))
    return _TRACKS[map_id]


def next_map(setting: str, last: str | None, rng: random.Random) -> str:
    """The map to race on: the setting's own map, a random one (never the last again), or the next in turn."""
    if setting in MAP_BY_ID:
        return setting
    ids = [m["id"] for m in MAPS]
    if setting == "random":
        return rng.choice([i for i in ids if i != last] or ids)
    return ids[(ids.index(last) + 1) % len(ids)] if last in ids else ids[0]


def run(course: Track, count: int, rng: random.Random, mode: str = "race", length: float = 1.0) -> dict[str, Any]:
    """Roll `count` seeds down the track. Gives {"frames": (F, count, 2) of (how far 0-1, side) 24 times a second,
    "order": seed numbers best first, "out": {seed: the frame it was knocked out at}, "home": {seed: seconds}}."""
    n = count
    dt = 1.0 / (FPS * STEPS_PER_FRAME)
    pace = max(0.5, course.long / 150.0) / (1.5 * max(0.4, length))  # length 1 = about a minute on any map
    lanes = max(1, min(5, int((course.wide - 2 * SEED_R) // (SEED_R * 2.1)) + 1))
    spread = (course.wide - 2 * SEED_R - 0.6) / max(1, lanes - 1) if lanes > 1 else 0.0
    slots = list(range(n))
    rng.shuffle(slots)  # who starts in front is luck
    s = np.zeros(n)
    u = np.zeros(n)
    for seed, slot in enumerate(slots):
        s[seed] = -(slot // lanes) * SEED_R * 2.3
        u[seed] = ((slot % lanes) - (lanes - 1) / 2) * spread
    vs, vu = np.zeros(n), np.zeros(n)
    h, vh = np.zeros(n), np.zeros(n)  # how high a jumping seed is over the track
    drag = DRAG * np.array([1 + rng.uniform(-0.05, 0.05) for _ in range(n)])
    rolling = np.ones(n, dtype=bool)
    home: dict[int, float] = {}
    out: dict[int, int] = {}
    gates = list(KNOCKOUT_GATES) if mode == "knockout" else []
    frames = []
    last = course.count - 1
    step = 0
    after = None  # steps left once everyone is home or out
    np_rng = np.random.default_rng(rng.getrandbits(32))
    mark = s.copy()  # where each seed was two seconds ago: a wedged seed is let past the pegs for a moment
    free = np.zeros(n, dtype=np.int64)
    while step < int(MOST_S / dt):
        if step % STEPS_PER_FRAME == 0:
            frames.append(np.column_stack((s / course.long, u, h)))
            if after is not None:
                after -= 1
                if after <= 0:
                    break
        t = step * dt
        live = np.flatnonzero(rolling)
        if len(live):
            at = np.clip(s[live] / course.long * last, 0, last).astype(np.int64)
            up = h[live] > 0  # in the air: no slope, no bends, no pads, no pegs until it lands
            slope = course.slope[at]
            slope = np.where(slope < 0, slope * 0.4, slope)  # climbs bite less than drops pull
            pull = pace * (PUSH + PULL * slope) - drag[live] * vs[live]
            pull = np.where(vs[live] < 3.5, np.maximum(pull, 2.5), pull)  # a climb never stops a seed dead
            side = -BANK * u[live] - SWING * course.bend[at] * vs[live] ** 2 - 1.8 * vu[live]
            pull = np.where(up, -0.1 * vs[live], pull)
            side = np.where(up, -0.3 * vu[live], side)
            before = s[live].copy()
            for where, across, kind in course.pads:
                on = (np.abs(s[live] - where) < PAD_LONG / 2) & (np.abs(u[live] - across) < PAD_WIDE / 2) & ~up
                if kind == "boost":
                    pull = pull + on * 18.0
                else:
                    pull = pull - on * 2.2 * vs[live]
            if step % 12 == 0:  # little knocks from the ground, so no two races run the same
                vu[live] += np_rng.normal(0.0, 0.7, len(live))
                vs[live] += np_rng.normal(0.0, 0.25, len(live))
            vs[live] += pull * dt
            vu[live] += side * dt
            s[live] += vs[live] * dt
            u[live] += vu[live] * dt
            for lip in course.ramps:  # off the end of a ramp: up it goes, higher the faster it came
                lip += RAMP_LONG / 2
                off = live[(before < lip) & (s[live] >= lip) & ~up]
                vh[off] = np.clip(vs[off] * 0.6, 5.0, 11.0)
                h[off] = 0.01
            flying = live[h[live] > 0]
            h[flying] += vh[flying] * dt
            vh[flying] -= LIFT * dt
            down = flying[h[flying] <= 0]
            h[down] = 0.0
            vh[down] = 0.0
            edge = course.half[np.clip(s[live] / course.long * last, 0, last).astype(np.int64)] - SEED_R
            over = np.abs(u[live]) > edge  # the walls
            hit = live[over]
            vu[hit] *= -BOUNCE
            vs[hit] *= 0.97
            u[live] = np.clip(u[live], -edge, edge)
            up = h[live] > 0
            moving = [(where, Track.slider_side(reach, phase, t), "slider") for where, reach, phase in course.sliders]
            for where, across, kind in course.pegs + moving:
                ds, du = s[live] - where, u[live] - across
                ds = np.where(up, 99.0, ds)
                dist = np.hypot(ds, du)
                reach = PEG_R[kind] + SEED_R
                for k in np.flatnonzero(dist < reach):
                    i = live[k]
                    if free[i] > 0:
                        continue
                    d = max(1e-6, float(dist[k]))
                    nx, ny = float(ds[k]) / d, float(du[k]) / d
                    s[i] += nx * (reach - d)
                    u[i] += ny * (reach - d)
                    into = vs[i] * nx + vu[i] * ny
                    if into < 0:
                        vs[i] -= (1 + BOUNCE) * into * nx
                        vu[i] -= (1 + BOUNCE) * into * ny
                    vu[i] += 3.0 * (-math.copysign(1.0, across) if across else math.copysign(1.0, ny))  # round it
                    if kind in ("bumper", "slider"):
                        vs[i] += 4.0 * nx
                        vu[i] += 6.0 * ny
            if len(live) > 1:  # seeds bumping seeds
                ds = s[live][:, None] - s[live][None, :]
                du = u[live][:, None] - u[live][None, :]
                dh = h[live][:, None] - h[live][None, :]
                close = np.argwhere(np.triu(((ds * ds + du * du) < (2 * SEED_R) ** 2) & (np.abs(dh) < SEED_R), 1))
                for a, b in close:
                    i, j = live[a], live[b]
                    dx, dy = s[i] - s[j], u[i] - u[j]
                    d = max(1e-6, math.hypot(dx, dy))
                    nx, ny = dx / d, dy / d
                    push = (2 * SEED_R - d) / 2
                    s[i] += nx * push
                    u[i] += ny * push
                    s[j] -= nx * push
                    u[j] -= ny * push
                    into = (vs[i] - vs[j]) * nx + (vu[i] - vu[j]) * ny
                    if into < 0:
                        give = (1 + BOUNCE) * into / 2
                        vs[i] -= give * nx
                        vu[i] -= give * ny
                        vs[j] += give * nx
                        vu[j] += give * ny
            np.clip(vs, -3.0, 30.0, out=vs)
            if step % (2 * FPS * STEPS_PER_FRAME) == 0 and step:
                wedged = live[s[live] - mark[live] < 2.0]
                free[wedged] = FPS * STEPS_PER_FRAME * 3 // 2
                mark[:] = s
            free[live] = np.maximum(0, free[live] - 1)
            for i in live:
                if s[i] >= course.long:
                    rank = len(home)
                    home[int(i)] = t
                    h[i] = 0.0
                    rolling[i] = False
                    s[i] = course.long + 2.5 + (rank // lanes) * SEED_R * 2.4  # parked in the run-off, in rows
                    u[i] = ((rank % lanes) - (lanes - 1) / 2) * spread
            if gates and rolling.any() and s[rolling].max() >= gates[0] * course.long:
                gates.pop(0)
                left = np.flatnonzero(rolling)
                drop = min(len(left) + len(home) - 2, max(1, round(len(left) * KNOCKOUT_SHARE)))
                for i in sorted(left, key=lambda k: s[k])[:max(0, min(drop, len(left) - 1))]:
                    out[int(i)] = len(frames)
                    rolling[i] = False
        if after is None and not rolling.any():
            after = FPS  # a second more, so the last seed is seen home
        step += 1
    frames.append(np.column_stack((s / course.long, u, h)))
    stuck = sorted((int(i) for i in np.flatnonzero(rolling)), key=lambda i: -s[i])
    order = sorted(home, key=lambda i: home[i]) + stuck + sorted(out, key=lambda i: -out[i])
    return {"frames": np.array(frames, dtype=np.float32), "order": order, "out": out, "home": home}


GRAND_PRIX_POINTS = (12, 9, 7, 5, 4, 3, 2, 1)


def prix_points(order: list[int]) -> dict[int, int]:
    """A grand prix round's points: the first eight home score, everyone else who rolled gets nothing."""
    return {seed: GRAND_PRIX_POINTS[place] for place, seed in enumerate(order[:len(GRAND_PRIX_POINTS)])}
