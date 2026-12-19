"""Seed Race: viewers join a race of rolling seeds down a garden track on your stream (Twitch, YouTube, Kick).

Add Seed Race (+ → Plugins → Seed Race): it gets a sprig of its own with the track. When joining opens, viewers type
!join (Join Time); then the seeds roll down the winding track, each with its viewer's name, bumping faster and
slower on the way. The first one home wins the Prize in Leaves (Chat Bot points), plus every Entry Cost paid (with
Chat Bot Points on; 0 = free); 2nd and 3rd get a little too. Fewer than two racers: no race, joining opens again
next time. Restart On Its Own (on): joining opens again after Pause Between Races; off, it waits for you.

Boards: this month's (Leaves won, starts again on the 1st) and each viewer's best win. Controls (right-click,
hotkeys, the Stream Deck's Run action, the phone's deck, apps): seedrace.get, seedrace.open (joining now),
seedrace.go (start the race now), seedrace.stop. Moderators: !seeds open, !seeds go, !seeds stop.

Light: the hill is a small 3D scene (core/lowpoly.py) drawn once and kept, and the seeds are drawn over it. Only
while seeds roll is it drawn often (15 times a second), otherwise only when something changes. Chat is read once a second.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import random
import time
from typing import Any

import numpy as np

from sprigcast import community, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "seed_race", "name": "Seed Race", "version": 1, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Viewers !join a race of rolling seeds down a garden track; the winner takes the Leaves.",
          "new": "New: !join, watch your seed roll down the garden track, and win the pot."}

KIND = "seed_race"
CHAT_READERS.add(KIND)
W, H = 1280, 720
MOST_RACERS = 30
STEP_S = 0.25  # the race is worked out ahead in steps this long
FPS = 15
SEED_COLORS = ("#f2b84b", "#ff7a6b", "#8fd16a", "#6bc5f2", "#b18cf2", "#f5c6d6", "#f5e06b", "#c48a52",
               "#5bd69a", "#e0457b")
PLACE_LEAVES = (1.0, 0.25, 0.1)  # the Prize's share for 1st, 2nd, 3rd


def plan_race(count: int, rng: random.Random, length_s: float = 16.0) -> list[list[float]]:
    """Each racer's distance along the track (0 to 1) at every step until all are home: steady average speeds
    with bumps, so the lead changes hands."""
    paths = []
    for _ in range(count):
        base = rng.uniform(0.9, 1.1) / length_s
        at, out = 0.0, [0.0]
        while at < 1.0:
            at = min(1.0, at + max(0.0, base * STEP_S * rng.uniform(0.3, 1.8)))
            out.append(at)
        paths.append(out)
    return paths


def at_time(path: list[float], t: float) -> float:
    i = t / STEP_S
    lo = int(i)
    if lo >= len(path) - 1:
        return path[-1]
    return path[lo] + (path[lo + 1] - path[lo]) * (i - lo)


def finish_order(paths: list[list[float]]) -> list[int]:
    """Racer indexes by who got home first (by step, then by how far past the step they'd have gone)."""
    def home(i):
        path = paths[i]
        return next((k for k, d in enumerate(path) if d >= 1.0), len(path))
    return sorted(range(len(paths)), key=lambda i: (home(i), i))


TRACK_LONG = 104.0  # the hill, top to bottom, in the scene's units
TRACK_WIDE = 10.0
SEED_R = 1.8
SCENE = (28.0, 108.0, W - 56.0, H - 136.0)  # where the hill is drawn on the card
EYE, LOOK_AT, FOV = (0.0, 54.0, -116.0), (0.0, 6.0, -4.0), 36.0


def track_point(d: float, lane: float = 0.0) -> tuple[float, float, float]:
    """The point d (0 to 1) down the winding track in the scene (x across, y up, z away): three sweeping bends
    down the hill toward the viewer. `lane` moves it sideways across the track."""
    d = min(1.0, max(0.0, d))
    swing = 25.0 * math.sin(3 * math.pi * d)
    x, z = swing, TRACK_LONG / 2 - TRACK_LONG * d
    if lane:
        slope = 25.0 * 3 * math.pi * math.cos(3 * math.pi * d) / -TRACK_LONG  # dx/dz
        side = math.hypot(1.0, slope)
        x += lane / side
        z -= lane * slope / side
    return x, 16.0 * (1.0 - d), z


def hill(x: float, z: float) -> float:
    """How high the garden hill is at (x, z): flat under the track, rolling beside it, rising at the sides."""
    d = (TRACK_LONG / 2 - z) / TRACK_LONG
    base = 16.0 * (1.0 - min(1.08, max(-0.25, d)))
    away = abs(x - 25.0 * math.sin(3 * math.pi * min(1.0, max(0.0, d))))
    part = min(1.0, max(0.0, (away - 5.0) / 12.0))
    part = part * part * (3 - 2 * part)
    bumps = 2.2 * math.sin(x * 0.16 + 1.3) * math.cos(z * 0.13) + 1.3 * math.sin(x * 0.07 - z * 0.21)
    return base + bumps * part + 0.012 * max(0.0, abs(x) - 40.0) ** 2


class Race:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.state = "stopped"  # "joining", "racing", "finished", "waiting", "stopped"
        self.racers: list[dict] = []  # {"key", "name", "place", "paid"}
        self.ends = 0.0
        self.started = 0.0
        self.paths: list[list[float]] = []
        self.order: list[int] = []
        self.next_at: float | None = None
        self.note = ""
        self.version = 0

    def open(self, now: float, settings: dict[str, Any]) -> None:
        self.state, self.racers, self.paths, self.order, self.note = "joining", [], [], [], ""
        self.ends = now + max(10, int(settings.get("join_s", 30) or 30))
        self.next_at = None
        self.version += 1

    def join(self, key: str, name: str, place: str, settings: dict[str, Any]) -> str:
        """"in", "already", "full", "closed" or "cost" (couldn't pay the entry)."""
        if self.state != "joining":
            return "closed"
        if any(r["key"] == key for r in self.racers):
            return "already"
        if len(self.racers) >= MOST_RACERS:
            return "full"
        cost = int(settings.get("entry_cost", 0) or 0)
        if not sg.spend(key, cost):
            return "cost"
        self.racers.append({"key": key, "name": name, "place": place, "paid": cost})
        self.version += 1
        return "in"

    def go(self, now: float) -> bool:
        if self.state != "joining":
            return False
        if len(self.racers) < 2:
            self.note = "Not enough racers this time"
            self.state = "finished"
            self.next_at = now + 8
            self.version += 1
            return False
        self.paths = plan_race(len(self.racers), self.rng)
        self.order = finish_order(self.paths)
        self.started, self.state = now, "racing"
        self.version += 1
        return True

    def length(self) -> float:
        return max(len(p) for p in self.paths) * STEP_S if self.paths else 0.0

    def tick(self, now: float, settings: dict[str, Any]) -> str:
        """"go" (joining closed: the race starts), "home" (the race just ended), "open" (open joining now) or ""."""
        if self.state == "joining" and now >= self.ends:
            return "go"
        if self.state == "racing" and now - self.started >= self.length() + 0.5:
            auto = settings.get("auto_restart", True)
            self.state = "finished" if auto else "waiting"
            self.next_at = now + max(10, int(settings.get("next_s", 60) or 60)) if auto else None
            self.version += 1
            return "home"
        if self.state == "finished" and self.next_at is not None and now >= self.next_at:
            return "open"
        return ""

    def prizes(self, settings: dict[str, Any]) -> list[tuple[dict, int]]:
        prize = int(settings.get("prize", 100) or 0)
        pot = sum(r["paid"] for r in self.racers)
        out = []
        for place, index in enumerate(self.order[:3]):
            amount = round(prize * PLACE_LEAVES[place]) + (pot if place == 0 else 0)
            if amount > 0:
                out.append((self.racers[index], amount))
        return out

    def stop(self) -> None:
        self.state, self.next_at = "stopped", None
        self.version += 1


RACE = Race()
BOARD = sg.account_board("seed_race.json")
READER = sg.ChatReader()
_STATE = {"held": False}


def _open(settings: dict[str, Any], now: float) -> None:
    sg.turn_month(BOARD, settings, "Seed Race", time.time())
    RACE.open(now, settings)
    if settings.get("say_races", True):
        word = "!" + (str(settings.get("command") or "join").strip().lstrip("!") or "join")
        cost = int(settings.get("entry_cost", 0) or 0)
        sg.say(f"Seed Race! Type {word} to roll a seed" + (f" ({cost} to enter)" if cost else "") +
               f". The winner gets {int(settings.get('prize', 100) or 0)}+.", settings)


def _home(settings: dict[str, Any]) -> None:
    prizes = RACE.prizes(settings)
    for racer, amount in prizes:
        sg.reward(racer["key"], racer["name"], amount, settings, "Seed Race")
        BOARD.add(racer["key"], racer["name"], amount, time.time())
    BOARD.save()
    if prizes and settings.get("say_races", True):
        winner, amount = prizes[0]
        sg.say(f"{winner['name']}'s seed wins the Seed Race! +{amount}", settings)


def tick(settings: dict[str, Any], now: float) -> None:
    allowed = not _STATE["held"] and (not settings.get("only_live", True) or sg.live_now())
    if not allowed:
        if RACE.state not in ("stopped", "racing"):
            RACE.stop()
        return
    if RACE.state == "stopped" and settings.get("auto_restart", True):
        _open(settings, now)
    word = "!" + (str(settings.get("command") or "join").strip().lstrip("!").lower() or "join")
    for message in READER.new(FEED, settings):
        low = message.text.strip().lower()
        if sg.is_mod(message) and low in ("!seeds open", "!seeds go", "!seeds stop"):
            {"!seeds open": open_now, "!seeds go": go_now, "!seeds stop": stop}[low](settings, now)
            continue
        if low == word:
            RACE.join(sg.key_of(message), message.user or "Someone", message.platform, settings)
    happened = RACE.tick(now, settings)
    if happened == "go":
        RACE.go(now)
    elif happened == "home":
        _home(settings)
    elif happened == "open":
        _open(settings, now)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, SeedRaceSource.defaults)
    if settings is None:
        if RACE.state != "stopped":
            RACE.stop()
        READER.reset()
        return
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def open_now(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = False
    if RACE.state != "racing":
        _open(settings, now)


def go_now(settings: dict[str, Any], now: float) -> None:
    RACE.go(now)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = True
    for racer in RACE.racers if RACE.state == "joining" else []:  # entries back when the race never ran
        if racer["paid"]:
            try:
                from sprigcast import chat_bot

                chat_bot.add_points(racer["key"], racer["paid"], racer["name"])
                chat_bot.save_points()
            except Exception:  # noqa: BLE001
                log.debug("seed race: entry not given back", exc_info=True)
    RACE.stop()


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else RACE.state, "racers": len(RACE.racers),
                           "month": BOARD.top()}
    if RACE.order and RACE.state in ("finished", "waiting", "racing"):
        out["winner"] = RACE.racers[RACE.order[0]]["name"] if RACE.state != "racing" else ""
    return out


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Seed Race", SeedRaceSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"seedrace.open": ("Seed Race: open joining now.", open_now, "Open joining"),
           "seedrace.go": ("Seed Race: close joining and start the race now.", go_now, "Start the race"),
           "seedrace.stop": ("Seed Race: stop (entries are given back).", stop, "Stop")}
