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
import threading
import time
from typing import Any

import numpy as np

from sprigcast import community, seed_tracks as st, stream_games as sg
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
FPS = st.FPS
COUNT_S = 3.0  # ready, set, go
SEED_COLORS = ("#f2b84b", "#ff7a6b", "#8fd16a", "#6bc5f2", "#b18cf2", "#f5c6d6", "#f5e06b", "#c48a52",
               "#5bd69a", "#e0457b")
PLACE_LEAVES = (1.0, 0.25, 0.1)  # the Prize's share for 1st, 2nd, 3rd


SEED_R = 1.8  # how big a seed is drawn
SCENE = (28.0, 108.0, W - 56.0, H - 136.0)  # where the hill is drawn on the card
LOOK_AT, FOV = (0.0, 11.0, 4.0), 39.0
EYE = (0.0, 11.0 + 41.0 * st.GROW, 4.0 - 118.0 * st.GROW)  # far enough back to see a whole map


def hill(course: st.Track, x: float, z: float) -> float:
    """How high the ground is at (x, z) on a map: a rolling slope of its own. Where the track runs lower, the
    ground is cut down to it; where the track runs higher, the track stands over it on a bank."""
    level, away = course.near(x, z)
    part = min(1.0, max(0.0, (away - course.widest - 1.5) / 10.0))
    part = part * part * (3 - 2 * part)
    top = float(course.xyz[0, 1])
    plain = top * 0.62 * min(1.0, max(0.0, (z / st.GROW + 45.0) / 97.0)) ** 1.3
    plain += 2.2 * math.sin(x * 0.16 + 1.3) * math.cos(z * 0.13) + 1.3 * math.sin(x * 0.07 - z * 0.21)
    plain += 0.012 * max(0.0, abs(x) - 44.0 * st.GROW) ** 2
    return min(level - 0.1, plain) * (1 - part) + plain * part


class Race:
    def __init__(self, rng: random.Random | None = None, wait: bool = False):
        self.rng = rng or random.Random()
        self.wait = wait  # tests: roll the race before go() returns
        self.state = "stopped"  # "joining", "racing", "finished", "waiting", "stopped"
        self.racers: list[dict] = []  # {"key", "name", "place", "paid"}
        self.ends = 0.0
        self.started = 0.0
        self.map_id: str | None = None
        self.mode = "race"
        self.long = 1.0
        self.camera = "follow"
        self.sim: dict[str, Any] | None = None  # the race, rolled ahead (seed_tracks.run)
        self._job: threading.Thread | None = None
        self.order: list[int] = []
        self.next_at: float | None = None
        self.note = ""
        self.version = 0

    def open(self, now: float, settings: dict[str, Any]) -> None:
        self.state, self.racers, self.sim, self.order, self.note = "joining", [], None, [], ""
        self.map_id = st.next_map(str(settings.get("map") or "rotate"), self.map_id, self.rng)
        self.mode = str(settings.get("mode") or "race")
        self.long = float(settings.get("race_length", 1.0) or 1.0)
        self.camera = str(settings.get("camera") or "follow")
        _STATE["slow"] = 0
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
        course, count, mode, long = st.track(self.map_id or st.MAPS[0]["id"]), len(self.racers), self.mode, self.long
        seed = self.rng.getrandbits(32)

        def roll() -> None:  # a quarter of a second of sums: off the window's thread, during the countdown
            sim = st.run(course, count, random.Random(seed), "knockout" if mode == "knockout" else "race", long)
            self.order, self.sim = sim["order"], sim

        self.sim = None
        self._job = threading.Thread(target=roll, name="seed-race-roll", daemon=True)
        self._job.start()
        if self.wait:
            self._job.join()
        self.started, self.state = now + COUNT_S, "racing"
        self.version += 1
        return True

    def length(self) -> float:
        return len(self.sim["frames"]) / FPS if self.sim else 0.0

    def tick(self, now: float, settings: dict[str, Any]) -> str:
        """"go" (joining closed: the race starts), "home" (the race just ended), "open" (open joining now) or ""."""
        if self.state == "joining" and now >= self.ends:
            return "go"
        if self.state == "racing" and self.sim is None:
            if self._job is not None and not self._job.is_alive() and self.sim is None:  # the rolling failed
                self.note, self.state, self.next_at = "The race couldn't start", "finished", now + 8
                self.version += 1
            elif now >= self.started:
                self.started = now + 0.2  # still rolling ahead: hold the start a moment
            return ""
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
_STATE = {"held": False, "slow": 0}  # "slow": follow-camera frames in a row that took too long to draw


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
    course = st.track(RACE.map_id or st.MAPS[0]["id"])
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else RACE.state, "map": course.id,
                           "map_name": course.name, "mode": RACE.mode,
                           "names": [(r["name"], r["place"]) for r in RACE.racers], "note": RACE.note,
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    sim = RACE.sim
    if RACE.state == "joining":
        out["left"] = sg.clock(RACE.ends - now)
    elif RACE.state == "racing":
        t = now - RACE.started
        if t < 0 or sim is None:
            out["count"] = max(1, math.ceil(-t)) if sim is not None or t < 0 else 1
        if sim is not None:
            frame = min(len(sim["frames"]) - 1, max(0, int(t * FPS)))
            out["at"] = [(round(float(d), 4), round(float(u), 2), round(float(up), 2)) for d, u, up in sim["frames"][frame]]
            out["t"] = round(frame / FPS, 3)
            if t < 0:
                out["cam"], out["star"] = (0 if RACE.camera != "cuts" else 1), None
            elif RACE.camera == "whole":
                out["cam"], out["star"] = 0, direct(sim, t, course)[1]
            else:
                out["cam"], out["star"] = direct(sim, t, course, FOLLOW_S if RACE.camera == "follow" else CUT_S)
                if RACE.camera == "follow" and _STATE["slow"] < SLOW_FRAMES and frame < len(sim["frames"]) - 1:
                    d, lane, _up = sim["frames"][frame][out["star"]]
                    ride = follow(course, float(d), float(lane)) if d < 1.0 else None
                    if ride:
                        out["eye"], out["look"] = ride
                    elif out["cam"] == 0:
                        out["cam"] = camera_for(course, float(d))
            out["shut"] = sorted(k for k in range(len(course.gates)) if sim["gates"].get(k, 1e9) > t)
            out["out"] = sorted(i for i, gone in sim["out"].items() if gone <= frame)
            out["home"] = sorted((i for i, at in sim["home"].items() if at <= t), key=lambda i: sim["home"][i])
            lately = sim["frames"][max(0, frame - 9):frame + 1]
            landed = np.argwhere((lately[:-1, :, 2] > 0.05) & (lately[1:, :, 2] <= 0.0))  # (frames ago, seed)
            out["puffs"] = [(round(float(lately[k + 1, i, 0]), 4), round(float(lately[k + 1, i, 1]), 2),
                             round((len(lately) - 2 - k) / 9.0, 2)) for k, i in landed.tolist()]
    elif RACE.state in ("finished", "waiting") and RACE.order and sim is not None:
        out["at"] = [(round(float(d), 4), round(float(u), 2), 0.0) for d, u, _up in sim["frames"][-1]]
        out["cam"] = CLOSE_CAMS
        out["out"] = sorted(sim["out"])
        out["podium"] = [RACE.racers[i]["name"] for i in RACE.order[:3]]
        if RACE.next_at is not None:
            out["next"] = sg.clock(RACE.next_at - now)
    elif RACE.state == "finished" and RACE.next_at is not None:
        out["next"] = sg.clock(RACE.next_at - now)
    return out


_SCENES: dict[tuple, Any] = {}  # (map, camera, detail) -> the hill's picture from there (drawn once, a few kept)
PAD_COLORS = {"boost": ((255, 214, 92), (242, 150, 60)), "mud": ((84, 60, 44), (66, 46, 34))}


CLOSE_CAMS = 5  # close cameras along a map, besides the one that sees all of it
CUT_S = 5.0  # the view stays on one seed this long, then cuts to another
VIEW = (0.0, 0.42, -0.9)  # every camera looks the same way, so the hill reads the same from each


def cameras(course: st.Track) -> list[tuple[tuple, tuple, float]]:
    """A map's cameras as (eye, look at, angle): number 0 sees the whole map, the rest each watch a stretch of the
    track from close by, top to bottom."""
    view = course.view or VIEW
    back = np.array(view) / np.linalg.norm(view)
    whole = (course.xyz.min(axis=0) + course.xyz.max(axis=0)) / 2
    out = [(tuple(whole + back * 132.0 * st.GROW), tuple(whole + np.array((0.0, 2.0, 1.0))), FOV) if course.view
           else (EYE, LOOK_AT, FOV)]
    for k in range(CLOSE_CAMS):
        lo = int(course.count * k / CLOSE_CAMS)
        hi = max(lo + 2, int(course.count * (k + 1) / CLOSE_CAMS))
        part = course.xyz[lo:hi]
        centre = (part.min(axis=0) + part.max(axis=0)) / 2
        wide, deep = np.ptp(part[:, 0]) + 2 * course.widest, np.ptp(part[:, 2]) + 2 * course.widest
        far = max(34.0, wide * 1.05, deep * 1.9)
        out.append((tuple(centre + back * far), tuple(centre), 36.0))
    return out


def camera_for(course: st.Track, d: float) -> int:
    """The close camera watching the stretch a seed at d (0 to 1) is on."""
    return 1 + min(CLOSE_CAMS - 1, max(0, int(d * CLOSE_CAMS)))