register_action("seedrace.get", "Seed Race: joining, racing or done, the racers and this month's board.", {},
                lambda api, data: (sg.need(api, KIND, "Seed Race", SeedRaceSource.defaults), _answer())[1])
register_action("seedrace.open", ACTIONS["seedrace.open"][0], {}, _act(open_now))
register_action("seedrace.go", ACTIONS["seedrace.go"][0], {}, _act(go_now))
register_action("seedrace.stop", ACTIONS["seedrace.stop"][0], {}, _act(stop))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else RACE.state,
                           "names": [(r["name"], r["place"]) for r in RACE.racers], "note": RACE.note,
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if RACE.state == "joining":
        out["left"] = sg.clock(RACE.ends - now)
    elif RACE.state == "racing":
        t = round((now - RACE.started) * FPS) / FPS
        out["at"] = [round(at_time(path, t), 4) for path in RACE.paths]
    elif RACE.state in ("finished", "waiting") and RACE.order:
        out["at"] = [1.0] * len(RACE.paths)
        out["podium"] = [RACE.racers[i]["name"] for i in RACE.order[:3]]
        if RACE.next_at is not None:
            out["next"] = sg.clock(RACE.next_at - now)
    elif RACE.state == "finished" and RACE.next_at is not None:
        out["next"] = sg.clock(RACE.next_at - now)
    return out


_SCENES: dict[float, Any] = {}  # detail -> the hill's picture (drawn once: it never changes)


def _camera():
    from sprigcast.core import lowpoly

    return lowpoly.Camera(EYE, LOOK_AT, FOV, SCENE)


def hill_picture(detail: float):
    """The hill, its track, trees and gates as one picture (a QImage of the scene's box), drawn once a size."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient

    from sprigcast.core import lowpoly as lp

    kept = _SCENES.get(detail)
    if kept is not None:
        return kept
    x0, y0, w, h = SCENE
    image = QImage(max(1, round(w * detail)), max(1, round(h * detail)), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(detail, detail)
    p.translate(-x0, -y0)
    sky = QLinearGradient(QPointF(0, y0), QPointF(0, y0 + h * 0.6))
    sky.setColorAt(0.0, QColor("#7cc4e8"))
    sky.setColorAt(1.0, QColor("#e6f4dc"))
    p.fillRect(QRectF(x0, y0, w, h), sky)
    sun = QRadialGradient(QPointF(x0 + w * 0.8, y0 + h * 0.12), 150)
    sun.setColorAt(0.0, QColor(255, 244, 200, 230))
    sun.setColorAt(0.25, QColor(255, 240, 190, 90))
    sun.setColorAt(1.0, QColor(255, 240, 190, 0))
    p.fillRect(QRectF(x0, y0, w, h), sun)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 150))
    for cx, cy, r in ((0.16, 0.1, 44), (0.2, 0.12, 30), (0.52, 0.06, 36), (0.56, 0.08, 24)):
        p.drawEllipse(QPointF(x0 + w * cx, y0 + h * cy), r * 1.8, r * 0.5)
    scene = lp.Scene(sun=(-0.35, 0.86, -0.36), ambient=0.6, fog=((214, 236, 222), 150.0, 330.0), seed=11)
    rng = scene.rng
    for x, z, r, tall in ((-95, 150, 60, 34), (-10, 175, 80, 42), (90, 155, 66, 30)):  # far hills
        scene.add(*lp.ball((x, -4, z), (r, tall, 30), 9, 4), color=(110, 170, 112), vary=0.06)
    xs = [-90 + i * 4.5 for i in range(41)]
    zs = [-90 + i * 4.5 for i in range(40)]
    verts, faces = lp.ground(xs, zs, hill)
    for vert in verts:  # nudge the grid so the grass doesn't read as a checkerboard
        vert[0] += rng.uniform(-1.6, 1.6)
        vert[2] += rng.uniform(-1.6, 1.6)
        vert[1] = hill(vert[0], vert[2])
    greens = []
    for face in faces:  # lighter up the hill, a little yellow in the hollows
        y = float(verts[face, 1].mean())
        k = min(1.0, max(0.0, y / 20.0))
        greens.append((96 + 30 * k, 168 + 22 * k, 84 + 10 * k))
    scene.add(verts, faces, color=greens, vary=0.035)
    camera = _camera()
    scene.draw(p, camera)  # the grass first, then the track laid over it, then what stands on them
    steps = 72
    for wide, lift, color in ((TRACK_WIDE + 2.0, 0.12, (94, 70, 48)), (TRACK_WIDE, 0.22, (158, 122, 84))):
        road = lp.Scene(sun=scene.sun, ambient=0.6, fog=scene.fog, seed=3)
        left = [(lambda q: (q[0], q[1] + lift, q[2]))(track_point(i / steps, -wide / 2)) for i in range(steps + 1)]
        right = [(lambda q: (q[0], q[1] + lift, q[2]))(track_point(i / steps, wide / 2)) for i in range(steps + 1)]
        road.add(*lp.ribbon(left, right), color=color, vary=0.04)
        road.draw(p, camera)
    scene = lp.Scene(sun=scene.sun, ambient=0.5, fog=scene.fog, seed=11)
    rng = scene.rng
    for i in range(1, 36):  # a dashed lane line down the middle
        if i % 2:
            la, ra = track_point(i / 36, -0.22), track_point(i / 36, 0.22)
            lb, rb = track_point((i + 0.55) / 36, -0.22), track_point((i + 0.55) / 36, 0.22)
            scene.add(*lp.ribbon([(la[0], la[1] + 0.3, la[2]), (lb[0], lb[1] + 0.3, lb[2])],
                                 [(ra[0], ra[1] + 0.3, ra[2]), (rb[0], rb[1] + 0.3, rb[2])]), color=(196, 164, 122))
    for i in range(0, 61):  # a low fence on the outside of each bend
        d = i / 60
        bend = math.sin(3 * math.pi * d)
        if abs(bend) < 0.55:
            continue
        side = (TRACK_WIDE / 2 + 2.0) * (1 if bend > 0 else -1)
        x, y, z = track_point(d, side)
        scene.add(*lp.box((x, y + 0.9, z), (0.5, 1.8, 0.5)), color=(226, 214, 190), vary=0.05)
        if i < 60 and abs(math.sin(3 * math.pi * (i + 1) / 60)) >= 0.55:
            nx, ny, nz = track_point((i + 1) / 60, side)
            scene.add(*lp.ribbon([(x, y + 1.5, z), (nx, ny + 1.5, nz)], [(x, y + 1.1, z), (nx, ny + 1.1, nz)]),
                      color=(236, 226, 204))
    for d, tall, banner in ((0.015, 7.5, ((242, 184, 75), (255, 122, 107))), (0.975, 8.5, ((250, 250, 250), (30, 30, 26)))):
        lx, ly, lz = track_point(d, -TRACK_WIDE / 2 - 1.0)  # the start gate and the finish arch
        rx, ry, rz = track_point(d, TRACK_WIDE / 2 + 1.0)
        for x, y, z in ((lx, ly, lz), (rx, ry, rz)):
            scene.add(*lp.prism((x, y, z), 0.45, 0.4, tall, 6), color=(236, 226, 204), vary=0.04)
            scene.add(*lp.ball((x, y + tall + 0.4, z), 0.7, 6, 3), color=(242, 184, 75))
        cells = 8
        for row in range(2):
            top, low = tall - row * 1.0, tall - (row + 1) * 1.0
            for c in range(cells):
                a, b = c / cells, (c + 1) / cells
                quad_l = [(lx + (rx - lx) * a, ly + (ry - ly) * a + top, lz + (rz - lz) * a),
                          (lx + (rx - lx) * b, ly + (ry - ly) * b + top, lz + (rz - lz) * b)]
                quad_r = [(lx + (rx - lx) * a, ly + (ry - ly) * a + low, lz + (rz - lz) * a),
                          (lx + (rx - lx) * b, ly + (ry - ly) * b + low, lz + (rz - lz) * b)]
                scene.add(*lp.ribbon(quad_l, quad_r), color=banner[(c + row) % 2])
    placed = 0
    while placed < 46:  # trees, rocks and flowers, kept off the track
        x, z = rng.uniform(-84, 84), rng.uniform(-62, 80)
        d = (TRACK_LONG / 2 - z) / TRACK_LONG
        away = abs(x - 25.0 * math.sin(3 * math.pi * min(1.0, max(0.0, d))))
        if away < 12 or (z < -34 and abs(x) < 46):
            continue
        y = hill(x, z)
        kind = placed % 5
        if kind in (0, 1):
            lp.tree(scene, x, y, z, rng.uniform(8, 13), leaf=(60 + rng.randint(0, 20), 138 + rng.randint(0, 22), 84))
        elif kind == 2:
            lp.round_tree(scene, x, y, z, rng.uniform(7, 10), leaf=(110 + rng.randint(0, 30), 176, 84))
        elif kind == 3:
            lp.rock(scene, x, y, z, rng.uniform(1.2, 2.6))
        else:
            for _ in range(5):
                fx, fz = x + rng.uniform(-3, 3), z + rng.uniform(-3, 3)
                tint = SEED_COLORS[rng.randrange(len(SEED_COLORS))]
                c = QColor(tint)
                scene.add(*lp.prism((fx, hill(fx, fz), fz), 0.08, 0.08, 1.0, 3), color=(70, 140, 70))
                scene.add(*lp.ball((fx, hill(fx, fz) + 1.2, fz), 0.55, 6, 3), color=(c.red(), c.green(), c.blue()))
        placed += 1
    scene.draw(p, camera)
    p.end()
    _SCENES.clear()
    _SCENES[detail] = image
    return image


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    from sprigcast.core import lowpoly as lp

    image, p = painted.canvas(W, H, detail)
    state = v.get("state")
    right = {"joining": f"{len(v.get('names') or [])} racers · {v.get('left', '')}",
             "racing": "And they're off!", "finished": f"Next race in {v.get('next', '')}" if v.get("next") else ""
             }.get(state, "")
    word = "!" + (str(settings.get("command") or "join").strip().lstrip("!") or "join")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Seed Race"), right)
    box = QRectF(*SCENE)
    window = QPainterPath()
    window.addRoundedRect(box, 30, 30)
    p.save()
    p.setClipPath(window)
    p.drawImage(box, hill_picture(detail))
    camera = _camera()
    names = v.get("names") or []
    at = v.get("at")
    if at is None and state == "joining":  # seeds wait behind the start gate as viewers join
        at = [0.0] * len(names)
    if at:
        lead = max(range(len(at)), key=lambda i: at[i])
        spots = []
        for i, d in enumerate(at):
            lane = ((i % 5) - 2) * 1.9
            back = (i // 5) * 0.04 if state == "joining" else 0.0  # rows behind the gate
            x, y, z = track_point(max(0.0, d - back), lane)
            sx, sy, k = camera.point(x, y + SEED_R, z)
            spots.append((z, i, d, x, y, sx, sy, k))
        labels = []
        for z, i, d, x, y, sx, sy, k in sorted(spots, reverse=True):  # far ones first
            lp.shadow(p, camera, x + 0.7, y + 0.25, z, SEED_R * 1.5, 100)
            color = SEED_COLORS[i % len(SEED_COLORS)]
            lp.orb(p, sx, sy, SEED_R * k, color, roll=d * TRACK_LONG * 1.35 / SEED_R + i, stripe="#fff6d8")
            if state == "racing" and (i == lead or len(at) <= 8):
                labels.append((sx, sy - SEED_R * k, i))
        for sx, top, i in labels:  # names over every seed so none hides behind another seed
            words = names[i][0] if i < len(names) else ""
            size = 20 if i == lead else 17
            wide = pen.width(words, size) + 18
            tag = QRectF(sx - wide / 2, top - 32, wide, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(16, 22, 19, 200))
            p.drawRoundedRect(tag, 13, 13)
            pen.text(tag, words, size, pen.gold if i == lead else pen.text_color, Qt.AlignmentFlag.AlignCenter)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 40), 2))
    p.drawPath(window)
    low = box.bottom() - 16
    if state == "joining":
        shown = ", ".join(n for n, _ in names[-12:]) or "Nobody yet"
        sg.panel(p, pen, QRectF(240, low - 130, 800, 130),
                 [(f"Type {word} to roll a seed!", 36, pen.gold), (shown, 22, pen.text_color)])
    elif state in ("finished", "waiting"):
        lines = [(f"{v['podium'][0]} wins!", 44, pen.gold)] if v.get("podium") else [(v.get("note") or "", 32, pen.gold)]
        if v.get("podium"):
            lines += [(f"2nd {v['podium'][1]}" + (f" · 3rd {v['podium'][2]}" if len(v["podium"]) > 2 else ""), 26,
                       pen.text_color)]
        lines.append((f"Next race in {v['next']}" if v.get("next") else "Next race when you open it", 22, pen.dim))
        sg.panel(p, pen, QRectF(290, box.y() + 24, 700, 200), lines)
    elif state in ("stopped", "paused"):
        sg.panel(p, pen, QRectF(340, low - 170, 600, 170),
                 [("Paused" if state == "paused" else "Seed Race", 42, pen.gold),
                  ("Open joining to carry on" if state == "paused" else "Joining opens when you go live", 24,
                   pen.text_color)])
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    names = [("Moplet", "twitch"), ("Budling", "kick"), ("Hootlet", "youtube"), ("Kettlekit", "twitch"),
             ("Fernbeetle", "twitch")]
    return {"state": "racing", "names": names, "at": [0.52, 0.47, 0.61, 0.33, 0.44], "note": "", "top": []}


@register(KIND)
class SeedRaceSource(Source):
    label = "Seed Race"
    defaults = {"command": "join", "join_s": 30, "entry_cost": 0, "prize": 100, "auto_restart": True, "next_s": 120,
                "only_live": True, **sg.PLACE_DEFAULTS, "give_leaves": True, "say_races": True,
                "monthly_reset": True, "say_winner": True, "title": "Seed Race", **sg.LOOK_DEFAULTS}
    ranges = {"join_s": (10, 600, 5, "s"), "entry_cost": (0, 1_000_000, 10, ""), "prize": (0, 1_000_000, 10, ""),
              "next_s": (10, 3600, 10, "s")}
    labels = {"command": "Chat Command", "join_s": "Join Time", "entry_cost": "Entry Cost", "prize": "Prize",
              "auto_restart": "Restart On Its Own", "next_s": "Pause Between Races", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves (Chat Bot Points)", "say_races": "Say Each Race",
              "monthly_reset": "Reset Board Each Month", "say_winner": "Say the Month's Winner", "title": "Title"}
    shows_when = {"next_s": ("auto_restart", (True,))}
    cards = (("Game", ("command", "join_s", "entry_cost", "prize", "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "say_races")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("title", "accent_color", "text_color", "card_color", "font")))
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.5
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        return paint(sample_view(), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = {**self.defaults, **self.settings}
        shown = view(time.monotonic())
        key = (repr(sorted(shown.items())), repr(sorted(settings.items())), self.detail)
        return self._card.picture(key, paint, shown, settings, self.detail)


sg.controls(KIND, "Seed Race", ACTIONS, SeedRaceSource.defaults)