def direct(sim: dict[str, Any], t: float, course: st.Track, hold: float = CUT_S) -> tuple[int, int]:
    """Which camera shows the race at time t and whose seed it follows: (camera, seed). The view opens on the
    whole map, then every few seconds cuts to another seed (the leader every other time), and ends on the finish."""
    frames = sim["frames"]
    frame = min(len(frames) - 1, max(0, int(t * FPS)))
    cut = int(max(0.0, t) / hold)
    at_cut = frames[min(len(frames) - 1, int(cut * hold * FPS))]
    rolling = [i for i in range(frames.shape[1]) if sim["out"].get(i, 10 ** 9) > frame and at_cut[i, 0] < 1.0]
    if not rolling:
        return CLOSE_CAMS, sim["order"][0]
    by_place = sorted(rolling, key=lambda i: -at_cut[i, 0])
    star = by_place[0] if cut % 2 == 0 else by_place[(cut // 2 * 3 + 1) % len(by_place)]
    if t < 2.0 or cut % 5 == 4:
        return 0, star  # the whole map now and then, so chat sees where everyone is
    return camera_for(course, float(frames[frame, star, 0])), star


FOLLOW_S = 8.0  # the follow camera stays behind one seed this long, then cuts to another
FOLLOW_BACK, FOLLOW_UP, FOLLOW_AHEAD, FOLLOW_FOV = 19.0, 9.0, 8.0, 50.0  # where it rides and what it looks at
FOLLOW_REACH = 150.0  # it draws the hill this far ahead; past that is haze
FOLLOW_DETAIL = 0.75  # its picture is drawn a little small and scaled up: it is moving, so nobody sees
SLOW_MS, SLOW_FRAMES = 45.0, 36  # a computer that can't keep up goes back to the fixed cameras for the race


def follow(course: st.Track, d: float, lane: float) -> tuple[tuple, tuple] | None:
    """Where the camera behind a seed at (d, lane) is and what it looks at, or None where it can't ride (the seed or
    the camera would be underground)."""
    behind = d - FOLLOW_BACK / course.long
    if course.hidden(d) or course.hidden(behind) or course.hidden(d - FOLLOW_BACK / 2 / course.long):
        return None
    ex, ey, ez = course.point(behind, lane * 0.5)
    sx, sy, sz = course.point(d, lane)
    tx, ty, tz = course.point(d + FOLLOW_AHEAD / course.long, lane * 0.5)
    ey = max(ey, sy) + FOLLOW_UP  # over a hump the camera never drops below the seed
    return (ex, ey, ez), (tx, (ty + sy) / 2 + 1.0, tz)


def _camera(map_id: str = "", cam: int = 0):
    from sprigcast.core import lowpoly

    eye, look, angle = cameras(st.track(map_id or st.MAPS[0]["id"]))[cam]
    return lowpoly.Camera(eye, look, angle, SCENE)


def _prop(scene, kind: str, x: float, y: float, z: float, rng, look: dict[str, Any], ground) -> None:
    """One thing standing on a map's ground, by its theme: a tree, a rock, a cactus, a palm, a mushroom..."""
    from PySide6.QtGui import QColor

    from sprigcast.core import lowpoly as lp

    leaf = tuple(min(255, c + rng.randint(-8, 14)) for c in look["leaf"])
    if kind == "fir":
        lp.tree(scene, x, y, z, rng.uniform(8, 13), leaf=leaf)
        if look is st.THEMES["snow"]:  # snow on the top
            scene.add(*lp.prism((x, y + 9.5, z), 1.6, 0.0, 2.6, 7), color=(248, 250, 255))
    elif kind == "round":
        lp.round_tree(scene, x, y, z, rng.uniform(7, 10), leaf=(leaf[0] + 46, leaf[1] + 30, leaf[2]))
    elif kind == "rock":
        lp.rock(scene, x, y, z, rng.uniform(1.2, 2.8), color=tuple(int(c * 0.82) for c in look["bank"]))
    elif kind == "cactus":
        tall = rng.uniform(5, 8)
        scene.add(*lp.prism((x, y, z), 0.9, 0.75, tall, 7), color=leaf, vary=0.06)
        scene.add(*lp.ball((x, y + tall, z), 0.78, 7, 3), color=leaf)
        for side in (-1, 1):
            arm = tall * rng.uniform(0.35, 0.55)
            scene.add(*lp.box((x + side * 1.3, y + arm, z), (1.6, 0.8, 0.8)), color=leaf, vary=0.05)
            scene.add(*lp.prism((x + side * 1.9, y + arm, z), 0.5, 0.42, tall * 0.3, 6), color=leaf, vary=0.05)
    elif kind == "mesa":
        wide, tall = rng.uniform(5, 9), rng.uniform(6, 12)
        scene.add(*lp.prism((x, y - 1, z), wide, wide * 0.78, tall, 7), color=look["bank"], vary=0.08)
        scene.add(*lp.prism((x, y - 1 + tall, z), wide * 0.74, wide * 0.6, tall * 0.3, 7), color=look["far"], vary=0.08)
    elif kind == "snowman":
        for k, r in enumerate((1.6, 1.15, 0.8)):
            scene.add(*lp.ball((x, y + (1.3, 3.4, 4.9)[k], z), r, 8, 5), color=(250, 252, 255), vary=0.03)
        scene.add(*lp.prism((x, y + 5.5, z), 0.6, 0.5, 1.0, 6), color=(40, 40, 46))
        scene.add(*lp.prism((x, y + 4.9, z - 0.7), 0.16, 0.0, 0.9, 4), color=(255, 140, 60))
    elif kind == "mushroom":
        tall = rng.uniform(3, 6)
        c = QColor(SEED_COLORS[rng.randrange(len(SEED_COLORS))])
        scene.add(*lp.prism((x, y, z), 0.55, 0.4, tall, 6), color=(226, 220, 236), vary=0.04)
        scene.add(*lp.ball((x, y + tall, z), (tall * 0.55, tall * 0.3, tall * 0.55), 8, 3),
                  color=(min(255, c.red() + 40), min(255, c.green() + 40), min(255, c.blue() + 40)))
    elif kind == "lantern":
        scene.add(*lp.prism((x, y, z), 0.3, 0.25, 6.5, 5), color=(60, 52, 70))
        scene.add(*lp.box((x, y + 7.1, z), (1.3, 1.5, 1.3)), color=(255, 226, 140))
        scene.add(*lp.prism((x, y + 7.85, z), 1.1, 0.0, 0.8, 4), color=(60, 52, 70))
    elif kind == "palm":
        tall = rng.uniform(8, 12)
        lean = rng.uniform(-1.6, 1.6)
        for k in range(5):
            scene.add(*lp.prism((x + lean * (k / 5) ** 2, y + tall * k / 5, z), 0.55 - k * 0.05, 0.5 - k * 0.05, tall / 5 + 0.1, 6),
                      color=(150, 112, 74), vary=0.06)
        for k in range(7):
            angle = k * 2 * math.pi / 7
            tip = (x + lean + 4.6 * math.cos(angle), y + tall - 1.4, z + 4.6 * math.sin(angle))
            mid_l = (x + lean + 2.4 * math.cos(angle - 0.3), y + tall + 0.7, z + 2.4 * math.sin(angle - 0.3))
            mid_r = (x + lean + 2.4 * math.cos(angle + 0.3), y + tall + 0.7, z + 2.4 * math.sin(angle + 0.3))
            scene.add(np.array(((x + lean, y + tall, z), mid_l, tip, mid_r)), np.array(((0, 1, 2, 3),)), color=leaf, vary=0.1)
    elif kind == "umbrella":
        c = QColor(SEED_COLORS[rng.randrange(len(SEED_COLORS))])
        scene.add(*lp.prism((x, y, z), 0.14, 0.14, 4.6, 4), color=(240, 236, 226))
        for k in range(8):
            a, b = k * math.pi / 4, (k + 1) * math.pi / 4
            scene.add(np.array(((x, y + 5.6, z), (x + 3.4 * math.cos(a), y + 4.3, z + 3.4 * math.sin(a)),
                                (x + 3.4 * math.cos(b), y + 4.3, z + 3.4 * math.sin(b)))), np.array(((0, 1, 2, 2),)),
                      color=(c.red(), c.green(), c.blue()) if k % 2 == 0 else (250, 250, 250))
    else:  # flowers
        for _ in range(5):
            fx, fz = x + rng.uniform(-3, 3), z + rng.uniform(-3, 3)
            c = QColor(SEED_COLORS[rng.randrange(len(SEED_COLORS))])
            fy = ground(fx, fz)
            scene.add(*lp.prism((fx, fy, fz), 0.08, 0.08, 1.0, 3), color=(70, 140, 70))
            scene.add(*lp.ball((fx, fy + 1.2, fz), 0.55, 6, 3), color=(c.red(), c.green(), c.blue()))


_WORLDS: dict[str, tuple] = {}  # map -> (its 3D layers, bottom first; the same made ready for a moving camera)
LEAN = (7.0, 3.0, 1.2, 0.0, -3.0, -6.0, -10.0)  # how far back each layer sorts when all are drawn together


def world(map_id: str) -> tuple[list, Any]:
    """A map built in 3D, once: its ground, banks, track, marks and everything standing on it."""
    from sprigcast.core import lowpoly as lp

    kept = _WORLDS.get(map_id)
    if kept is not None:
        return kept
    course = st.track(map_id)
    half_at = course.half_at
    look = st.THEMES.get(course.theme, st.THEMES["meadow"])
    fog = (look["haze"], 130.0 * st.GROW, 280.0 * st.GROW)
    scene = lp.Scene(sun=(-0.35, 0.86, -0.36), ambient=0.6, fog=fog, seed=11)
    rng = scene.rng
    g = st.GROW
    for x, z, r, tall in ((-90, 135, 55, 34), (-8, 155, 75, 42), (84, 138, 60, 30), (-140, 40, 48, 30),
                          (144, 28, 54, 32)):  # far hills
        scene.add(*lp.ball((x * g, -4, z * g), (r * g, tall * g * 0.7, 28 * g), 9, 4), color=look["far"], vary=0.06)
    xs = [(-76 + i * 3.6) * g for i in range(43)]
    zs = [(-78 + i * 3.6) * g for i in range(45)]
    verts, faces = lp.ground(xs, zs, lambda x, z: 0.0)
    for vert in verts:  # nudge the grid so the grass doesn't read as a checkerboard
        vert[0] += rng.uniform(-1.6, 1.6)
        vert[2] += rng.uniform(-1.6, 1.6)
        vert[1] = hill(course, vert[0], vert[2])
    greens = []
    for face in faces:  # lighter up the hill
        k = min(1.0, max(0.0, float(verts[face, 1].mean()) / 20.0))
        low_c, high_c = look["ground"]
        greens.append(tuple(low_c[c] + (high_c[c] - low_c[c]) * k for c in range(3)))
    scene.add(verts, faces, color=greens, vary=0.035)
    layers = [scene]  # the grass first, then the track laid over it, then what stands on them
    steps = max(90, int(course.long / 2.2))
    back, past = -st.RUN_UP / course.long, st.RUN_OFF / course.long  # the run-up and the run-off

    def edge(d: float, lane: float, lift: float):
        x, y, z = course.point(d, lane)
        return x, y + lift, z

    spots = [back + (1.0 + past - back) * i / steps for i in range(steps + 1)]
    runs: list[list[float]] = [[]]  # the track above ground, stretch by stretch (a burrow breaks it)
    for d in spots:
        if course.hidden(d):
            if runs[-1]:
                runs.append([])
        else:
            runs[-1].append(d)
    runs = [run for run in runs if len(run) > 1]
    banks = lp.Scene(sun=scene.sun, ambient=0.55, fog=fog, seed=3)  # where the track stands over the ground
    for side in (-1, 1):
        for run in runs:
            rim = [edge(d, side * (half_at(d) + 1.1), 0.12) for d in run[:-1:2] + [run[-1]]]
            foot = [(x + 0, min(y, hill(course, x, z) - 0.2), z) for x, y, z in rim]
            banks.add(*lp.ribbon(rim, foot), color=look["bank"], vary=0.05)
    for i in range(0, len(spots), 5):
        if course.hidden(spots[i]):
            continue
        for side in (-1, 1):
            x, y, z = edge(spots[i], side * (half_at(spots[i]) + 0.6), 0.0)
            ground = hill(course, x, z)
            if y - ground > 1.5:
                banks.add(*lp.prism((x, ground - 0.3, z), 0.7, 0.55, y - ground + 0.3, 6), color=(150, 138, 120), vary=0.05)
    layers.append(banks)
    for more, lift, color in ((1.1, 0.12, look["edge"]), (0.0, 0.22, look["track"])):
        road = lp.Scene(sun=scene.sun, ambient=0.6, fog=fog, seed=3)
        for run in runs:
            if more:  # the kerb: red and white round the bends, plain on the straights
                bends = [abs(float(course.bend[course._at(d)[0]])) > 0.022 for d in run[:-1]]
                colors = [((226, 72, 66) if k // 2 % 2 == 0 else (246, 242, 232)) if bent else color
                          for k, bent in enumerate(bends)]
            else:  # the track itself: bands a shade apart, so its speed shows as it rolls by
                colors = [tuple(min(255, c + (7 if k // 3 % 2 else 0)) for c in color) for k in range(len(run) - 1)]
            road.add(*lp.ribbon([edge(d, -half_at(d) - more, lift) for d in run],
                                [edge(d, half_at(d) + more, lift) for d in run]), color=colors, vary=0.03)
        layers.append(road)
    holes = lp.Scene(sun=scene.sun, ambient=0.9, fog=fog, seed=3)
    for lo, hi in course.burrows:  # a burrow's two mouths: dark rounds at the ends of the track
        for d in (lo, hi):
            x, y, z = course.point(d)
            holes.add(*lp.disc((x, y + 0.32, z), half_at(d) + 0.6, 14), color=(34, 26, 22))
            holes.add(*lp.disc((x, y + 0.34, z), half_at(d) - 0.8, 14), color=(14, 10, 8))
    layers.append(holes)
    marks = lp.Scene(sun=scene.sun, ambient=0.75, fog=fog, seed=3)
    for where, across, kind in course.pads:  # boost pads (arrows) and mud, painted on the track
        light, dark = PAD_COLORS[kind]
        d0, d1 = (where - st.PAD_LONG / 2) / course.long, (where + st.PAD_LONG / 2) / course.long
        cells = 5
        for c in range(cells):
            a, b = d0 + (d1 - d0) * c / cells, d0 + (d1 - d0) * (c + 1) / cells
            marks.add(*lp.ribbon([edge(a, across - st.PAD_WIDE / 2, 0.3), edge(b, across - st.PAD_WIDE / 2, 0.3)],
                                 [edge(a, across + st.PAD_WIDE / 2, 0.3), edge(b, across + st.PAD_WIDE / 2, 0.3)]),
                      color=light if c % 2 == 0 else dark)
    for d, colors in ((0.0, ((250, 250, 250), (242, 184, 75))), (1.0 - 1.2 / course.long, ((250, 250, 250), (30, 30, 26)))):
        for c in range(8):  # the start and finish lines across the track
            half = half_at(d)
            a, b = -half + 2 * half * c / 8, -half + 2 * half * (c + 1) / 8
            d2 = d + 1.2 / course.long
            marks.add(*lp.ribbon([edge(d, a, 0.3), edge(d2, a, 0.3)], [edge(d, b, 0.3), edge(d2, b, 0.3)]),
                      color=colors[c % 2])
    for where, across in course.pits:  # a pit: a dark hole with a warning ring
        x, y, z = course.point(where / course.long, across)
        marks.add(*lp.disc((x, y + 0.3, z), st.PIT_R + 0.55, 14), color=(242, 184, 75))
        marks.add(*lp.disc((x, y + 0.34, z), st.PIT_R, 14), color=(30, 22, 20))
        marks.add(*lp.disc((x, y + 0.38, z), st.PIT_R * 0.6, 12), color=(10, 8, 8))
    for k in range(int(course.long / 9.0)):  # a dashed line down the middle
        a, b = (k * 9.0 + 1.5) / course.long, (k * 9.0 + 4.5) / course.long
        if course.hidden(a) or course.hidden(b) or b >= 1.0:
            continue
        marks.add(*lp.ribbon([edge(a, -0.22, 0.27), edge(b, -0.22, 0.27)], [edge(a, 0.22, 0.27), edge(b, 0.22, 0.27)]),
                  color=tuple(min(255, c + 46) for c in look["track"]))
    for lo, hi in course.lifts:  # a lift: a dark belt with arrows up it
        cells = max(4, int((hi - lo) / 2.4))
        for c in range(cells):
            a, b = (lo + (hi - lo) * c / cells) / course.long, (lo + (hi - lo) * (c + 0.55) / cells) / course.long
            wide = half_at(a) - 0.5
            marks.add(*lp.ribbon([edge(a, -wide, 0.3), edge(b, -wide, 0.3)], [edge(a, wide, 0.3), edge(b, wide, 0.3)]),
                      color=(52, 56, 66))
            mid = (a + b) / 2
            marks.add(np.array((edge(a, -wide * 0.5, 0.34), edge(b, 0.0, 0.34), edge(a, wide * 0.5, 0.34), edge(mid, 0.0, 0.34))),
                      np.array(((0, 1, 2, 3),)), color=(143, 209, 106))
    for where, across in course.bounces:  # a trampoline: a blue round with a white ring
        x, y, z = course.point(where / course.long, across)
        marks.add(*lp.disc((x, y + 0.34, z), st.BOUNCE_R, 14), color=(250, 250, 250))
        marks.add(*lp.disc((x, y + 0.38, z), st.BOUNCE_R * 0.78, 14), color=(70, 150, 240))
        marks.add(*lp.disc((x, y + 0.42, z), st.BOUNCE_R * 0.3, 10), color=(250, 250, 250))
    for where in course.ramps:  # a jump ramp: a striped wedge that lifts off the track
        d0, d1 = (where - st.RAMP_LONG / 2) / course.long, (where + st.RAMP_LONG / 2) / course.long
        wide = half_at(where / course.long) - 0.4
        for c in range(6):
            a, b = -wide + 2 * wide * c / 6, -wide + 2 * wide * (c + 1) / 6
            marks.add(*lp.ribbon([edge(d0, a, 0.3), edge(d1, a, 1.9)], [edge(d0, b, 0.3), edge(d1, b, 1.9)]),
                      color=(255, 150, 70) if c % 2 == 0 else (250, 246, 236))
        marks.add(*lp.ribbon([edge(d1, -wide, 1.9), edge(d1, wide, 1.9)], [edge(d1, -wide, 0.3), edge(d1, wide, 0.3)]),
                  color=(150, 84, 44))
    layers.append(marks)
    scene = lp.Scene(sun=scene.sun, ambient=0.5, fog=fog, seed=11)
    rng = scene.rng
    posts = max(40, int(course.long / 4.5))
    for side in (-1, 1):  # a low rail along both edges: the walls the seeds bounce off
        for i in range(posts):
            d, d2 = i / posts * (1 + past), (i + 1) / posts * (1 + past)
            if course.hidden(d) or course.hidden(d2):
                continue
            x, y, z = course.point(d, side * (half_at(d) + 0.7))
            nx, ny, nz = course.point(d2, side * (half_at(d2) + 0.7))
            if i % 2 == 0:  # a post: two crossed boards
                for ax, az in ((0.3, 0.0), (0.0, 0.3)):
                    scene.add(*lp.ribbon([(x - ax, y + 1.6, z - az), (x + ax, y + 1.6, z + az)],
                                         [(x - ax, y, z - az), (x + ax, y, z + az)]), color=(226, 214, 190), vary=0.05)
            scene.add(*lp.ribbon([(x, y + 1.35, z), (nx, ny + 1.35, nz)], [(x, y + 0.95, z), (nx, ny + 0.95, nz)]),
                      color=(236, 226, 204))
    for bar in course.gates:  # a tipping gate's two posts (its bar is drawn while it is shut)
        d = bar / course.long
        for side in (-1, 1):
            x, y, z = course.point(d, side * (half_at(d) + 0.2))
            scene.add(*lp.prism((x, y, z), 0.6, 0.5, 3.4, 6), color=(255, 122, 107), vary=0.04)
            scene.add(*lp.ball((x, y + 3.7, z), 0.75, 6, 3), color=(250, 250, 250))
    for where, _reach, _phase in course.spinners:  # a spinner's hub (its bar is drawn as it turns)
        x, y, z = course.point(where / course.long, 0.0)
        scene.add(*lp.prism((x, y, z), 1.0, 0.8, 1.5, 8), color=(250, 250, 250), vary=0.04)
        scene.add(*lp.prism((x, y + 1.5, z), 0.6, 0.0, 0.9, 8), color=(255, 90, 90))
    for part, color in ((0.25, (107, 197, 242)), (0.5, (143, 209, 106)), (0.75, (177, 140, 242))):  # arches on the way
        if course.hidden(part):
            continue
        lx, ly, lz = course.point(part, -half_at(part) - 1.5)
        rx, ry, rz = course.point(part, half_at(part) + 1.5)
        for x, y, z in ((lx, ly, lz), (rx, ry, rz)):
            scene.add(*lp.prism((x, y, z), 0.5, 0.42, 13.0, 6), color=(236, 226, 204), vary=0.04)
            scene.add(*lp.ball((x, y + 14.6, z), (1.1, 1.4, 1.1), 7, 4), color=color, vary=0.05)  # a balloon
        for c in range(6):
            a, b = c / 6, (c + 1) / 6
            scene.add(*lp.ribbon([(lx + (rx - lx) * a, ly + (ry - ly) * a + 13.0, lz + (rz - lz) * a),
                                  (lx + (rx - lx) * b, ly + (ry - ly) * b + 13.0, lz + (rz - lz) * b)],
                                 [(lx + (rx - lx) * a, ly + (ry - ly) * a + 11.6, lz + (rz - lz) * a),
                                  (lx + (rx - lx) * b, ly + (ry - ly) * b + 11.6, lz + (rz - lz) * b)]),
                      color=color if c % 2 == 0 else (250, 250, 250))
    for where in course.walls:  # the wall that splits the track
        d0, d1 = where / course.long, (where + st.WALL_LONG) / course.long
        along = [d0 + (d1 - d0) * k / 10 for k in range(11)]
        for side in (-0.45, 0.45):
            scene.add(*lp.ribbon([edge(d, side, 1.7) for d in along], [edge(d, side, 0.2) for d in along]),
                      color=(226, 214, 190), vary=0.04)
        scene.add(*lp.ribbon([edge(d, -0.45, 1.7) for d in along], [edge(d, 0.45, 1.7) for d in along]),
                  color=(242, 184, 75))
        x, y, z = course.point(d0, 0.0)
        scene.add(*lp.prism((x, y, z), 0.8, 0.0, 2.6, 6), color=(255, 122, 107))
    for where, across, kind in course.pegs:
        if kind == "post":
            continue
        if kind == "pin":
            x, y, z = course.point(where / course.long, across)
            scene.add(*lp.prism((x, y, z), 0.45, 0.4, 2.0, 6), color=(242, 184, 75), vary=0.05)
            scene.add(*lp.ball((x, y + 2.2, z), 0.55, 6, 3), color=(250, 250, 250))
            continue
        x, y, z = course.point(where / course.long, across)
        if kind == "peg":
            scene.add(*lp.prism((x, y, z), st.PEG_R["peg"], st.PEG_R["peg"] * 0.85, 2.6, 8), color=(236, 226, 204), vary=0.04)
            scene.add(*lp.prism((x, y + 2.6, z), st.PEG_R["peg"] * 1.1, 0.0, 0.8, 8), color=(107, 197, 242))
        else:
            scene.add(*lp.prism((x, y, z), st.PEG_R["bumper"] * 1.15, st.PEG_R["bumper"] * 1.15, 0.7, 10), color=(250, 250, 250))
            scene.add(*lp.prism((x, y + 0.7, z), st.PEG_R["bumper"], st.PEG_R["bumper"] * 0.8, 1.1, 10), color=(255, 90, 90), vary=0.04)
            scene.add(*lp.ball((x, y + 2.0, z), st.PEG_R["bumper"] * 0.6, 8, 4), color=(250, 250, 250))
    for d, tall, banner in ((0.0, 7.5, ((242, 184, 75), (255, 122, 107))), (1.0, 8.5, ((250, 250, 250), (30, 30, 26)))):
        lx, ly, lz = course.point(d, -half_at(d) - 1.4)  # the start gate and the finish arch
        rx, ry, rz = course.point(d, half_at(d) + 1.4)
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
    placed = tries = 0
    while placed < 96 and tries < 5000:  # trees, rocks and flowers, kept off the track: most of them near it
        tries += 1
        x, z = rng.uniform(-74, 74) * st.GROW, rng.uniform(-64, 82) * st.GROW
        _level, away = course.near(x, z)
        if away < course.widest + 5 or (away > 45 and placed % 3) or (z < -34 * st.GROW and abs(x) < 46):
            continue
        y = hill(course, x, z)
        _prop(scene, look["trees"][placed % 5], x, y, z, rng, look, lambda fx, fz: hill(course, fx, fz))
        placed += 1
    layers.append(scene)
    while len(_WORLDS) >= 2:
        _WORLDS.pop(next(iter(_WORLDS)))
    crowd = []  # sprouts watching from beside the track: (x, y, z, colour, their own beat, how far down they stand)
    pick = random.Random(5)
    for k in range(int(course.long / 4.0)):
        d = (k + pick.random()) * 4.0 / course.long
        side = pick.choice((-1, 1))
        if pick.random() < 0.1 or course.hidden(d) or d >= 1.0:
            continue
        x, y, z = course.point(d, side * (half_at(d) + pick.uniform(3.2, 6.0)))
        ground = hill(course, x, z)
        if y - ground > 4.0:  # no standing room where the track is up on a tall bank
            continue
        crowd.append((x, ground, z, pick.choice(SEED_COLORS), pick.uniform(0.0, 6.28), d))
    _WORLDS[map_id] = (layers, lp.Baked(list(zip(layers, LEAN))), crowd)
    return _WORLDS[map_id]


def _life(p, camera, course: st.Track, t: float, star_d: float | None, too_near: float, box) -> list[tuple]:
    """The living things on a map at time t: birds drawn straight away (they are over everything), and the crowd
    given back as things to draw in with the seeds, far ones first: (-size, -3, hop, x, y, sx, sy, size, z)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen

    night = course.theme == "night"
    for k in range(6):  # birds (fireflies at night) wheeling over the hill
        turn = t * (0.22 + k * 0.03) + k * 1.9
        reach = (26.0 + k * 9.0) * st.GROW / 1.5
        x, z = reach * math.cos(turn), 10.0 + reach * 0.8 * math.sin(turn)
        sx, sy, size = camera.point(x, float(course.xyz[0, 1]) * 0.5 + 24.0 + 4.0 * math.sin(turn * 2.3 + k), z)
        if not box.contains(QPointF(sx, sy)) or size >= too_near or size < 0.6:
            continue
        if night:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 240, 150, 120 + int(100 * abs(math.sin(t * 3 + k)))))
            p.drawEllipse(QPointF(sx, sy), max(1.5, size * 0.45), max(1.5, size * 0.45))
            continue
        flap = math.sin(t * 9.0 + k * 1.3) * 0.9
        wing = max(3.0, size * 1.5)
        p.setPen(QPen(QColor(40, 44, 52, 220), max(1.2, size * 0.28), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(sx, sy), QPointF(sx - wing, sy - wing * flap * 0.6))
        p.drawLine(QPointF(sx, sy), QPointF(sx + wing, sy - wing * flap * 0.6))
    crowd = world(course.id)[2]
    if not crowd:
        return []
    xy, deep = camera.project([(x, y + 1.3, z) for x, y, z, _c, _b, _d in crowd])
    out = []
    for (x, y, z, _color, beat, d), (sx, sy), ahead in zip(crowd, xy.tolist(), deep.tolist()):
        size = 1.5 * camera.focal / max(0.05, ahead)
        if ahead < 1.0 or size > 64 or size < 4.0 or not box.adjusted(-30, -30, 30, 30).contains(QPointF(sx, sy)):
            continue
        cheer = star_d is not None and abs(d - star_d) < 45.0 / course.long  # the race is going by: they jump
        hop = abs(math.sin(t * (7.0 if cheer else 2.2) + beat)) * (1.1 if cheer else 0.25)
        out.append((-size, -3, (hop, _color, cheer), x, y, sx, sy, size, z))
    return out


def _sprout(p, sx: float, sy: float, size: float, hop: float, color, cheer: bool) -> None:
    """One of the crowd: a round little body with eyes and a leaf on top, hopping."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen

    sy -= hop * size
    body = QColor(color)
    p.setPen(QPen(QColor(20, 16, 10, 140), max(1.0, size * 0.08)))
    p.setBrush(body)
    p.drawEllipse(QPointF(sx, sy), size * 0.8, size * 0.9)
    p.setPen(QPen(QColor(74, 148, 84), max(1.2, size * 0.22), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(sx, sy - size * 0.9), QPointF(sx + size * 0.35, sy - size * 1.5))
    if cheer:  # arms up
        p.setPen(QPen(body.darker(130), max(1.2, size * 0.18), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(sx - size * 0.7, sy - size * 0.2), QPointF(sx - size * 1.1, sy - size * 1.0))
        p.drawLine(QPointF(sx + size * 0.7, sy - size * 0.2), QPointF(sx + size * 1.1, sy - size * 1.0))
    if size > 5:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 16, 10))
        p.drawEllipse(QPointF(sx - size * 0.28, sy - size * 0.15), size * 0.11, size * 0.15)
        p.drawEllipse(QPointF(sx + size * 0.28, sy - size * 0.15), size * 0.11, size * 0.15)


def _sky(p, course: st.Track, horizon: float | None = None, drift: float = 0.0) -> None:
    """A map's sky, sun and clouds over the scene's box; with `horizon` (a y), its haze fills the box below that."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QRadialGradient

    x0, y0, w, h = SCENE
    look = st.THEMES.get(course.theme, st.THEMES["meadow"])
    low = y0 + h * 0.6 if horizon is None else min(y0 + h, max(y0 + 40.0, horizon))
    sky = QLinearGradient(QPointF(0, y0), QPointF(0, low))
    sky.setColorAt(0.0, QColor(look["sky"][0]))
    sky.setColorAt(1.0, QColor(look["sky"][1]) if horizon is None else QColor(*look["haze"]))
    p.fillRect(QRectF(x0, y0, w, h), sky)
    sun = QRadialGradient(QPointF(x0 + w * 0.8, y0 + h * 0.12), 150)
    sun.setColorAt(0.0, QColor(255, 244, 200, 230))
    sun.setColorAt(0.25, QColor(255, 240, 190, 90))
    sun.setColorAt(1.0, QColor(255, 240, 190, 0))
    p.fillRect(QRectF(x0 + w * 0.8 - 150, y0, 300, h * 0.12 + 150), sun)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 40 if course.theme == "night" else 150))
    for cx, cy, r in ((0.16, 0.1, 44), (0.2, 0.12, 30), (0.52, 0.06, 36), (0.56, 0.08, 24)):
        p.drawEllipse(QPointF(x0 + w * ((cx + drift) % 1.2 - 0.1), y0 + h * cy), r * 1.8, r * 0.5)


def hill_picture(detail: float, map_id: str, cam: int = 0):
    """A map from one of its fixed cameras, as one picture (a QImage of the scene's box), drawn once and kept."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter

    kept = _SCENES.get((map_id, cam, detail))
    if kept is not None:
        return kept
    course = st.track(map_id)
    x0, y0, w, h = SCENE
    image = QImage(max(1, round(w * detail)), max(1, round(h * detail)), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(detail, detail)
    p.translate(-x0, -y0)
    _sky(p, course)
    camera = _camera(map_id, cam)
    for layer in world(map_id)[0]:
        layer.draw(p, camera)
    p.end()
    while len(_SCENES) >= 4:  # a few views kept: each is a full picture
        _SCENES.pop(next(iter(_SCENES)))
    _SCENES[(map_id, cam, detail)] = image
    return image


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

    from sprigcast.core import lowpoly as lp

    image, p = painted.canvas(W, H, detail)
    state = v.get("state")
    right = {"joining": f"{len(v.get('names') or [])} racers · {v.get('left', '')}",
             "racing": "Ready…" if v.get("count") else "And they're off!", "finished": f"Next race in {v.get('next', '')}" if v.get("next") else ""
             }.get(state, "")
    word = "!" + (str(settings.get("command") or "join").strip().lstrip("!") or "join")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Seed Race"), right)
    box = QRectF(*SCENE)
    window = QPainterPath()
    window.addRoundedRect(box, 30, 30)
    p.save()
    p.setClipPath(window)
    course = st.track(str(v.get("map") or st.MAPS[0]["id"]))
    cam = int(v.get("cam") or 0)
    star = v.get("star")
    riding = bool(v.get("eye"))
    if riding:  # the follow camera: the hill drawn afresh from behind the seed
        from PySide6.QtGui import QImage, QPainter

        began = time.perf_counter()
        camera = lp.Camera(v["eye"], v["look"], FOLLOW_FOV, SCENE)
        small = detail * FOLLOW_DETAIL
        live = QImage(max(1, round(box.width() * small)), max(1, round(box.height() * small)), QImage.Format.Format_RGB32)
        q = QPainter(live)
        q.scale(small, small)
        q.translate(-box.x(), -box.y())
        far = camera.eye + camera.forward * np.array((1.0, 0.0, 1.0)) * 1000.0
        _sky(q, course, float(camera.project((far,))[0][0, 1]), float(v.get("t") or 0.0) * 0.004)
        world(course.id)[1].draw(q, camera, FOLLOW_REACH, SCENE, seams=False)
        q.end()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(box, live)
        _STATE["slow"] = _STATE["slow"] + 1 if (time.perf_counter() - began) * 1000 > SLOW_MS else 0
    else:
        p.drawImage(box, hill_picture(detail, course.id, cam))
        camera = _camera(course.id, cam)
    close = riding or bool(cam)
    too_near = camera.focal / 8.0  # a thing this big on screen is beside or behind the camera: left out
    names = v.get("names") or []
    at = v.get("at")
    if at is None and state == "joining":  # seeds wait behind the start line as viewers join
        lanes = 3
        at = [(-(2.0 + (i // lanes) * SEED_R * 2.2) / course.long, ((i % lanes) - 1) * SEED_R * 2.2, 0.0)
              for i in range(len(names))]
    gone = set(v.get("out") or ())
    if at:
        racing = [i for i in range(len(at)) if i not in gone]
        lead = max(racing, key=lambda i: at[i][0]) if racing else -1
        home = v.get("home") or []
        if home:
            lead = home[0]
        spots = []
        for i, (d, lane, up) in enumerate(at):
            if i in gone or course.hidden(d):
                continue
            x, y, z = course.point(d, lane)
            sx, sy, k = camera.point(x, y + SEED_R * 0.85 + up * 1.6, z)
            if k < too_near:
                spots.append((-k, i, d, x, y, sx, sy, k, z))
        star_d = at[star][0] if star is not None and star < len(at) else (at[lead][0] if lead >= 0 else None)
        spots += _life(p, camera, course, float(v.get("t") or 0.0), star_d if state == "racing" else None, too_near, box)
        for puff_d, puff_lane, age in v.get("puffs") or ():  # dust where a seed has just landed
            x, y, z = course.point(puff_d, puff_lane)
            sx, sy, k = camera.point(x, y + 0.4, z)
            if k < too_near:
                p.setPen(QPen(QColor(255, 250, 235, int(170 * (1 - age))), max(1.0, 0.35 * k * (1 - age))))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(sx, sy), (1.2 + 3.2 * age) * k, (1.2 + 3.2 * age) * k * 0.4)
        for where, reach, phase in course.sliders:  # the moving bumpers
            x, y, z = course.point(where / course.long, st.Track.slider_side(reach, phase, float(v.get("t") or 0.0)))
            sx, sy, k = camera.point(x, y + 1.2, z)
            if k < too_near:
                spots.append((-k, -1, 0.0, x, y, sx, sy, k, z))
        for where, reach, phase in course.spinners:  # a spinner's bar: a row of knobs going round
            for along, across in st.Track.spinner_knobs(where, reach, phase, float(v.get("t") or 0.0))[1:]:
                x, y, z = course.point(along / course.long, across)
                sx, sy, k = camera.point(x, y + 1.3, z)
                if k < too_near:
                    spots.append((-k, -2, 0.0, x, y, sx, sy, k, z))
            ends = [camera.point(*course.point((where + side * reach * math.cos(turn)) / course.long,
                                               side * reach * math.sin(turn)))
                    for turn in (2 * math.pi * float(v.get("t") or 0.0) / st.SPIN_S + phase,) for side in (-1, 1)]
            if all(k < too_near for _x, _y, k in ends):  # the bar itself, under its knobs
                (ax, ay, ak), (bx, by, bk) = ends
                p.setPen(QPen(QColor(120, 84, 48), max(2.0, 0.5 * (ak + bk) / 2), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(ax, ay - 1.3 * ak), QPointF(bx, by - 1.3 * bk))
        for k_gate in v.get("shut") or ():  # a shut gate's bar, striped, across the track
            d = course.gates[k_gate] / course.long
            wide = course.half_at(d) + 0.2
            for c in range(8):
                a, b = -wide + 2 * wide * c / 8, -wide + 2 * wide * (c + 1) / 8
                quad, _depth = camera.project([(*course.point(d, a)[:1], course.point(d, a)[1] + hgt, course.point(d, a)[2])
                                               for a, hgt in ((a, 2.6), (b, 2.6), (b, 1.2), (a, 1.2))])
                if _depth.min() < 1.0:
                    continue
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 90, 90) if c % 2 == 0 else QColor(250, 250, 250))
                p.drawPolygon(QPolygonF([QPointF(float(qx), float(qy)) for qx, qy in quad]))
        labels = []
        for _far, i, d, x, y, sx, sy, k, z in sorted(spots, reverse=True):  # far ones first
            if i >= 0 and at[i][2] < 0 and state == "racing":  # down a pit: it shrinks away
                k *= max(0.0, 1.0 + at[i][2] / 3.5)
                if k <= 0.01:
                    continue
            if i == -3:
                _sprout(p, sx, sy, k, *d)
                continue
            lp.shadow(p, camera, x + 0.7, y + 0.25, z, SEED_R * 1.5, 100)
            if i == -2:
                lp.orb(p, sx, sy, 1.0 * k, "#f2b84b")
                continue
            if i < 0:
                lp.orb(p, sx, sy, 1.25 * k, "#ff5a5a")
                p.setPen(QPen(QColor(255, 255, 255, 230), max(1.5, 0.3 * k)))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(sx, sy), 0.75 * k, 0.75 * k)
                continue
            color = SEED_COLORS[i % len(SEED_COLORS)]
            lp.orb(p, sx, sy, SEED_R * 0.85 * k, color, roll=d * course.long * 1.35 / SEED_R + i, stripe="#fff6d8")
            if state == "racing" and (i in (lead, star) or len(spots) <= 8 or (close and box.contains(QPointF(sx, sy)))):
                labels.append((sx, sy - SEED_R * k, i))
        for sx, top, i in labels:  # names over every seed so none hides behind another seed
            words = names[i][0] if i < len(names) else ""
            size = 22 if i == star else 20 if i == lead else 17
            wide = pen.width(words, size) + 18
            tag = QRectF(sx - wide / 2, top - 32, wide, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(16, 22, 19, 200))
            p.drawRoundedRect(tag, 13, 13)
            pen.text(tag, words, size, pen.gold if i in (lead, star) else pen.text_color, Qt.AlignmentFlag.AlignCenter)
    if state == "racing" and at and not v.get("count"):  # who is where: the first five, and how many are home
        home = v.get("home") or []
        rest = sorted((i for i in range(len(at)) if i not in gone and i not in home), key=lambda i: -at[i][0])
        rows = (home + rest)[:5]
        board = QRectF(box.x() + 18, box.y() + 62, 214, 30 + 28 * len(rows))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(16, 22, 19, 190))
        p.drawRoundedRect(board, 16, 16)
        for row, i in enumerate(rows):
            y = board.y() + 10 + 28 * row
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(SEED_COLORS[i % len(SEED_COLORS)]))
            p.drawEllipse(QPointF(board.x() + 40, y + 13), 8, 8)
            pen.text(QRectF(board.x() + 8, y, 22, 26), str(row + 1), 16, pen.dim, Qt.AlignmentFlag.AlignCenter)
            name = names[i][0] if i < len(names) else ""
            while name and pen.width(name, 17) > 150:
                name = name[:-1]
            pen.text(QRectF(board.x() + 56, y, 152, 26), name, 17, pen.gold if i in home or i == star else pen.text_color,
                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        pen.text(QRectF(board.x(), board.bottom() - 24, board.width(), 20), f"{len(home)} of {len(at)} home", 13, pen.dim,
                 Qt.AlignmentFlag.AlignCenter)
    if state in ("finished", "waiting") and v.get("podium"):  # confetti for the winner
        bits = random.Random(len(v["podium"][0]) * 7 + 3)
        p.setPen(Qt.PenStyle.NoPen)
        for _ in range(90):
            p.setBrush(QColor(bits.choice(SEED_COLORS)))
            p.save()
            p.translate(box.x() + bits.random() * box.width(), box.y() + bits.random() * box.height())
            p.rotate(bits.random() * 180)
            p.drawRect(QRectF(-6, -3, 12, 6))
            p.restore()
    if v.get("count"):  # ready, set, go
        pen.text(QRectF(box.x(), box.y() + 40, box.width(), 150), str(v["count"]), 130, pen.gold,
                 Qt.AlignmentFlag.AlignCenter)
    tag = QRectF(box.x() + 18, box.y() + 16, pen.width(str(v.get("map_name") or course.name), 22) + 30, 36)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(16, 22, 19, 200))
    p.drawRoundedRect(tag, 18, 18)
    pen.text(tag, str(v.get("map_name") or course.name), 22, pen.text_color, Qt.AlignmentFlag.AlignCenter)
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
    return {"state": "racing", "names": names, "map": "clover", "map_name": "Clover Hill",
            "at": [(0.52, 1.0, 0.0), (0.47, -2.0, 0.0), (0.61, 0.5, 0.0), (0.33, 0.0, 0.0), (0.44, 2.2, 0.0)], "note": "", "top": []}


@register(KIND)
class SeedRaceSource(Source):
    label = "Seed Race"
    defaults = {"command": "join", "join_s": 30, "entry_cost": 0, "prize": 100, "auto_restart": True, "next_s": 120,
                "only_live": True, "map": "rotate", "mode": "race", "camera": "follow", "race_length": 1.0, **sg.PLACE_DEFAULTS, "give_leaves": True, "say_races": True,
                "monthly_reset": True, "say_winner": True, "title": "Seed Race", **sg.LOOK_DEFAULTS}
    choices = {"map": (("rotate", "Each Map in Turn"), ("random", "A Random Map"),
                       *((m["id"], m["name"]) for m in st.MAPS)),
               "mode": (("race", "Race: First Home Wins"), ("knockout", "Knockout: The Last Seeds Drop Out")),
               "camera": (("follow", "Follow the Seeds"), ("cuts", "Fixed Cameras (Lightest)"), ("whole", "The Whole Map"))}
    ranges = {"race_length": (0.5, 3.0, 0.25, "min"), "join_s": (10, 600, 5, "s"), "entry_cost": (0, 1_000_000, 10, ""), "prize": (0, 1_000_000, 10, ""),
              "next_s": (10, 3600, 10, "s")}
    labels = {"map": "Map", "mode": "Kind of Race", "camera": "Camera", "race_length": "Race Length (About)", "command": "Chat Command", "join_s": "Join Time", "entry_cost": "Entry Cost", "prize": "Prize",
              "auto_restart": "Restart On Its Own", "next_s": "Pause Between Races", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves (Chat Bot Points)", "say_races": "Say Each Race",
              "monthly_reset": "Reset Board Each Month", "say_winner": "Say the Month's Winner", "title": "Title"}
    shows_when = {"next_s": ("auto_restart", (True,))}
    cards = (("Race", ("map", "mode", "camera", "race_length")), ("Game", ("command", "join_s", "entry_cost", "prize", "auto_restart", "next_s", "only_live")),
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
