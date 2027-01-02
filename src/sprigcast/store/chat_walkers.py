"""Chat Walkers: everyone who chats walks along the bottom of your stream as a Village Critter.

Add Chat Walkers (+ → Plugins → Chat Walkers): it gets a sprig of its own filling the canvas, on top, see-through.
While you're live, each viewer who chats (Twitch, YouTube and Kick: any chat the Chat panel reads) walks in as a
Village Critter with their name over it, wanders left and right, stops now and then, and walks off after Idle
minutes (10) without chatting. At most Most walkers (25) at once: past that, the quietest one makes room.

Starter Critters (on; user 2026-12-24): a viewer walks once they pick one of three starters (Moplet, Cinderpup,
Puddlepip) with !starter <name> or in the Twitch extension; until then they're told once a stream how to pick. Their
critter is their partner (sprigcast/partners.py): it levels with the chat XP they earn, shows "Lv 18" by their name
(Show Levels), grows into its next form at set levels with its evolution playing, and follows them into other games.
With Starter Critters off, a new chatter gets a Common critter of their own (the same one every stream). Chat:
    !starter Moplet       pick your starter (once); !starter alone lists the three
    !critter              your partner, its level and how far it is from growing
    !swap                 the moves it has learned; !swap 1 Vine Whip puts one in place of move 1
    !team                 your team of up to three for team battles; !team Moplet, Cinderpup, Foghare chooses it (the first
                          one leads, and walks with you)
    !critters [name]      the critter guide on the website, or that critter's page in it
    !jump                 a hop
    !wave, !dance, !sleep a wave, a dance with a spin, a nap
    !cheer, !run          a cheer, a dash along the hill
    !guard, !dodge, !punch  boxing moves: put the gloves up, duck aside, throw a few jabs
    !walker               which critter you are, and how many you can pick from
    !walker Moplet        walk as another critter: with Only caught critters on (the default), one in your Critter
                          Catch Field Journal or one your partner grew into (a Glimmer only once you have that Glimmer)
    !duel @name [stake]   a duel: they type !accept, the two box, one wins. With the chat bot's Points on, the winner
                          takes the stake from the loser (Duels, off; Most Stake 100; a minute per viewer)
    !royale [entry]       (you or a mod; Battle Royale, off) viewers type !join, pairs box round by round, the last
                          walker standing wins every entry (sprigcast/walker_arena.py). With Viewers Start One
                          on, a viewer's !royale costs Cost to Start, one every Wait Between minutes
    !teams [entry]        (you or a mod; Team Battles, off) !join (or !join acorn / !join dew): Acorn vs Dew
    !tourney [entry]      (you or a mod; Tournaments, off) up to 16 join a bracket, one match at a time
    !wins, !champions     your wins (this month and ever), this month's top three
Chat bubbles: what a walker says shows over them for a few seconds (Show chat bubbles, on), only for lines up to
Bubble Limit letters (40): longer ones walk quietly, so the bottom never fills with text.
Hide These Accounts: bots never walk (Nightbot, StreamElements, Streamlabs, Moobot, Fossabot, Sery_Bot, your own
SprigCast chat bot), plus any names you add.

The critters are the 151 Village Critters of Critter Catch, in pieces that move (sprigcast/critter_rig.py). Picks
are kept in a small file beside your settings (platform ids, names and critter numbers only).

Light: a critter's moves (walk, jump, ...) are painted once each, side by side, and kept; names and bubbles are drawn once; walkers move 15 times a second as
a list the engine draws (no picture painted in Python); nothing at all is drawn without walkers, and off air no
walker comes.

Apps: {"do": "walkers.house", "count": 8} (house walkers), {"do": "walkers.royale"} (a Battle Royale now),
{"do": "walkers.teams"} (a Team Battle now), {"do": "walkers.tourney"} (a Tournament now),
{"do": "walkers.get"} (who's walking), {"do": "walkers.test", "count": 10} (made-up walkers, even off air),
{"do": "walkers.clear"}.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import json
import logging
import math
import random
import sys
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import (
    community,
    critter_battle,
    critter_models,
    critter_move_fx,
    critter_rig,
    critter_types,
    extension_link,
    partners,
    phone_viewers,
    walker_arena,
    walker_battle,
    walker_fight,
    walker_chat,
    walker_lurkers,
)
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.community import number
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, motion, painted, style
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import live_for_viewers

log = logging.getLogger(__name__)

PLUGIN = {"id": "chat_walkers", "name": "Chat Walkers", "version": 100, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick", "tiktok"),
          "works_with": "Twitch, YouTube and Kick chat, TikTok chat through TikFinity; Critter Catch for picking critters",
          "needs": ("Chat Bot Points, for duel stakes, royale pots, the Win Bonus and paid viewer royales (optional)",
                    "Critter Catch, for picking critters from your Field Journal (optional)",
                    "The SprigCast Twitch extension, for viewers to pick a critter or starter (optional)",),
          "about": "Everyone who chats walks along the bottom of your stream as a Village Critter.",
          "new": "Walkers move in even steps, also during and after a fight. "
                 "Before: a walk or run could stutter on the 24/7 stream."}

KIND = "chat_walkers"
CHAT_READERS.add(KIND)  # a bloom with walkers keeps your chats read, as a Chat leaf does
W, H = 1920, 1080
TALL_W, TALL_H = 1080, 1920  # a vertical canvas's own twin (tall_twin), so walkers walk its whole bottom
_LEADERS: weakref.WeakValueDictionary = weakref.WeakValueDictionary()  # source id -> its leaf (twins follow it)
FPS = 30  # while somebody jumps, dances, runs or fights (a hill at rest draws only its breaths: REST_HZ)
WALK_FPS = 20  # while they only walk (Maple, Intel Mac 0.7-3: 10 walkers cost 8-10 points of graphics at 30)
# A weak PC (app/lowend.py: 4 threads or fewer, or under 9 GB): every move at WEAK_FPS, and a new leaf starts with
# WEAK_MOST walkers (the streamer can raise it). Hemlock 12-25, 720p30 on a cloud core: 25 walkers with royales
# cost about 16 to 19% of Mike's AMD E2-7110, and with Critter Catch on too their moves no longer fit what's kept
# (critter_rig.LEAST_BYTES): 25 in a royale need about 140 MB of moves, 10 about 50 MB.
WEAK_FPS = 15
LEADER_QUIET_S = 0.5  # a twin whose leader stopped drawing (its canvas not shown) draws on its own after this
WEAK_MOST = 10


def weak_pc() -> bool:
    """This PC is a weak one (looked up once a run, quick). False if it can't be told."""
    try:
        from sprigcast.app import lowend

        return bool(lowend.weak_now())
    except Exception:  # noqa: BLE001
        return False


WEAK = [weak_pc()]


def frame_rate(moving: bool) -> int:
    """Pictures a second: FPS while somebody jumps, dances, runs or fights, WALK_FPS while they only walk (WEAK_FPS
    for both on a weak PC)."""
    if WEAK[0]:
        return WEAK_FPS
    return FPS if moving else WALK_FPS


def frames_apart(moving: bool, canvas_fps: float) -> int:
    """Draw every this many of the canvas's frames: the nearest even share of the canvas's pace at or under
    frame_rate (Maple, 24/7 Mac build 16: at 20 a second on a 30 fps canvas the walkers drew every 2nd frame, 15 a
    second, and a frame asked a little early was skipped for one more, so steps came uneven)."""
    fps = max(1.0, float(canvas_fps or FPS))
    return max(1, math.ceil(fps / frame_rate(moving) - 0.01))


class FrameClock:
    """The canvas's frame times, as the stream shows them: evenly apart (Maple, 24/7 Mac build 16: walkers were
    placed by the moment the plugin was asked, so a frame asked a few ms early or late moved them too little or too
    far, as the News ticker did before PR 3125). Each asked moment goes to the nearest frame of an even row at the
    canvas's pace. An ask a third of a frame or more off the row starts the row again from it, so a canvas whose
    frames all come a little late (or whose clock drifts) still lines up, with one uneven step."""

    def __init__(self) -> None:
        self.origin: float | None = None
        self.fps = float(FPS)

    def at(self, now: float, fps: float) -> float:
        fps = float(fps or FPS)
        if self.origin is None or fps != self.fps or abs(now - self.origin) > 3600.0:
            self.origin, self.fps = now, fps  # (a new pace, or an hour on: a fresh row, so sums stay exact)
            return now
        on = self.origin + round((now - self.origin) * fps) / fps
        if abs(now - on) * fps >= 1 / 3:
            self.origin = on = now
        return on
SPRITE = 72  # walker picture height, canvas pixels (at Size 100%), its see-through border cut off
FLOOR = 18  # gap under the walkers' feet
GREETINGS = ("hi chat!", "hello!", "hey hey", "o/", "just got here")  # Simulate: what each one says walking in
SPEED = 40.0  # canvas pixels a second at a walk
BUBBLE_S = 5.0
# (user 2026-12-08, walkers mockup) accounts that never walk: the usual chat bots (your own bot is added by name)
BOTS = ("nightbot", "streamelements", "streamlabs", "moobot", "fossabot", "sery_bot", "wizebot", "botrix",
        "soundalerts", "kofistreambot", "pokemoncommunitygame", "commanderroot")
_OWN_BOT = {"names": frozenset(), "at": -1e9}
DUEL_COOLDOWN_S = 60.0
MOST_PICKS = 5000
ASSETS = Path(__file__).resolve().parent / "assets" / "critters"
EMOTES = ("jump", "wave", "dance", "sleep", "cheer", "run", "guard", "dodge", "punch")
# (user 2026-12-23: more chat moves) cheer, run, guard, dodge and punch play the films the fights already use, so
# they add no art and no memory: a move the hill already keeps
EMOTE_S = {"jump": 1.0, "wave": 2.4, "dance": 3.2, "sleep": 8.0, "cheer": 2.0, "run": 2.2, "guard": 1.6,
           "dodge": 0.9, "punch": 1.5}
RUN_EMOTE_SPEED = 170.0  # canvas pixels a second, a walker's !run dash
PICKED = "{name}, you're walking as {critter} now!"
NOT_YOURS = "{name}, catch {critter} in Critter Catch first, then it can walk for you."
WHO = "{name}, you're walking as {critter}. You can pick from {count} critter{s} with !walker <name>."
NO_SUCH = "{name}, there's no Village Critter called {wanted}."


@dataclass(frozen=True)
class Kind:
    num: int
    name: str
    rarity: str


_VILLAGE: list[Kind] = []


def _assets() -> Path:
    if (ASSETS / "village.json").exists():
        return ASSETS
    from sprigcast import (
        plugin_store,  # installed in the plugins folder: the art stays with SprigCast
    )

    return plugin_store.STORE_DIR / "assets" / "critters"


def village() -> list[Kind]:
    if not _VILLAGE:
        rows = json.loads((_assets() / "village.json").read_text("utf-8"))
        _VILLAGE.extend(Kind(int(r[0]), str(r[1]), str(r[2])) for r in rows)
    return _VILLAGE


_FOUND: dict[str, Kind] = {}  # every critter by its name (lower case) and its number


def find(text: str) -> Kind | None:
    """A critter by name or number. Looked up, not searched: each frame asks for every walker's (151 names
    lowered and compared each time was most of Chat Walkers' frame)."""
    kinds = village()
    if len(_FOUND) < len(kinds):
        for kind in reversed(kinds):  # (the first one wins a name two share, as the search did)
            _FOUND[kind.name.lower()] = kind
        for kind in reversed(kinds):
            _FOUND[str(kind.num)] = kind
    hit = _FOUND.get(text) if isinstance(text, str) else None  # a plain number or lower-case name: as it is
    if hit is not None:
        return hit
    wanted = str(text or "").strip().lower().lstrip("#")
    if wanted.isdigit():
        return _FOUND.get(str(int(wanted))) or _FOUND.get(wanted)
    return _FOUND.get(wanted)


def _has(mask: str, num: int) -> bool:
    try:
        return bool((int(mask or "0", 16) >> num) & 1)
    except ValueError:
        return False


class Journals:
    """Critter Catch's Field Journals, read from its file (only when that file changed)."""

    def __init__(self, path=None):
        self.path = path
        self._stamp: float | None = None
        self.keepers: dict[str, dict] = {}

    def keeper(self, key: str) -> dict:
        path = self.path
        if path is not None:
            try:
                stamp = path.stat().st_mtime if path.exists() else 0.0
            except OSError:
                stamp = 0.0
            if stamp != self._stamp:
                self._stamp = stamp
                data = community.load_json(path)  # (a file from before this season counts as empty)
                self.keepers = dict(data.get("keepers") or {}) if community.in_season(data) else {}
        return self.keepers.get(key) or {}

    def caught(self, key: str, kind: Kind, glimmer: bool = False) -> bool:
        keeper = self.keeper(key)
        return _has(keeper.get("g" if glimmer else "v", ""), kind.num)

    def count(self, key: str) -> int:
        try:
            return int(self.keeper(key).get("v") or "0", 16).bit_count()
        except ValueError:
            return 0


class Picks:
    """Who walks as which critter: key -> {"name", "num", "g"}. Kept between streams."""

    def __init__(self, path=None):
        self.path = path
        data = community.load_json(path)
        if not community.in_season(data) and data.get("picks"):  # everyone starts as new, once (a copy is kept)
            if not community.keep_copy(path):  # no copy, no wipe: left alone and tried again next start
                self.path = None
            data = {}
        self.rows: dict[str, dict] = dict(data.get("picks") or {})

    def save(self) -> None:
        community.save_json(self.path, {"picks": self.rows, "season": community.SEASON})

    def of(self, key: str, name: str, rnd=random) -> tuple[int, bool]:
        row = self.rows.get(key)
        if row is None:
            commons = [k for k in village() if k.rarity == "common"] or village()
            row = self.set(key, name, rnd.choice(commons).num, False)
        return int(row.get("num", 1)), bool(row.get("g", False))

    def set(self, key: str, name: str, num: int, glimmer: bool) -> dict:
        if key not in self.rows and len(self.rows) >= MOST_PICKS:
            self.rows.pop(next(iter(self.rows)))
        row = self.rows[key] = {"name": name, "num": num, "g": glimmer}
        self.save()
        return row


JOURNALS = community.board("critter-catch.json", Journals(community.account_file("critter-catch.json")),
                           Journals.__init__)  # (Critter Catch's, per Twitch account)
PICKS = Picks(community.data_file("chat-walkers.json"))


@dataclass
class Walker:
    key: str
    name: str
    num: int
    glimmer: bool
    x: float
    heading: float  # -1 left, 1 right
    seen: float  # time.monotonic() of their last chat line
    state: str = "walk"  # walk, idle, or an emote (EMOTES): jump, wave, dance, sleep, cheer, run, ...
    until: float = 0.0  # when the state ends
    started: float = 0.0
    bubble: str = ""
    bubble_until: float = 0.0
    duel_at: float = field(default=-DUEL_COOLDOWN_S)
    level: int = 0  # their partner critter's level (0: not shown, as for house and Simulate walkers)
    grew_at: float = -1e9  # when their partner last grew (the evolution plays from here)
    grew_from: int = 0  # the form it grew out of
    half: float = 0.0  # half its width as last drawn, laid out 1920 wide (0: not drawn yet); the edges turn it there
    drawn_half: float = 0.0  # the same on the picture it was drawn on

    def tag(self, settings: dict[str, Any]) -> str:
        """The name tag's words: the name, and "Lv 18" when Show Levels is on."""
        if self.level and settings.get("show_levels", True):
            return f"{self.name[:25]} Lv {self.level}"
        return self.name[:25]


def _width(w: Walker) -> float:
    return w.half if w.half > 0 else SPRITE * 0.45


def crowded(w: Walker, others) -> bool:
    """(Alder, 24/7 stream build 13: house walkers rested inside each other for up to a minute) another walker is
    where this one would rest: it walks on a little first. A hill too full to find a gap rests where it is."""
    others = [o for o in others if o is not w]
    if sum(_width(o) * 2 for o in others) + _width(w) * 2 > W * 0.7:
        return False
    return any(abs(o.x - w.x) < (_width(o) + _width(w)) * 0.85 for o in others)


def _settled(w: Walker, now: float, rnd=random, others=()) -> None:
    """The walker's next plain state once an emote, a walk or a rest is over. A house walker mostly rests (sits,
    naps, now and then a short stroll), so a hill of them costs little to draw (Maple, Intel Mac 2026-12-21).
    others: the hill's other walkers, so a house walker never rests on top of one."""
    if w.state in ("walk", "idle", "sleep") and now < w.until:
        return
    if w.key.startswith(HOUSE):
        if w.state == "walk" and others and crowded(w, others):
            w.until = now + rnd.uniform(1.0, 2.5)  # a few more steps, the same way, then look again
            return
        if w.state == "walk":
            nap = rnd.random() < 0.3
            w.state, w.until = ("sleep", now + rnd.uniform(25.0, 60.0)) if nap else ("idle", now + rnd.uniform(12.0, 35.0))
        else:
            w.state, w.until = "walk", now + rnd.uniform(1.5, 4.0)
            if rnd.random() < 0.5:
                w.heading = -w.heading
        w.started = now
        return
    if w.state == "walk" and rnd.random() < 0.4:
        w.state, w.until = "idle", now + rnd.uniform(1.5, 5.0)
    else:
        w.state, w.until = "walk", now + rnd.uniform(3.0, 9.0)
        if rnd.random() < 0.35:
            w.heading = -w.heading
    w.started = now


def step(w: Walker, now: float, dt: float, width: float, rnd=random, others=()) -> None:
    """Moves one walker on by dt seconds: walking turns at the edges, where its own width fits (Alder: a lying seal's
    face went off the canvas; SPRITE / 2 before it was drawn)."""
    if growing(w, now):  # it stands where it is while it evolves
        return
    if w.state in EMOTES and not (w.state == "sleep" and w.key.startswith(HOUSE)):
        if now < w.until:
            if w.state == "run":  # the one move that goes somewhere: a dash, turning at the edges
                w.x += w.heading * RUN_EMOTE_SPEED * dt
                half = max(SPRITE / 2, w.half)
                if (w.x < half and w.heading < 0) or (w.x > width - half and w.heading > 0):
                    w.x, w.heading = max(half, min(width - half, w.x)), -w.heading
            return  # an emote stays put
        w.state, w.until = "walk", 0.0
    _settled(w, now, rnd, others)
    if w.state == "walk":
        w.x += w.heading * SPEED * dt
        half = max(SPRITE / 2, w.half)
        if w.x < half and w.heading < 0:  # (one coming in from outside just keeps walking)
            w.x, w.heading = half, 1.0
        elif w.x > width - half and w.heading > 0:
            w.x, w.heading = width - half, -1.0


TURN_S = 0.24  # turning round takes this long
LOOK_S = 6.0  # a walker standing about looks round this often, one in three each time
JUMP_AT = (0.08, 0.16, 0.28, 0.42, 0.58, 0.72, 0.86, 1.0)  # when each frame of a jump ends
REST_HZ = 2  # resting walkers breathe in step, this many pictures a second: a resting hill stays cheap to draw


def pose(w: Walker, now: float) -> tuple[str, float, float]:
    """(what it's doing: a critter_rig action, how far through its poses (2.5: between the third and the fourth), lift
    in pixels at Size 100%) at this moment."""
    t = max(0.0, now - w.started)
    if w.state == "walk":
        return "walk", now * 12 % 8, 0.0
    if w.state == "jump":
        t %= EMOTE_S["jump"]
        air = (t - JUMP_AT[1]) / (JUMP_AT[5] - JUMP_AT[1])
        lift = 4 * air * (1 - air) * SPRITE * 0.85 if 0 < air < 1 else 0.0
        i = next((i for i, end in enumerate(JUMP_AT) if t < end), 7)
        begun = JUMP_AT[i - 1] if i else 0.0
        return "jump", i + min(0.99, (t - begun) / (JUMP_AT[i] - begun)), lift
    if w.state == "wave":
        left = w.until - now
        at = t / 0.1 if t < 0.2 else 1.0 if left < 0.2 else 2 + (t - 0.2) * 10 % 6
        return "wave", 0.0 if left < 0.1 else at, 0.0
    if w.state == "dance":
        return "dance", t * 10 % 16, 0.0
    if w.state == "sleep":
        return "sleep", t / 0.3 if t < 0.6 else 2 + _step(now * REST_HZ) % 4, 0.0
    if w.state == "cheer":
        return "cheer", t * 12 % 8, 0.0
    if w.state == "run":
        return "run", now * 15 % 8, 0.0
    if w.state == "guard":
        return "guard", t * 8 % 4, 0.0
    if w.state == "dodge":  # duck aside once, and back
        return "dodge", min(2.9, t / EMOTE_S["dodge"] * 6) if t < EMOTE_S["dodge"] / 2 else max(0.0, 5.9 - t / EMOTE_S["dodge"] * 6), 0.0
    if w.state == "punch":  # three jabs: wind up, out, back
        return "punch", (0, 1, 2, 3, 4, 3, 2)[int(t * 14) % 7], 0.0
    mine = (w.num + len(w.key) + int(now / LOOK_S)) % 3 == 0
    look = now % LOOK_S
    if mine and look < 1.6:
        return "idle", 4 + look / 0.2, 0.0
    if not mine and look % 3.0 < 0.14:
        return "idle", 12.0, 0.0
    return "idle", _step(now * REST_HZ) % 4, 0.0


def _step(at: float) -> float:
    """Resting is drawn a picture at a time: to the last whole or half pose."""
    return int(at * critter_rig.BETWEEN) / critter_rig.BETWEEN


HOUSE = walker_arena.HOUSE
HOUSE_MOST = 30
# the garden's own walkers (user 2026-12-20, for the 24/7 stream: "test walkers so the screen looks busy"). Each is
# marked "(house)" so nobody takes one for a viewer.
HOUSE_NAMES = ("Moss", "Pebble", "Clover", "Acorn", "Thistle", "Puddle", "Bracken", "Nettle", "Sorrel", "Tansy",
               "Burdock", "Yarrow", "Sedge", "Lichen", "Hazel", "Rowan", "Bramble", "Conker", "Mallow", "Teasel",
               "Dock", "Vetch", "Campion", "Fescue", "Marram", "Samphire", "Borage", "Comfrey", "Tormentil", "Woodruff")


def house_name(i: int) -> str:
    return f"{HOUSE_NAMES[i % len(HOUSE_NAMES)]} (house)"


class Crowd:
    """The walkers on stream and what chat asked of them. Used on the render thread only."""

    def __init__(self):
        self.royale_at: float | None = None  # when the garden next opens a Battle Royale on its own
        self.walkers: dict[str, Walker] = {}
        self.seen_at: float | None = None  # chat lines up to here are done
        self.version = -1
        self.last = 0.0
        self.partners_seen = -1
        self.lurking: set[str] = set()  # Everyone in Chat: in your Twitch chat now, so they stay however quiet
        self.after_fight: set[str] = set()  # TikTok givers who cheer once their fight is over

    def clear(self) -> None:
        self.walkers.clear()
        self.lurking.clear()

    def come(self, key: str, name: str, now: float, settings: dict[str, Any], rnd=random) -> Walker | None:
        """The viewer's walker, brought in if new. None for a viewer with no partner critter yet while Starter
        Critters is on (user 2026-12-24: "until they do it via command, twitch extension then they wont show up as a
        chat walker"); they're told once a stream how to pick one."""
        w = self.walkers.get(key)
        if w is None:
            level = 0
            if needs_partner(key, settings):
                got = partners.PARTNERS.partner(key)
                if got is None:
                    ask_starter(key, name, settings, now)
                    return None
                num, glimmer, level = got
            else:
                num, glimmer = PICKS.of(key, name, rnd)
            most = int(number(settings, "most_walkers", WEAK_MOST if WEAK[0] else 25, 1, 100))
            while len(self.walkers) >= most:  # a house walker makes room first, then whoever was quiet longest
                del self.walkers[min(self.walkers, key=lambda k: (not k.startswith(HOUSE), self.walkers[k].seen))]
            edge = rnd.random() < 0.5
            w = Walker(key, name, num, glimmer, x=SPRITE / 2 if edge else W - SPRITE / 2,
                       heading=1.0 if edge else -1.0, seen=now, until=now + rnd.uniform(3.0, 8.0), started=now,
                       level=level)
            self.walkers[key] = w
        w.name, w.seen = name, now
        return w

    def follow_partners(self, settings: dict[str, Any], now: float) -> None:
        """A partner switched, grew or levelled (chat XP, the extension, a catch): its walker follows. Looked at
        only when the partner record changed."""
        if partners.PARTNERS.version == self.partners_seen:
            return
        self.partners_seen = partners.PARTNERS.version
        for key, w in list(self.walkers.items()):
            if not needs_partner(key, settings):
                continue
            got = partners.PARTNERS.partner(key)
            if got is None:
                del self.walkers[key]
                continue
            num, glimmer, level = got
            if (num, glimmer) != (w.num, w.glimmer):
                grew = partners.next_form(w.num) == num and glimmer == w.glimmer
                was = w.num
                w.num, w.glimmer = num, glimmer
                if grew:
                    w.grew_at, w.grew_from = now, was
            w.level = level

    def read_chat(self, settings: dict[str, Any], now: float, live: bool) -> None:
        _MONTHLY[0] = bool(settings.get("monthly_reset", True))
        if FEED.version == self.version:
            return
        self.version, lines = FEED.snapshot()
        if self.seen_at is None:  # what chat said before it was added doesn't bring walkers now
            self.seen_at = max((line.at for line in lines), default=0.0)
            return
        newest = self.seen_at
        for line in lines:
            if line.at <= self.seen_at:
                continue
            newest = max(newest, line.at)
            message = line.message
            if message.notice or not live or not message.user:
                continue
            if not settings.get(f"play_{message.platform}", True):  # Quick Start's places: only those walk
                continue
            key = f"{message.platform}:{message.user_id or message.user.lower()}"
            boss = bool(set(getattr(message, "badges", ()) or ()) & {"moderator", "broadcaster", "owner"})
            heard(self, key, message.user, message.text, now, settings, boss=boss,
                  ignored=getattr(message, "ignored", ""))
        self.seen_at = newest

    def keep_house(self, count: int, now: float, settings: dict[str, Any], rnd=random) -> None:
        """Keep `count` house walkers on the hill (fewer when viewers fill it: the hill is theirs first). They
        never go quiet, and none of them is anyone's pick."""
        most = int(number(settings, "most_walkers", WEAK_MOST if WEAK[0] else 25, 1, 100))
        viewers = sum(1 for k in self.walkers if not k.startswith(HOUSE))
        count = max(0, min(int(count), HOUSE_MOST, most - viewers))
        have = sorted((k for k in self.walkers if k.startswith(HOUSE)), key=lambda k: int(k[len(HOUSE):]))
        fighting = set(walker_arena.ARENA.names) if walker_arena.ARENA.busy() else set()
        for key in have[count:]:
            if key not in fighting:  # one in a Battle Royale stays to the end
                del self.walkers[key]
        commons = [k for k in village() if k.rarity == "common"] or village()
        i = 0
        while sum(1 for k in self.walkers if k.startswith(HOUSE)) < count and i < HOUSE_MOST:
            key = f"{HOUSE}{i}"
            if key not in self.walkers and commons:
                edge = rnd.random() < 0.5
                self.walkers[key] = Walker(key, house_name(i), commons[(i * 7 + 3) % len(commons)].num, False,
                                           x=rnd.uniform(SPRITE, W - SPRITE), heading=1.0 if edge else -1.0, seen=now,
                                           until=now + rnd.uniform(3.0, 8.0), started=now)
            i += 1
        for key, w in self.walkers.items():
            if key.startswith(HOUSE):
                w.seen = now

    def house_royale(self, settings: dict[str, Any], now: float, live: bool, rnd=random) -> str:
        """Battle Royale Every: while live, the garden opens one itself at a random moment between the two times
        (entry 0). What it did, for tests."""
        if not settings.get("house_royale", False) or not live:
            self.royale_at = None
            return "off"
        low = number(settings, "house_royale_min", 20, 1, 720)
        high = max(low, number(settings, "house_royale_max", 45, 1, 720))
        if self.royale_at is None:
            self.royale_at = now + rnd.uniform(low, high) * 60
            return "set"
        if now < self.royale_at:
            return "waiting"
        self.royale_at = now + rnd.uniform(low, high) * 60
        if len(self.walkers) < 2:  # too few on the hill to fight: wait for the next time (no "not enough" line)
            return "too few"
        done = walker_arena.open_royale(walker_arena.ARENA, 0, now, settings, lambda line: _say(settings, line),
                                        house=True)
        if done == "open":
            log.info("chat walkers: the garden opened a Battle Royale on its own")
        return done

    def tidy(self, settings: dict[str, Any], now: float) -> None:
        idle_s = number(settings, "idle_minutes", 10, 1, 240) * 60
        for key in [k for k, w in self.walkers.items() if now - w.seen > idle_s and k not in self.lurking]:
            del self.walkers[key]

    def keep_lurkers(self, settings: dict[str, Any], now: float, live: bool, rnd=random) -> str:
        """Everyone in Chat (user 2026-12-30: "show critter for anyone who joins and lurks or hang out in chat and it
        keeps walking until they leave"): everyone in your Twitch chat walks, typing or not, from Twitch's chatter
        list (walker_lurkers.py, once a minute). One who leaves goes once Leave After has passed since they last
        typed or came. Chatters come first: a lurker only takes a free spot. What it did, for tests."""
        if who_walks(settings) != "everyone" or not live or not settings.get("play_twitch", True):
            self.lurking.clear()
            return "off"
        walker_lurkers.want(now)
        found = walker_lurkers.chatters(now)
        if found is None:  # no fresh list (signed out, no permission yet, Twitch quiet): nobody is sent away for it
            return "no list"
        self.lurking &= set(found)  # who left stops being kept; tidy() lets them go after Leave After
        most = int(number(settings, "most_walkers", WEAK_MOST if WEAK[0] else 25, 1, 100))
        from sprigcast import ignored as ignore_list

        for key, name in found.items():
            if key in self.walkers:
                self.lurking.add(key)
                continue
            if len([k for k in self.walkers if not k.startswith(HOUSE)]) >= most:
                break
            if hidden(name, settings, now) or ignore_list.why("twitch", name, (), now):
                continue
            if needs_partner(key, settings) and partners.PARTNERS.partner(key) is None:
                continue  # no starter yet: they're told when they first type, never while lurking
            if self.come(key, name, now, settings, rnd) is not None:
                self.lurking.add(key)
        return "kept"


_FOLDED: set[str] = set()  # old Also Hide boxes already moved into the Ignore List


def fold_hidden(settings: dict[str, Any]) -> None:
    """A Chat Walkers leaf's old "Also Hide" names move into the one Ignore List (user 2026-12-08), once each."""
    extra = str(settings.get("hidden_accounts") or "")
    if not extra.strip() or extra in _FOLDED:
        return
    _FOLDED.add(extra)
    try:
        from sprigcast import ignored

        for name in extra.replace(";", ",").replace("\n", ",").split(","):
            if ignored.clean(name):
                ignored.add(name)
    except Exception:  # noqa: BLE001
        log.debug("chat walkers: old hidden names not moved", exc_info=True)


def own_bots(now: float) -> frozenset:
    """Your SprigCast chat bot's names on Twitch, YouTube and Kick (lower case), looked up at most once a minute."""
    if now - _OWN_BOT["at"] >= 60.0:
        _OWN_BOT["at"] = now
        try:
            from sprigcast import chat_bot

            _OWN_BOT["names"] = frozenset(chat_bot.bot_names())
        except Exception:  # noqa: BLE001  (no bot, or no chat bot in this copy)
            _OWN_BOT["names"] = frozenset()
    return _OWN_BOT["names"]


def hidden(name: str, settings: dict[str, Any], now: float = 0.0) -> bool:
    """A bot or an account you listed: it never walks. The Ignore List decides now (the hub notes it on each line);
    this still honours a leaf's old Hide Chat Bots / Also Hide, whose names fold into the list."""
    fold_hidden(settings)
    who = name.strip().lstrip("@").lower()
    if not who:
        return True
    if settings.get("hide_bots", True) and (who in BOTS or who in own_bots(now)):
        return True
    extra = str(settings.get("hidden_accounts") or "").replace(";", ",").replace("\n", ",")
    return who in {n.strip().lstrip("@").lower() for n in extra.split(",") if n.strip()}


def heard(crowd: Crowd, key: str, name: str, text: str, now: float, settings: dict[str, Any], rnd=random,
          boss: bool = False, ignored: str = "") -> str:
    """One chat line: a walker comes (or stays), and a command does its thing. What it did, for tests.
    ignored: why the Ignore List leaves this account out (the line's own note). Your own account (My Own Account on)
    gets no walker, but can still open a Battle Royale."""
    if ignored or hidden(name, settings, now):
        words = text.strip()[1:].split() if ignored == "own" and text.strip().startswith("!") else []
        mode = BOSS_GAMES.get(words[0].lower()) if words else None
        if mode and settings.get(mode[1], False) and boss:
            entry = int(words[1]) if len(words) > 1 and words[1].isdigit() else 0
            return _open(mode[0], entry, now, settings, lambda line: _say(settings, line))
        return "hidden"
    text = text.strip()
    words = text[1:].split() if text.startswith("!") else []
    command = words[0].lower() if words else ""
    if command == "critters":  # the critter guide on the website; answered in the chat it was typed in
        if settings.get("chat_replies", True) and _chat_live():
            line = partners.guide_line(key, name, " ".join(words[1:]))
            place = key.partition(":")[0]
            if line and place in ("youtube", "kick"):
                from sprigcast import chat_bot

                walker_chat.send(chat_bot.say, line, (place,))
            elif line:
                walker_chat.send(community.say, line)
        return command
    if command in ("starter", "critter") and settings.get("starters", True):
        if settings.get("chat_replies", True):
            line = (partners.starter(key, name, " ".join(words[1:])) if command == "starter"
                    else partners.show(key, name))
            if line:  # ("": Critter Catch answered their !starter just now)
                _say(settings, line)
        if command == "starter":
            crowd.follow_partners(settings, now)
            crowd.come(key, name, now, settings, rnd)
        return command
    if command == "swap" and settings.get("starters", True):  # (user 2026-12-25) swap in a move they have unlocked
        asked = len(words) > 1
        mark = f"swapped:{key}" if asked else f"swap:{key}"
        answer = (settings.get("chat_replies", True) and now - _WINS_ASKED.get(mark, -1e9) >= (
            SWAP_SAY_S if asked else walker_arena.WINS_SAY_S))
        if asked or answer:  # the swap itself always happens; only the reply waits
            line = partners.swap_line(key, name, " ".join(words[1:]))
            if answer:
                _WINS_ASKED[mark] = now
                _say(settings, line)
        return command
    if command == "team" and settings.get("starters", True):  # (user 2026-12-26) the three that fight in team battles
        asked = len(words) > 1
        mark = f"teamed:{key}" if asked else f"team:{key}"
        answer = (settings.get("chat_replies", True) and now - _WINS_ASKED.get(mark, -1e9) >= (
            SWAP_SAY_S if asked else walker_arena.WINS_SAY_S))
        if asked or answer:  # the team itself is always set; only the reply waits
            line = partners.team_line(key, name, " ".join(words[1:]))
            if asked:
                crowd.follow_partners(settings, now)  # the lead walks with them
            if answer and line:
                _WINS_ASKED[mark] = now
                _say(settings, line)
        return command
    w = crowd.come(key, name, now, settings, rnd)
    if w is None:  # no partner yet: what needs no walker still works; a game they asked to join says how to pick one
        game = BOSS_GAMES.get(command)
        if game and settings.get(game[1], False) and boss:  # you or a mod open a game without walking (Rosemary)
            entry = int(words[1]) if len(words) > 1 and words[1].isdigit() else 0
            return _open(game[0], entry, now, settings, lambda line: _say(settings, line))
        if command in ("wins", "champions"):
            return _wins(key, name, command, now, settings)
        if command in ("duel", "accept", "join", "royale", "walker", *EMOTES):
            ask_starter(key, name, settings, now, again=command in ("duel", "accept", "join", "royale"))
        return "no partner"
    if text in ("1", "2", "3", "4") and walker_arena.ARENA.phase == "fight":  # a fighter's viewer picks a move
        if walker_arena.pick(walker_arena.ARENA, w.key, int(text)):
            return "move"
    if not text.startswith("!"):
        limit = int(number(settings, "bubble_letters", 40, 5, 200))
        if settings.get("bubbles", True) and len(text) <= limit:  # longer lines walk quietly (user 2026-12-08)
            w.bubble, w.bubble_until = text, now + BUBBLE_S
        return "chat"
    words = text[1:].split()
    command = words[0].lower() if words else ""
    walker_word = str(settings.get("command") or "walker").strip().lstrip("!").lower()
    if command in EMOTES:
        w.state, w.started = command, now
        w.until = now + EMOTE_S[command]
        return command
    if command == walker_word:
        return pick(w, " ".join(words[1:]), settings)
    def say(line: str) -> None:
        _say(settings, line)

    arena = walker_arena.ARENA
    if command == "duel" and settings.get("duels", False) and len(words) > 1:
        other = next((o for o in crowd.walkers.values()
                      if o.name.lower() == words[1].lstrip("@").lower() and o is not w), None)
        if other is None or other.key.startswith(HOUSE):  # a house walker can't type !accept
            return "no duel"
        stake = int(words[2]) if len(words) > 2 and words[2].isdigit() else 0
        return walker_arena.challenge(arena, w.key, w.name, other.key, other.name, stake, now, settings, say)
    if command == "accept" and arena.mode == "duel":
        done = walker_arena.accept(arena, w.key, now, say)
        return done
    game = BOSS_GAMES.get(command)
    if game and settings.get(game[1], False) and boss:
        entry = int(words[1]) if len(words) > 1 and words[1].isdigit() else 0
        return _open(game[0], entry, now, settings, say)
    if command == "royale" and settings.get("royale", False) and settings.get("viewer_royale", False) and not boss:
        return walker_arena.viewer_royale(arena, w.key, w.name, now, settings, say)
    if command == "join" and arena.mode in ("royale", "teams", "cup"):
        return walker_arena.join(arena, w.key, w.name, say, words[1] if len(words) > 1 else "")
    if command in ("wins", "champions"):
        return _wins(w.key, w.name, command, now, settings)
    if command == "moves":
        return _moves(w, now, settings)
    return "chat"


MOVES = "{name}'s {critter} (Lv {level}, {kind}): {moves}."


def _moves(w: Walker, now: float, settings: dict[str, Any]) -> str:
    """!moves: the four moves their critter knows now, numbered as a fight picks them (user 2026-12-25 battle plan:
    "one command shows the partner's level, stats and moves"); once every WINS_SAY_S a viewer."""
    if not settings.get("chat_replies", True):
        return "chat"
    mark = f"moves:{w.key}"
    if now - _WINS_ASKED.get(mark, -1e9) < walker_arena.WINS_SAY_S:
        return "too soon"
    _WINS_ASKED[mark] = now
    level = w.level or walker_battle.DEFAULT_LEVEL
    known = critter_battle.moves()
    listed = ", ".join(f"{i} {m} ({(known.get(m) or {}).get('type', 'Plain')})"
                       for i, m in enumerate(partners.moves_of(w.key, w.num, level), 1))
    kind = find(str(w.num))
    _say(settings, community.words(MOVES, name=w.name, critter=kind.name if kind else "critter", level=level,
                                   kind=walker_battle.type_of(w.num) or "Plain", moves=listed or "Tackle"))
    return "moves"


def _wins(key: str, name: str, command: str, now: float, settings: dict[str, Any]) -> str:
    """!wins / !champions: read from the wins board, so they need no walker; once every WINS_SAY_S a viewer."""
    if not settings.get("chat_replies", True):
        return "chat"
    if now - _WINS_ASKED.get(key, -1e9) < walker_arena.WINS_SAY_S:
        return "too soon"
    _WINS_ASKED[key] = now
    if len(_WINS_ASKED) > 500:
        _WINS_ASKED.clear()
    _say(settings, walker_arena.wins_line(key, name) if command == "wins" else walker_arena.champions_line(bool(settings.get("monthly_reset", True))))
    return command


def _open(mode: str, entry: int, now: float, settings: dict[str, Any], say) -> str:
    if mode == "royale":
        return walker_arena.open_royale(walker_arena.ARENA, entry, now, settings, say)
    return walker_arena.open_game(walker_arena.ARENA, mode, entry, now, settings, say)


# what you or a mod types -> (walker_arena mode, the setting that must be on)
BOSS_GAMES = {"royale": ("royale", "royale"), "teams": ("teams", "teams"), "tourney": ("cup", "tourney")}
SWAP_SAY_S = 5.0  # a viewer's "!swap 1 Vine Whip" is answered at most this often (Rosemary)
_WINS_ASKED: dict[str, float] = {}  # walker key -> when they last asked !wins / !champions


def arena(now: float | None = None) -> dict[str, Any]:
    """The duel or Battle Royale running now, for the picture (walker_arena.Arena.state): mode "" when none."""
    return walker_arena.ARENA.state(time.monotonic() if now is None else now)


def settle_arena(crowd: Crowd, settings: dict[str, Any], now: float, rnd=random) -> None:
    """Move the duel or Battle Royale on, and pose its walkers: the winner hops, the knocked out rest."""
    a = walker_arena.ARENA
    walkers = crowd.walkers  # what each fighter is: its critter and its partner's level (walker_battle)
    walker_battle.CRITTER_OF[0] = lambda key: ((walkers[key].num, walkers[key].level, walkers[key].glimmer)
                                               if key in walkers else None)
    before = (a.phase, a.round)
    lying = _lying({"mode": a.mode, "out": a.out, "winner": a.winner, "winners": a.winners})
    winners = {a.winner, *a.winners}
    house = [(w.key, w.name) for w in crowd.walkers.values() if w.key.startswith(HOUSE)]
    viewers = walker_arena.house_join(a, house, now)  # a royale the garden opened: its house walkers step in
    if viewers >= 0 and len(a.fighters) >= 2:
        _say(settings, walker_arena.HOUSE_ALONE if viewers == 0 else
             walker_arena.HOUSE_TOO.format(count=len(a.fighters)))
        log.info("chat walkers: Battle Royale with %d viewers and %d house walkers", viewers,
                 len(a.fighters) - viewers)
    walker_arena.tick(a, now, lambda line: _say(settings, line), rnd, quiet_start=viewers >= 0)
    if lying and not a.mode:  # over: the winner stands a moment; who was blown away strolls back in from the side
        for w in (crowd.walkers[key] for key in sorted(lying) if key in crowd.walkers):
            if w.key in winners and w.key not in a.out:
                w.state, w.started, w.until = "idle", now, now + rnd.uniform(0.8, 2.5)
                continue
            left = rnd.random() < 0.5
            far = SPRITE * number(settings, "size", 100, 40, 250) / 100 + rnd.uniform(0, 260)
            w.x, w.heading = (-far, 1.0) if left else (W + far, -1.0)
            w.state, w.started, w.until = "walk", now, now + (far + rnd.uniform(200, 700)) / SPEED
    if (a.phase, a.round) == before or not a.mode:
        return
    for key in a.out:
        w = crowd.walkers.get(key)
        if w is not None and w.state != "sleep":
            w.state, w.started, w.until = "sleep", now, now + walker_arena.DONE_S
    if a.phase == "done" and a.winner in crowd.walkers:
        w = crowd.walkers[a.winner]
        w.state, w.started, w.until = "jump", now, now + 1.4


def pick(w: Walker, wanted: str, settings: dict[str, Any]) -> str:
    current = find(str(w.num))
    if not wanted:
        count = len(village()) if not settings.get("only_caught", True) else JOURNALS.count(w.key)
        _say(settings, community.words(WHO, name=w.name, critter=current.name if current else "a critter",
                                       count=count, s="" if count == 1 else "s"))
        return "who"
    glimmer = wanted.lower().endswith(" glimmer") or wanted.lower().startswith("glimmer ")
    plain = wanted.lower().replace("glimmer", "").strip()
    kind = find(plain)
    if kind is None:
        _say(settings, community.words(NO_SUCH, name=w.name, wanted=plain[:30]))
        return "no such"
    owned = partners.PARTNERS.owns(w.key, kind.num, glimmer)
    if settings.get("only_caught", True) and not owned and not JOURNALS.caught(w.key, kind, glimmer):
        _say(settings, community.words(NOT_YOURS, name=w.name,
                                       critter=f"{kind.name} Glimmer" if glimmer else kind.name))
        return "not caught"
    if needs_partner(w.key, settings):
        if not owned:  # caught before partners existed (or Only Caught Critters off): theirs at its lowest level
            partners.PARTNERS.give(w.key, w.name, kind.num, glimmer, journal_level(w.key, kind.num))
        partners.PARTNERS.switch(w.key, w.name, kind.num, glimmer)
        w.level = partners.PARTNERS.level(w.key, kind.num, glimmer)
    w.num, w.glimmer = kind.num, glimmer
    PICKS.set(w.key, w.name, kind.num, glimmer)
    _say(settings, community.words(PICKED, name=w.name, critter=f"{kind.name} Glimmer" if glimmer else kind.name))
    return "picked"


_ASKED_STARTER: set[str] = set()  # viewers told how to pick a starter this stream (cleared at stream start)
# (user 2026-12-30 "make all things that might benefit from gifts be integrated with tiktok", optional; Rosemary's
# spec) TikTok Gift Cheers, off until switched on, Windows only (where TikFinity runs): a gift makes the giver's walker
# cheer. Not on the hill yet: it joins as chat would (a house walker steps aside); a hill full of viewers cheers for
# them instead, so a gift never pushes anyone off. One in a duel or Battle Royale cheers once the fight is over.
GIFTS_ON = sys.platform == "win32"
_GIFTS: list[tuple[str, str, float]] = []  # (key, name, when) heard, until a walkers picture reads them
_GIFTS_SEEN: set[str] = set()
GIFTS_MOST = 50  # heard while no picture reads them: the oldest go
GIFT_FRESH_S = 10.0  # (Rosemary) a gift heard longer ago than this (no leaf was drawing) cheers for no one


class _Unshown:
    """The settings kept but shown on no card: TikTok Gift Cheers too, unless TikFinity is on (Windows only)."""

    def __get__(self, obj, owner=None) -> tuple[str, ...]:
        try:
            from sprigcast.chat import tikfinity

            on = GIFTS_ON and tikfinity.enabled()
        except Exception:  # noqa: BLE001
            on = False
        return ("extension_code",) if on else ("extension_code", "tiktok_cheer")


def _heard(event) -> None:
    """A TikTok gift from the events feed (any thread): kept for the next frame."""
    try:
        if not GIFTS_ON or getattr(event, "platform", "") != "tiktok" or getattr(event, "kind", "") != "cheer":
            return
        name = str(getattr(event, "user", "") or "").strip()
        if not name or community.ignored_event(event):
            return
        ref = str(getattr(event, "id", "") or "")
        if ref:
            if ref in _GIFTS_SEEN:
                return
            if len(_GIFTS_SEEN) > 2000:
                _GIFTS_SEEN.clear()
            _GIFTS_SEEN.add(ref)
        _GIFTS.append((f"tiktok:{getattr(event, 'user_id', '') or name.lower()}", name, time.monotonic()))
        del _GIFTS[:-GIFTS_MOST]
    except Exception:  # noqa: BLE001 - a gift that can't be read only doesn't cheer
        log.debug("chat walkers: a TikTok gift couldn't be read", exc_info=True)


def _cheer(w: Walker, now: float) -> None:
    w.state, w.started, w.until = "cheer", now, now + EMOTE_S["cheer"]


def gift_cheer(crowd: Crowd, key: str, name: str, now: float, settings: dict[str, Any], rnd=random) -> str:
    """One TikTok gift: what it did, for tests."""
    if not settings.get("tiktok_cheer", False) or not settings.get("play_tiktok", True):
        return "off"
    if hidden(name, settings, now):
        return "hidden"
    arena = walker_arena.ARENA
    fighting = set(arena.names) if arena.busy() else set()
    if key in fighting:
        crowd.after_fight.add(key)
        return "after the fight"
    w = crowd.walkers.get(key)
    if w is None:
        most = int(number(settings, "most_walkers", WEAK_MOST if WEAK[0] else 25, 1, 100))
        viewers = sum(1 for k in crowd.walkers if not k.startswith(HOUSE))
        if viewers >= most:  # the hill is full of viewers: they all cheer for the giver
            for other in crowd.walkers.values():
                if other.key not in fighting:
                    _cheer(other, now)
            return "the hill cheers"
        if needs_partner(key, settings) and partners.PARTNERS.partner(key) is None:
            return "no partner"  # (a gift doesn't ask them to pick a starter: chat does that)
        w = crowd.come(key, name, now, settings, rnd)
        if w is None:
            return "no partner"
    _cheer(w, now)
    return "cheer"


def read_gifts(crowd: Crowd, settings: dict[str, Any], now: float, live: bool) -> None:
    """The gifts heard since the last frame, and the fighters' cheers that waited for their fight to end."""
    gifts = _GIFTS[:]
    del _GIFTS[:len(gifts)]
    if live and GIFTS_ON:
        for key, name, at in gifts:
            if now - at <= GIFT_FRESH_S:
                gift_cheer(crowd, key, name, now, settings)
    if crowd.after_fight and not walker_arena.ARENA.busy():
        for key in crowd.after_fight:
            w = crowd.walkers.get(key)
            if w is not None:
                _cheer(w, now)
        crowd.after_fight.clear()


_ASK_SOON: dict[str, tuple[str, float]] = {}  # key -> (name, when): waits for the Chat Bot's welcome, which may say it
ASK_WAIT_S = 4.0
_ASKED_FOR: list = [None]  # the stream they were told in (live_for_viewers()'s start time)


_CARRIED: set = set()  # partner files the old walker picks were carried into


def carry_over() -> None:
    """Once per account: walkers viewers picked before Starter Critters (a critter from their Field Journal) stay
    theirs as their partner, so nobody loses the walker they chose. A random Common they were handed doesn't."""
    path = partners.PARTNERS.path
    if path is None or path in _CARRIED:
        return
    _CARRIED.add(path)
    try:
        moved = partners.PARTNERS.carry_over(
            PICKS.rows, lambda key, num, glimmer: (kind := find(str(num))) is not None
            and JOURNALS.caught(key, kind, glimmer))
        if moved:
            log.info("chat walkers: %d earlier walker picks became partner critters", moved)
    except Exception:  # noqa: BLE001
        log.info("chat walkers: earlier picks not carried over", exc_info=True)


WHO_WALKS = ("house", "chat", "everyone")
_WARM: list = []


def warm_critters() -> None:
    """(Oak, Mike's build 11 log SC-UAMXJJ: a new Chat Walkers leaf's first frame took 1,390 ms) the critters'
    drawings file, the films' index, the film reader and the first name tag are made once on a worker when a leaf is
    made, so the first frame and the first chatter don't make them on the canvas's thread."""
    if _WARM:
        return
    _WARM.append(True)

    def warm() -> None:
        try:
            name = village()[0].name.lower()
            critter_rig.rig(name)  # (fills the whole drawings file)
            critter_models.info(name)
            import av  # noqa: F401 (the film reader, ~20 ms to load)

            _paint_words("Aa", 14, True, ("#f2f7f3", "#151c19e0"))  # Qt's words and its names for them, once
        except Exception:  # noqa: BLE001 (the frame reads them itself, as before)
            log.debug("chat walkers: warming the critters failed", exc_info=True)

    import threading

    threading.Thread(target=warm, name="walker-warm", daemon=True).start()


LURK_SIGN_IN = ("Only chatters walk for now. Sign in to Twitch again so lurkers walk too (Settings › Going Live › "
                "Destinations).")


def lurk_status(settings: dict[str, Any], live: bool) -> str:
    """Everyone in Chat while Twitch's sign-in can't list your chat (signed out, or signed in before the permission):
    the leaf's whole status, one fixed line (Poppy 12-30: translated as is, and a calm note, never "something's
    wrong"). "" otherwise: Twitch being quiet keeps the plain status."""
    if not live or who_walks(settings) != "everyone" or not settings.get("play_twitch", True):
        return ""
    return LURK_SIGN_IN if walker_lurkers.needs_sign_in() else ""


def who_walks(settings: dict[str, Any]) -> str:
    """Who Walks (user 2026-12-30): "house" = House Walkers walk with the viewers who join, "chat" = only viewers
    active in chat, "everyone" = everyone in chat, lurkers too. A leaf saved before there was a choice keeps what it
    did: its House Walkers count said whether they walked."""
    picked = settings.get("who_walks")
    if picked in WHO_WALKS:
        return str(picked)
    return "house" if number(settings, "house_walkers", 0, 0, HOUSE_MOST) > 0 else "chat"


def needs_partner(key: str, settings: dict[str, Any]) -> bool:
    """A real viewer walks as their partner critter (Starter Critters on). House and Simulate walkers don't."""
    return bool(settings.get("starters", True)) and not key.startswith((HOUSE, "test:"))


def ask_starter(key: str, name: str, settings: dict[str, Any], now: float, again: bool = False) -> None:
    """Tell a viewer with no partner how to pick a starter: once a stream (again: a game they tried to join
    asks once more, still at most twice). The first one waits ASK_WAIT_S, since the Chat Bot's welcome says it when
    there is one (user 2026-12-25: "along with there welcome message"); say_asks() says it otherwise."""
    since = live_for_viewers()
    if since != _ASKED_FOR[0]:
        _ASKED_FOR[0] = since
        _ASKED_STARTER.clear()
        _ASK_SOON.clear()
    mark = f"{key}#again" if again and key in _ASKED_STARTER else key
    if mark in _ASKED_STARTER or len(_ASKED_STARTER) > 5000:
        return
    _ASKED_STARTER.add(mark)
    if not again:
        _ASK_SOON[key] = (name, now + ASK_WAIT_S)
        return
    _ASK_SOON.pop(key, None)
    partners.claim_invite(key)
    _say(settings, partners.ask_line(name))


def say_asks(settings: dict[str, Any], now: float) -> None:
    """The waiting starter lines whose time is up, for viewers no welcome told and who still have no partner."""
    for key in [k for k, (_name, at) in _ASK_SOON.items() if now >= at]:
        name, _at = _ASK_SOON.pop(key)
        if partners.PARTNERS.partner(key) is None and partners.claim_invite(key):
            _say(settings, partners.ask_line(name))


def journal_level(key: str, num: int) -> int:
    """The level a critter from their Field Journal comes at: the highest they caught it at, else its stage's
    lowest (Critter Catch keeps "lv" per keeper)."""
    try:
        got = int((JOURNALS.keeper(key).get("lv") or {}).get(str(num)) or 0)
    except (TypeError, ValueError, AttributeError):
        got = 0
    return got or partners.lowest(num)


def in_journal(key: str, num: int, glimmer: bool) -> int | None:
    """For a team of three (partners.set_team): the level a critter they caught comes at, None when they didn't."""
    kind = find(str(num))
    return journal_level(key, num) if kind is not None and JOURNALS.caught(key, kind, glimmer) else None


partners.IN_JOURNAL["chat_walkers"] = in_journal

def _say(settings: dict[str, Any], text: str) -> None:
    """A line in chat, only while viewers watch: off air (walkers.test, a test royale) nothing goes to the real chat
    (Maple, 0.7-3: a test royale posted "Battle Royale! Type !join" off air)."""
    if settings.get("chat_replies", True) and _chat_live():
        walker_chat.send(community.say, text)  # (not on the canvas's thread: it reads the password store first)


def _chat_live() -> bool:
    return live_for_viewers() is not None


# Pictures (made once, kept) ------------------------------------------------------------------------------------


class _Pictures:
    def __init__(self):
        self.sprites: dict[tuple, Any] = {}
        self.words: dict[tuple, Any] = {}
        self.bubble_colours: tuple[str, str] | None = None  # the ones last said in the log

    def sprite(self, num: int, glimmer: bool, side: int, right: bool):
        key = (num, glimmer, side, right)
        made = self.sprites.get(key)
        if made is None:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QImage

            kind = find(str(num))
            image = QImage(str(_assets() / f"{kind.name.lower() if kind else ''}{'-glimmer' if glimmer else ''}.webp"))
            if image.isNull():
                return None
            image = _trimmed(image).scaledToHeight(side, Qt.TransformationMode.SmoothTransformation)
            if not right:  # the art faces right; a left-walker is its mirror
                image = image.flipped(Qt.Orientation.Horizontal) if hasattr(image, "flipped") else \
                    image.mirrored(True, False)
            made = self.sprites[key] = image
            if len(self.sprites) > 400:
                self.sprites.pop(next(iter(self.sprites)))
        return made

    def label(self, text: str, size: int, bubble: bool, colours: tuple[str, str]):
        key = (text, size, bubble, colours)
        made = self.words.get(key)
        if made is None:
            if bubble and colours != self.bubble_colours:  # (once per change: a bubble too faint to read shows here)
                self.bubble_colours = colours
                log.info("chat walkers: bubbles in %s, %d%% solid, words in %s", colours[1][:7],
                         round(style.qcolor(colours[1]).alphaF() * 100), colours[0][:7])
            made = self.words[key] = _paint_words(text, size, bubble, colours)
            if len(self.words) > 300:
                self.words.pop(next(iter(self.words)))
        return made


def _trimmed(image):
    """The picture without its see-through border, so the name sits right over the critter's head."""
    from PySide6.QtGui import QImage

    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    alpha = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    alpha = alpha[:, 3:image.width() * 4:4]
    rows, cols = np.flatnonzero(alpha.max(axis=1) > 8), np.flatnonzero(alpha.max(axis=0) > 8)
    if not len(rows) or not len(cols):
        return image
    return image.copy(int(cols[0]), int(rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))


def _paint_words(text: str, size: int, bubble: bool, colours: tuple[str, str]):
    """A name tag (outlined words) or a chat bubble (words on a rounded card), drawn once."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QFont,
        QFontMetricsF,
        QImage,
        QPainter,
        QPainterPath,
        QPen,
    )

    font = QFont()
    font.setPixelSize(size)
    font.setBold(True)
    metrics = QFontMetricsF(font)
    pad = size * 0.5 if bubble else 3.0
    w = max(8, int(metrics.horizontalAdvance(text) + pad * 2 + 2))
    h = max(8, int(metrics.height() + pad * (1.2 if bubble else 2)))
    image = QImage(w, h, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    text_colour, card_colour = style.qcolor(colours[0]), style.qcolor(colours[1])
    if bubble:
        p.setBrush(card_colour)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2.4, h / 2.4)
        p.setPen(text_colour)
        p.setFont(font)
        p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, text)
    else:  # outlined, so a name reads over any game
        path = QPainterPath()
        path.addText(pad, pad + metrics.ascent(), font, text)
        p.setPen(QPen(QColor(0, 0, 0, 200), max(2.0, size / 6), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.fillPath(path, text_colour)
    p.end()
    return image


PICTURES = _Pictures()
_ASKED: list[tuple[str, int]] = []  # ("test", n) / ("clear", 0) from apps, done on the next frame
_HOUSE: list[int | None] = [None]  # house walkers asked for by an app (walkers.house), until SprigCast closes
_SHOWN: list[dict] = []  # who's walking, for walkers.get (written on the render thread)


@register(KIND)
class ChatWalkersSource(Source):
    label = "Chat Walkers"
    defaults = {"play_twitch": True, "play_youtube": True, "play_kick": True, "play_tiktok": True,
                "monthly_reset": True, "who_walks": "chat", "most_walkers": WEAK_MOST if WEAK[0] else 25, "idle_minutes": 10, "size": 100, "bubbles": True, "names": True,
                "command": "walker", "only_caught": True, "starters": True, "show_levels": True,
                "duels": False, "chat_replies": True,
                "royale": False, "duel_max_stake": walker_arena.STAKE_DEFAULT, "royale_join_s": walker_arena.JOIN_DEFAULT,
                "win_bonus": walker_arena.BONUS_DEFAULT, "house_walkers": 0, "house_royale": False,
                "house_royale_min": 20, "house_royale_max": 45, "teams": False, "tourney": False,
                "viewer_royale": False, "viewer_royale_cost": walker_arena.VIEWER_COST_DEFAULT,
                "viewer_royale_wait": walker_arena.VIEWER_WAIT_DEFAULT, "bubble_letters": 40, "hide_bots": True, "hidden_accounts": "",
                "tiktok_cheer": False,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "extension_code": ""}
    cards = (("Who Walks", ("who_walks", "play_twitch", "play_youtube", "play_kick", "play_tiktok")),
             ("Walkers", ("most_walkers", "idle_minutes", "size", "names", "bubbles", "bubble_letters", "text_color",
                           "card_color", "tiktok_cheer")),
             ("Chat", ("command", "only_caught", "starters", "show_levels", "duels", "royale", "viewer_royale", "viewer_royale_cost",
                      "viewer_royale_wait", "teams", "tourney", "duel_max_stake", "royale_join_s", "win_bonus",
                      "chat_replies", "monthly_reset")),
             ("House Walkers", ("house_walkers", "house_royale", "house_royale_min", "house_royale_max")),
             ("Twitch Extension", ()))  # Hide Chat Bots and Also Hide, and where it pairs
    # (user 2026-12-16 "remove the connect and disconnect so that it can stay in one location") the code box and
    # Connect / Disconnect are gone from here: the extension pairs in Tools → Twitch Extension only
    unshown = _Unshown()  # TikTok Gift Cheers only while TikFinity is on (Windows); kept as saved while it's hidden
    placeholders = {"hidden_accounts": "Names, split by commas"}
    canvas_fps = FPS  # the canvas's pace: the engine sets it (and again when it changes)
    ranges = {"most_walkers": (1, 100, 1, ""), "idle_minutes": (1, 240, 1, "min"), "size": (40, 250, 5, "%"),
              "duel_max_stake": (0, 100000, 10, " points"), "royale_join_s": (10, 300, 5, "s"),
              "win_bonus": (0, 100000, 10, " points"), "viewer_royale_cost": (0, 100000, 10, " points"),
              "viewer_royale_wait": (1, 720, 1, "min"),
              "house_walkers": (0, HOUSE_MOST, 1, ""), "house_royale_min": (1, 720, 1, "min"),
              "house_royale_max": (1, 720, 1, "min"),
              "bubble_letters": (5, 200, 5, "letters")}
    labels = {"house_walkers": "Walkers on the Hill", "house_royale": "Battle Royale on Its Own",
              "house_royale_min": "One Every", "house_royale_max": "At the Latest Every",
              "royale": "Battle Royale", "duel_max_stake": "Most Stake", "royale_join_s": "Join Time", "win_bonus": "Win Bonus",
              "bubble_letters": "Bubble Limit", "hide_bots": "Hide Chat Bots", "hidden_accounts": "Also Hide",
              "most_walkers": "Most Walkers", "idle_minutes": "Leave After", "command": "Chat Command",
              "only_caught": "Only Caught Critters", "chat_replies": "Chat Replies", "size": "Critter Size",
              "names": "Names", "bubbles": "Chat Bubbles", "duels": "Duels",
              "viewer_royale": "Viewers Start One", "viewer_royale_cost": "Cost to Start",
              "viewer_royale_wait": "Wait Between", "teams": "Team Battles", "tourney": "Tournaments",
              "starters": "Starter Critters", "show_levels": "Show Levels",
              "play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick", "play_tiktok": "TikTok",
              "monthly_reset": "Reset Each Month", "who_walks": "Who Walks",
              "tiktok_cheer": "TikTok Gift Cheers"}
    shows_when = {"house_walkers": ("who_walks", ("house",)),  # (a Battle Royale on its own uses whoever walks)
                  "house_royale_min": ("house_royale", (True,)), "house_royale_max": ("house_royale", (True,)),
                  "bubble_letters": ("bubbles", (True,)), "duel_max_stake": ("duels", (True,)),
                  "royale_join_s": ("royale", (True,)),
                  "viewer_royale": ("royale", (True,)), "viewer_royale_cost": ("viewer_royale", (True,)),
                  "viewer_royale_wait": ("viewer_royale", (True,))}
    # (user 2026-12-27 22:10Z "looks better", Petal's card drawing pc-08/walkers-settings-*.png and GAMES-SPEC.md)
    # Quick Start: the command and how many walk, then where chat plays as place cards. Walkers and Fights are switch
    # cards; their numbers sit in panels under them (step_bars), shown only while their switch is on. Critter Size and
    # Bubble Limit stay in Pick a Look. No grey lines under rows.
    steps = (("Quick Start", ("who_walks", "command", "most_walkers", "idle_minutes", "play_twitch", "play_youtube",
                              "play_kick", "play_tiktok")),
             ("Walkers", ("only_caught", "starters", "show_levels", "names", "bubbles", "chat_replies", "tiktok_cheer",
                          "hide_bots", "hidden_accounts",
                          "house_walkers", "house_royale", "house_royale_min", "house_royale_max")),
             ("Fights", ("duels", "royale", "teams", "tourney", "viewer_royale", "duel_max_stake", "win_bonus",
                         "royale_join_s", "viewer_royale_cost", "viewer_royale_wait")),
             ("Leaderboard", ("monthly_reset",)),
             ("Pick a Look", ("size", "bubble_letters", "text_color", "card_color")))
    step_bars = {"play_twitch": "Chat Plays", "hide_bots": "Hidden", "house_walkers": "House Walkers",
                 "duel_max_stake": "Stakes", "royale_join_s": "Battle Royale"}
    place_cards = ("play_twitch", "play_youtube", "play_kick", "play_tiktok")
    # (user 2026-12-30) who walks: 1. house walkers walk with the viewers who join, 2. only viewers active in chat,
    # 3. everyone in chat, lurkers too, until they leave (Twitch's chatter list; walker_lurkers.py). User 03:33Z "make
    # sure it is specified": the card says Twitch Only (YouTube and Kick don't say who is watching, only chatters walk)
    choices = {"who_walks": [("house", "With House Walkers"), ("chat", "Only Chatters"),
                             ("everyone", "Everyone in Chat")]}
    pick_cards = {"who_walks": {"house": ("walkers", "Viewers Join Them"), "chat": ("chat", "Active in Chat"),
                                "everyone": ("people", "Lurkers Too, Twitch Only")}}
    fills = {"who_walks": {"house": {"house_walkers": 3}}}
    switch_cards = {"only_caught": "bug", "starters": "star", "show_levels": "bars", "names": "nametag",
                    "bubbles": "chat", "chat_replies": "reply", "duels": "target", "royale": "star",
                    "teams": "people", "tourney": "flag", "viewer_royale": "play",
                    "tiktok_cheer": "gift"}  # (Petal: the crown is Fan Crown's)
    number_pairs = {"house_royale_min": ("house_royale_max", "to")}
    step_tabs = {"Quick Start": "Start", "Walkers": "Walkers", "Fights": "Fights",
                 "Leaderboard": "Board", "Pick a Look": "Look"}
    tab_samples = {"Quick Start": "tab:walkers", "Walkers": "tab:walkers", "Fights": "tab:fights",
                   "Leaderboard": "tab:fights", "Pick a Look": "tab:look"}
    # (Petal's card drawing, user OK 12-27) Only Caught Critters is a card with no pairing line: the extension pairs in
    # Tools → Twitch Extension only (user 2026-12-16 "so that it can stay in one location")
    sleeps = True
    own_sprig = (W, H)  # added from + → Plugins, it gets its own sprig filling the canvas, on top
    tall_twin = (TALL_W, TALL_H)  # on a vertical canvas: a twin following this one, drawn the canvas's shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A few critters walking with their names, one saying something (the pop-up's Preview): no chat read."""
        _MISSED[0] = False
        from sprigcast.community import SAMPLE_NAMES

        s = {**cls.defaults, **settings}
        side = int(SPRITE * number(s, "size", 100, 40, 250) / 100)
        if simulation in cls.tab_samples.values():
            return cls._tab_sample(s, side, simulation)
        gap = int(side * 1.6)  # a walker and its name tag each
        d = cls._sample_walkers(s, simulation, W, H, [gap * (i + 0.5) for i in range(len(SAMPLE_NAMES))])
        band = min(H, int(side * 3.4) + 60)  # the walkers' strip along the bottom, so they read in a small card
        wide = min(W, max(gap * len(SAMPLE_NAMES), band * 2))  # only the walkers, not the whole width
        return d.paint().copy(0, H - band, wide, band)

    @classmethod
    def _tab_sample(cls, s: dict[str, Any], side: int, tab: str):
        """The open tab's own picture: a duel at its finishing move, the house walkers, or (Look) always the same
        piece of the hill, so Critter Size shows. Nothing real is touched."""
        from sprigcast.community import SAMPLE_NAMES

        if tab in ("tab:walkers", "tab:look"):  # three, close up, so their names read
            look = tab == "tab:look"
            step = max(94, side * 1.45) if look else side * 1.45
            wide, band = (340, 260) if look else (int(step * 3), int(side * 2.6))
            spots = [W / 2 + step * (i - 1) for i in range(3)]
            return cls._sample_walkers(s, None, W, H, spots).paint().copy((W - wide) // 2, H - band, wide, band)
        now, fight = 100.0, None
        if tab == "tab:fights":
            a, b = (Walker(f"sample:{n}", n, find(n).num, False, 0.0, 1.0, now, "idle", now + 9, now - 9)
                    for n in SAMPLE_NAMES[:2])
            walkers = [a, b]
            bout = _sample_bout(a, b)
            fight = {"mode": "duel", "phase": "fight", "fighters": [a.key, b.key], "pairs": [[a.key, b.key]],
                     "names": {a.key: a.name, b.key: b.name}, "bouts": [bout], "out": [], "round": 0,
                     "phase_s": bout["end"] - walker_fight.CHARGE_S * 0.4}
            reach = side * (GAP + _half(a.num) + _half(b.num))
            a.x, b.x, b.heading = W / 2 - reach / 2, W / 2 + reach / 2, -1.0
            wide = side * 6
        else:
            count = max(1, min(3, int(number(s, "house_walkers", 0, 0, HOUSE_MOST)) or 3))
            gap = side * 1.7
            walkers = [Walker(f"{HOUSE}{i}", house_name(i), find(SAMPLE_NAMES[i % len(SAMPLE_NAMES)]).num, False,
                              W / 2 + gap * (i - (count - 1) / 2), 1.0 if i % 2 else -1.0, now, "walk", now + 9, now - 9)
                       for i in range(count)]
            wide = max(side * 4.4, gap * count)
        band, wide = min(H, int(side * 3.4) + 60 if fight else int(side * 2.6)), min(W, int(wide))
        return draw_walkers(walkers, s, now, W, H, fight=fight).paint().copy((W - wide) // 2, H - band, wide, band)

    @classmethod
    def settings_opened(cls, settings: dict[str, Any]) -> dict[str, Any]:
        """The pop-up opens on what a leaf saved before Who Walks did (its House Walkers count), not the default."""
        if settings.get("who_walks") not in WHO_WALKS:
            settings["who_walks"] = who_walks(settings)
        return settings

    @classmethod
    def sample_waiting(cls) -> bool:
        """(Lichen, 0.7-6: the Preview showed the names and only one critter) the last sample was drawn while a
        critter's moves were still being painted on their thread: the Preview and Build paint it again."""
        return _MISSED[0]

    @classmethod
    def canvas_sample(cls, settings: dict[str, Any]):
        """Build's canvas: the whole leaf with the walkers TRUE TO SIZE along its bottom, spread out as they walk live
        (user 2026-12-10 "do they actually look like this live so big?": the pop-up's close-up strip, fitted to
        the leaf, drew them about 3x too big)."""
        _MISSED[0] = False
        from sprigcast.community import SAMPLE_NAMES

        s = {**cls.defaults, **settings}
        w, h = (TALL_W, TALL_H) if s.get("follows") else (W, H)
        n = len(SAMPLE_NAMES)
        return cls._sample_walkers(s, None, w, h, [w * (i + 0.5) / n for i in range(n)]).paint()

    @classmethod
    def _sample_walkers(cls, s: dict[str, Any], simulation: str | None, w: int, h: int, xs: list[float]):
        from sprigcast.community import SAMPLE_NAMES

        side = int(SPRITE * number(s, "size", 100, 40, 250) / 100)
        colours = (str(s.get("text_color") or "#f2f7f3"), str(s.get("card_color") or "#151c19e0"))
        d = drawn.Drawn(w, h)
        grow = tall_grow(w, h)
        if grow != 1.0:  # as the live picture (paint_walkers)
            d.scale(grow, grow)
            w, h, xs = int(w / grow), int(h / grow), [x / grow for x in xs]
        floor = h - FLOOR
        for i, name in enumerate(SAMPLE_NAMES[:len(xs)]):
            kind = find(name)
            if kind is None:
                continue
            x = xs[i]  # the Preview: close together at the left, so it can show them big (Dew, V1 build 9)
            _x, _y, tall = _put(d, kind.num, False, side, i % 2 == 0, ("walk", "wave", "idle", "walk", "jump")[i % 5], 3, x, floor)
            top = floor - tall
            y = top
            if s.get("names", True):
                tag = PICTURES.label(name, max(12, side // 5), False, colours)
                y -= tag.height()
                d.image(f"walker-name:{name}:{side}:{colours}", tag, x - tag.width() / 2, y, tag.width(), tag.height())
            said = GREETINGS[i % len(GREETINGS)] if simulation else ("hi chat!" if i == 1 else "")
            if said and s.get("bubbles", True):  # Simulate: each one walks in saying hello (Dew 12-08 sweep #21)
                bubble = PICTURES.label(said, max(12, side // 5), True, colours)
                y -= bubble.height() + 4
                d.image(f"walker-bubble:{said}:{side}:{colours}", bubble, x - bubble.width() / 2, y,
                        bubble.width(), bubble.height())
        return d

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        # TikTok too (Dew, overnight check E16): its chat walks in through TikFinity, as on Emote Wall's menu
        return [(f"{p}:chat", "Chatters Walk In", p) for p in ("twitch", "youtube", "kick", "tiktok")]

    def simulate(self, simulation: str) -> bool:
        """Five made-up walkers come in (as walkers.test): no chat read or said, no pick saved."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        _ASKED.append(("test", 5))
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self.crowd = Crowd()
        walker_battle.warm_tables()  # the move tables, read on a worker before the first fight
        warm_critters()  # the critters' drawings and films' index, read on a worker before the first frame
        self._empty_sent = False
        self._still = None  # what a hill where nothing moves looked like when last drawn
        self._drew_at = 0.0
        self._clock = FrameClock()
        self._followed = -1.0  # the leader's crowd.last when this twin last drew
        self.status = "waiting for chat (while you're live)"
        if not self.follows:
            _LEADERS[source_id] = self

    @property
    def follows(self) -> str:
        """The leaf this vertical twin follows ('' for a leaf of its own)."""
        return str(self.settings.get("follows") or "")

    @property
    def size(self) -> tuple[int, int]:
        return (TALL_W, TALL_H) if self.follows else (W, H)

    def wake(self) -> None:
        self.crowd.seen_at = None  # what chat said while it was off screen brings nobody
        self._empty_sent = False
        self._still = None  # the engine dropped the last picture while this was off screen: draw it again

    def sleep(self) -> None:
        self.crowd.clear()

    def _asked(self, now: float) -> None:
        while _ASKED:
            what, count = _ASKED.pop(0)
            if what == "clear":
                self.crowd.clear()
            elif what == "house":
                _HOUSE[0] = count
            elif what == "royale":
                walker_arena.open_royale(walker_arena.ARENA, count, now, self.settings,
                                         lambda line: _say(self.settings, line), house=True)
            elif what in ("teams", "cup"):
                walker_arena.open_game(walker_arena.ARENA, what, count, now, self.settings,
                                       lambda line: _say(self.settings, line))
            else:
                rnd = random.Random()
                for i in range(count):
                    self.crowd.come(f"test:{i}", f"Tester{i + 1}", now, self.settings, rnd)

    def _extension_picks(self, now: float) -> None:
        """Walkers viewers picked in the Twitch extension (it checked their Field Journal)."""
        carry_over()
        picks = extension_link.LINK.picks
        while picks:
            got = picks.pop(0)
            user, kind = str(got.get("user") or ""), find(str(got.get("num") or ""))
            key = phone_viewers.key_of(user)
            if not key or kind is None:
                continue
            glimmer = bool(got.get("glimmer"))
            name = str(got.get("name") or user)[:40]
            if needs_partner(key, self.settings):
                if got.get("starter"):  # the extension's Pick Your Starter card
                    if kind.num in partners.starters() and not glimmer:
                        partners.PARTNERS.choose_starter(key, name, kind.num, "phone" if got.get("from") == "phone" else "extension")
                    continue
                if partners.PARTNERS.partner(key) is None:
                    # a walker from the Field Journal is no way round picking a starter first (the helper's copy of
                    # it can be from before everyone started as new)
                    log.info("chat walkers: a walker picked in the extension waits for that viewer's starter")
                    continue
                if not partners.PARTNERS.owns(key, kind.num, glimmer):
                    partners.PARTNERS.give(key, name, kind.num, glimmer, journal_level(key, kind.num))
                partners.PARTNERS.switch(key, name, kind.num, glimmer)
                continue  # follow_partners moves the walker
            PICKS.set(key, name, kind.num, glimmer)
            w = self.crowd.walkers.get(key)
            if w is not None:
                w.num, w.glimmer = kind.num, glimmer
            log.info("chat walkers: a viewer picked a walker in the Twitch extension")

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = self._clock.at(time.monotonic(), self.canvas_fps)
        if self.follows:
            return self._follow(now)
        return self._lead(now, W, H)

    def _lead(self, now: float, width: int, height: int, squeeze: float = 1.0):
        """Read chat, walk the crowd (laid out 1920 wide) and draw it on a width x height picture."""
        quick = walker_arena.ARENA.busy() or any(w.state not in STILL_STATES + ("walk",) or growing(w, now)
                                                  for w in self.crowd.walkers.values())
        if self.crowd.last and (now - self.crowd.last) * self._clock.fps < frames_apart(quick, self._clock.fps) - 0.5:
            return None
        dt = min(0.25, now - self.crowd.last) if self.crowd.last else 0.0
        self.crowd.last = now
        settings = self.settings
        self._asked(now)
        self._extension_picks(now)
        self.crowd.follow_partners(settings, now)
        live = live_for_viewers() is not None
        if live and settings.get("starters", True):
            partners.takes_starters("chat_walkers")
        self.crowd.read_chat(settings, now, live)
        read_gifts(self.crowd, settings, now, live)
        if _ASK_SOON:
            say_asks(settings, now)
        self.crowd.keep_lurkers(settings, now, live)
        asked = _HOUSE[0]
        house = int(number(settings, "house_walkers", 0, 0, HOUSE_MOST)) if who_walks(settings) == "house" else 0
        self.crowd.keep_house(house if asked is None else asked, now, settings)
        self.crowd.house_royale(settings, now, live)
        settle_arena(self.crowd, settings, now)
        self.crowd.tidy(settings, now)
        walkers = list(self.crowd.walkers.values())
        _SHOWN[:] = [{"name": w.name, "critter": getattr(find(str(w.num)), "name", ""), "glimmer": w.glimmer}
                     for w in walkers]
        if not walkers:
            self.status = lurk_status(settings, live) or (
                "waiting for chat (while you're live)" if live else _off_air_words())
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(width, height)
        self._empty_sent = False
        self.status = lurk_status(settings, live) or f"{len(walkers)} walking"
        fight = arena(now)
        held = face_off(self.crowd, fight, settings, dt)
        lying = _lying(fight)
        for w in walkers:
            if w.key in held or w.key in lying:  # a duel's or round's fighters run up and face each other
                continue
            if fight.get("phase") == "fight" and w.state not in EMOTES:
                _watch(w, held, self.crowd, now)
            else:
                step(w, now, dt, W, others=walkers)
        still = _still_key(walkers, fight, now, settings)
        if still is not None and still == self._still:
            return None  # nothing on the hill moved: the last picture stays (no drawing, no upload)
        self._still = still
        return paint_walkers(walkers, settings, now, width, height, squeeze, fight)

    def _follow(self, now: float):
        """A vertical canvas's twin (tall_twin): its leader's walkers, along the bottom of a tall picture, their
        walk squeezed to its width. Reads no chat and steps nobody: the leader does. A twin whose leader isn't on
        any bloom (Chat Walkers added only to a vertical bloom: Dew, build 51) leads itself instead."""
        leader = _LEADERS.get(self.follows)
        if leader is None:
            return self._lead(now, TALL_W, TALL_H, TALL_W / W)
        if (now - self._drew_at) * self._clock.fps < frames_apart(True, self._clock.fps) - 0.5:
            return None
        stepped = leader.crowd.last
        if stepped == self._followed and now - stepped < LEADER_QUIET_S:
            return None  # the leader hasn't stepped its walkers since: the same picture again (Dew 12-26: the twin
            # drew 21 times a second while its leader walked at 20)
        self._followed = stepped
        self._drew_at = now
        walkers = list(leader.crowd.walkers.values())
        self.status = leader.status
        if not walkers:
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(TALL_W, TALL_H)
        self._empty_sent = False
        fight = arena(now)
        still = _still_key(walkers, fight, now, leader.settings)
        if still is not None and still == self._still:
            return None  # the leader's hill didn't move: the last picture stays
        self._still = still
        return paint_walkers(walkers, leader.settings, now, TALL_W, TALL_H, TALL_W / W, fight)


STILL_STATES = ("idle", "sleep")


def _pictured(w: Walker, now: float) -> tuple[str, int, float]:
    action, at, lift = pose(w, now)
    return action, int(at * critter_rig.BETWEEN + 0.001), lift


def _still_key(walkers: list, fight: dict, now: float, settings: dict[str, Any] | None = None) -> tuple | None:
    """When nobody on the hill goes anywhere (every walker sitting or asleep, no bubble, no duel or royale): what it
    looks like, so an unchanged hill isn't drawn again: only each breath and blink is (REST_HZ). None otherwise."""
    if fight.get("mode") or any(w.state not in STILL_STATES or (w.bubble and now < w.bubble_until)
                                or growing(w, now) for w in walkers):
        return None
    return tuple((w.key, w.name, w.level, w.num, w.glimmer, round(w.x), w.heading > 0, *_pictured(w, now))
                 for w in walkers) + \
        (critter_rig.MADE[0], crown_holder(now), repr(sorted((settings or {}).items())))  # a changed setting (size, names) draws again


_CROWN_HOLDER: list = [0.0, -1.0, ""]  # [next look (time.monotonic()), file time, holder key or name]
_CROWN_PICTURES: dict = {}


def crown_holder(now: float | None = None) -> str:
    """Who holds the Fan Crown now, as "twitch:<id>" (or "name:<lower name>"), read from Fan Crown's own file every
    few seconds (user 2026-12-08: the holder's walker wears a crown). "" when nobody holds it or it isn't added."""
    t = time.monotonic() if now is None else now
    if t < _CROWN_HOLDER[0]:
        return _CROWN_HOLDER[2]
    _CROWN_HOLDER[0] = t + 3.0
    path = community.account_file("fan_crown.json")  # (per Twitch account)
    try:
        stamp = path.stat().st_mtime if path is not None and path.exists() else 0.0
    except OSError:
        stamp = 0.0
    if stamp != _CROWN_HOLDER[1]:
        _CROWN_HOLDER[1] = stamp
        holder = community.load_json(path).get("holder") or {} if stamp else {}
        uid, name = str(holder.get("id") or ""), str(holder.get("name") or "")
        _CROWN_HOLDER[2] = f"twitch:{uid}" if uid else (f"name:{name.lower()}" if name else "")
    return _CROWN_HOLDER[2]


def wears_crown(w, holder: str) -> bool:
    return bool(holder) and (w.key == holder or holder == f"name:{w.name.lower()}")


def _crown_picture(side: int):
    """A small gold crown (three points, a band, three gems), drawn once per walker size."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

    cw = max(12, round(side * 0.42))
    if cw in _CROWN_PICTURES:
        return _CROWN_PICTURES[cw]
    ch = round(cw * 0.72)
    image = QImage(cw, ch, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    m = cw * 0.06
    w, h = cw - 2 * m, ch - 2 * m
    body = QPolygonF([QPointF(m, m + h), QPointF(m, m + h * 0.3), QPointF(m + w * 0.25, m + h * 0.6),
                      QPointF(m + w * 0.5, m), QPointF(m + w * 0.75, m + h * 0.6), QPointF(m + w, m + h * 0.3),
                      QPointF(m + w, m + h)])
    p.setPen(QPen(QColor("#6b4a12"), max(1.0, cw * 0.05)))
    p.setBrush(QColor("#f4cc63"))
    p.drawPolygon(body)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffe8a3"))
    p.drawRect(QRectF(m + w * 0.06, m + h * 0.74, w * 0.88, h * 0.1))
    for gx, colour in ((0.25, "#ff6b5b"), (0.5, "#5ec8f2"), (0.75, "#4fd88f")):
        p.setBrush(QColor(colour))
        p.drawEllipse(QPointF(m + w * gx, m + h * 0.62), cw * 0.06, cw * 0.06)
    p.end()
    _CROWN_PICTURES[cw] = image
    return image


_MISSED = [False]  # a critter's moves weren't painted yet when the last picture was drawn


_ART_NAMES: dict[int, str] = {}  # critter number: its art name (asked for every walker every frame)


def _strip(num: int, glimmer: bool, side: int, right: bool, action: str):
    """An action's frames, or None while they're still being painted (only the engine's own frames don't wait)."""
    name = _ART_NAMES.get(num)
    if name is None:
        kind = find(str(num))
        name = _ART_NAMES[num] = kind.name.lower() if kind else ""
    get = critter_rig.ready if drawn.wanted() else critter_rig.strip
    return get(name, glimmer, side, right, action)


_LAST_HALF = [0.0]  # the half width _put() last drew (0: a still picture or nothing yet)
_REACH: dict[tuple, float] = {}  # strip: how far its widest pose reaches either side of its feet


def _reach(made) -> float:
    """How far a strip's poses reach from its feet, the wider side (a lying seal reaches further than one standing),
    from its pictures' see-through edges: worked out once a strip."""
    key = (made.key, made.w, made.h, made.frames)
    got = _REACH.get(key)
    if got is None:
        got = float(made.half)
        try:
            image = made.image
            across = max(1, image.width() // made.w)
            bits = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes()).reshape(
                image.height(), image.bytesPerLine())[:, :image.width() * 4].reshape(image.height(), -1, 4)
            alpha = bits[:, :across * made.w, 3].reshape(image.height(), across, made.w).max(axis=(0, 1))
            seen = np.nonzero(alpha > 24)[0]
            if seen.size:
                got = max(got, made.ax - float(seen[0]), float(seen[-1]) + 1 - made.ax)
        except Exception:  # noqa: BLE001 (its body's half width, as before)
            pass
        if len(_REACH) > 512:
            _REACH.clear()
        _REACH[key] = got
    return got


def _put(d, num: int, glimmer: bool, side: int, right: bool, action: str, at: float, x: float, floor: float,
         lift: float = 0.0, thin: float = 1.0) -> tuple[float, float, float]:
    """Draw a critter doing something, its shadow under it. Where the top of its head is, and its height standing.
    at: how far through the action's poses; thin: how much of its width shows (turning round)."""
    made = _strip(num, glimmer, side, right, action)
    _LAST_HALF[0] = 0.0
    if made is None:
        _MISSED[0] = True  # (a sample painted now would keep a critter missing: sample_waiting)
    if made is None and action != "idle":  # its moves are still being painted (a moment): standing, meanwhile
        made, at = _strip(num, glimmer, side, right, "idle"), 0.0
    if made is None:
        kind = find(str(num))
        filmed = kind is not None and critter_models.info(kind.name.lower()) is not None
        still = None if filmed else PICTURES.sprite(num, glimmer, side, right)  # (a 3D one is never flat first)
        if still is not None:
            d.image(f"walker:{num}:{int(glimmer)}:{side}:{int(right)}", still, x - still.width() / 2,
                    floor - lift - still.height(), still.width(), still.height())
        return x, floor - lift - side, float(side)
    frame = made.at(at)
    _LAST_HALF[0] = _reach(made) * thin
    far = max(0.45, 1 - lift / (side * 1.6))  # smaller and fainter the higher it jumps
    wide, high = made.half * 2.1 * far, side * 0.11 * far
    d.save()
    d.opacity(0.30 * far)
    under = x + (made.heads[frame][0] * 0.55 if action == "ko" else 0.0)
    d.image("walker-shadow", drawn.disc((0, 0, 0, 255), 64), under - wide / 2, floor - high * 0.55, wide, high)
    d.restore()
    d.image(made.key, made.image, x - made.ax * thin, floor - lift - made.ay, made.w * thin, made.h, src=made.crop(frame))
    right_of, above = made.heads[frame]
    return x + right_of * thin, floor - lift - above, made.tall


def tall_grow(width: int, height: int) -> float:
    """How much bigger the walkers show on a width x height picture: a vertical canvas's grow as its cards do
    (scene.PORTRAIT_GROW; user 2026-12-25 "on vertical it seem the overlays are sized too small now"). The walkers
    are drawn at their usual size and the whole drawing scaled, so both canvases share one set of critter strips
    (Rosemary: drawn at 1.3x they need about 2.7 times the strip memory with both canvases on)."""
    from sprigcast.core.scene import PORTRAIT_GROW

    return PORTRAIT_GROW if height > width else 1.0


def paint_walkers(walkers: list, settings: dict[str, Any], now: float, width: int, height: int,
                  squeeze: float = 1.0, fight: dict | None = None):
    """The walkers as the engine takes them: a list it draws, or a picture (draw_walkers)."""
    d = draw_walkers(walkers, settings, now, width, height, squeeze, fight, tall_grow(width, height))
    return d if drawn.wanted() else d.picture()


def draw_walkers(walkers: list, settings: dict[str, Any], now: float, width: int, height: int,
                 squeeze: float = 1.0, fight: dict | None = None, grow: float = 1.0) -> drawn.Drawn:
    """The walkers on a width x height picture, along its bottom; squeeze maps their x (laid out 1920 wide).
    fight: arena() while a duel or Battle Royale runs: fighters box (walker_fight), hearts over them, the knocked
    out crumble into dust, points won or lost float up, and a banner says what's on."""
    side = int(SPRITE * number(settings, "size", 100, 40, 250) / 100)
    colours = (str(settings.get("text_color") or "#f2f7f3"), str(settings.get("card_color") or "#151c19e0"))
    d = drawn.Drawn(width, height)
    if grow != 1.0:  # everything drawn bigger by grow, laid out on the smaller picture it maps from
        d.scale(grow, grow)
        width, height, squeeze = int(width / grow), int(height / grow), squeeze / grow
    floor = height - FLOOR
    holder = crown_holder(now)
    fight = fight if fight and fight.get("mode") else None
    acts, knocked = _fight_moves(fight, walkers, now) if fight else ({}, {})
    spots: dict[str, tuple[float, float]] = {}  # key: (x, top of the name tag), for the points floaters
    dust = _dusting(d, fight, walkers, side) if fight else {}  # who's crumbling, and how far gone
    xs = _places(walkers, fight, squeeze)
    teams = (fight or {}).get("teams") or {}
    fighting = set((fight or {}).get("fighters") or ())
    for w in walkers:  # (Alder) a resting walker wider than when it walked (lying down) stays wholly on the picture
        if w.drawn_half > 0 and w.key not in fighting and width > w.drawn_half * 2:
            xs[w.key] = max(w.drawn_half, min(width - w.drawn_half, xs[w.key]))
    battle = {k: f for b in (fight or {}).get("bouts") or () for k, f in (b.get("fighters") or {}).items()}
    bout_of = {k: b for b in (fight or {}).get("bouts") or () for k in (b.get("fighters") or {})}
    fight_t = float((fight or {}).get("phase_s") or 0.0)
    up = [w for w in walkers if w.key not in knocked and acts.get(w.key, {}).get("do") != "ko"]
    rows = _name_rows(up, settings, side, colours, xs) if settings.get("names", True) else {}
    # the latest chatter on top, whoever is fighting in front, a finishing move before all of them
    for w in sorted(walkers, key=lambda v: (v.key in acts, acts.get(v.key, {}).get("glow", 0) > 0, v.seen)):
        x = xs[w.key]
        right = w.heading > 0
        if w.key in knocked:  # blown away: not back until it's over
            spots[w.key] = (x, floor - side)
            continue
        if w.key in dust:
            _paint_dust(d, w, side, x + (1 if right else -1) * acts[w.key]["dx"] * side, floor, dust[w.key])
            spots[w.key] = (x, floor - side)
            continue
        action, frame, lift = pose(w, now)
        lift *= side / SPRITE
        act = acts.get(w.key)
        if act is not None:
            action, frame, lift, thin = act["do"], act["frame"], act.get("lift", 0.0) * side, act.get("thin", 1.0)
            way = 1 if right else -1
            _paint_charge(d, act, side, x + way * act.get("dx", 0.0) * side, floor - lift, now)
            if act.get("trail"):
                _paint_trail(d, w, fight, act["reach"], side, right, x, floor, now)
            x += way * act.get("dx", 0.0) * side
            right = right != act.get("flip", False)
        else:
            right, thin = _turning(w, right, now)
        if act is None and growing(w, now) and w.key not in fighting:  # (user 2026-12-25) a partner growing into its next form: the evolution (a fighter goes where the arena puts it: it just changes)
            action = "idle"
            head_x, head_y, tall = _evolve(d, w, side, right, x, floor, now)
        else:
            head_x, head_y, tall = _put(d, w.num, w.glimmer, side, right, action, frame, x, floor, lift, thin)
            if _LAST_HALF[0] > 0:
                w.drawn_half, w.half = _LAST_HALF[0], _LAST_HALF[0] / (squeeze or 1.0)
        if act is not None and act.get("dizzy"):
            _dizzy(d, side, head_x, head_y, now)
        down = action == "ko"
        if action == "jump" and frame >= 6 and act is None:
            _puff(d, side, x, floor, (now - w.started) % EMOTE_S["jump"] / 0.28 - JUMP_AT[5] / 0.28)
        elif action == "sleep" and frame >= 2 and act is None:
            _snore(d, side, x + (side * 0.2 if right else -side * 0.2), floor - tall * 0.85, now)
        if wears_crown(w, holder) and not down:  # (user 2026-12-08) the Fan Crown holder's critter wears a crown
            crown = _crown_picture(side)
            d.image(f"walker-crown:{crown.width()}", crown, head_x - crown.width() / 2,
                    head_y - crown.height() * 0.55, crown.width(), crown.height())
        y = floor - lift - (side * 0.75 if down else tall + (side * 0.22 if action == "cheer" else 0.0))  # names keep still while their critters bob
        if act is not None and act["hearts"] is not None and not down:
            y -= _hearts(d, side, x, y, act["hearts"], act["of"])
        elif act is not None and act.get("hp") is not None and w.key in battle and not down:
            y -= _health(d, side, x, y, *act["hp"], battle[w.key]["types"],
                         walker_battle.effect_at(bout_of[w.key], w.key, fight_t))
        elif wears_crown(w, holder) and not down:
            y -= _crown_picture(side).height() * 0.55
        if settings.get("names", True) and not down:
            team = teams.get(w.key)  # a Team Battle: each side's names in its own colour
            shade = colours if team is None else (walker_arena.TEAMS[team][1], colours[1])
            words = w.tag(settings)
            if w.key in battle and act is not None:  # in a fight its level always shows (user 2026-12-25 plan)
                words = f"{w.name[:25]} Lv {battle[w.key]['level']}"
            tag = PICTURES.label(words, max(12, side // 5), False, shade)
            y -= tag.height() * (1 + rows.get(w.key, 0))  # a row up when a neighbour's is in the way
            tx = max(0.0, min(width - tag.width(), x - tag.width() / 2))  # (Alder 12-26: at the edge its name was cut)
            d.image(f"walker-name:{words}:{side}:{shade}", tag, tx, y, tag.width(), tag.height())
        if w.bubble and now < w.bubble_until:
            bubble = PICTURES.label(w.bubble, max(12, side // 5), True, colours)
            y -= bubble.height() + 4
            bx = max(0.0, min(width - bubble.width(), x - bubble.width() / 2))
            d.image(f"walker-bubble:{w.bubble}:{side}:{colours}", bubble, bx, y, bubble.width(), bubble.height())
        spots[w.key] = (x, y)
    if fight:
        _paint_fight(d, fight, walkers, xs, spots, side, floor, width)
    return d


_FACED: dict[str, tuple[bool, float]] = {}  # walker key: which way it faces, since when


def _turning(w: Walker, right: bool, now: float) -> tuple[bool, float]:
    """A walker that just turned goes round, not over in a blink: (which side shows, how much of its width)."""
    was = _FACED.get(w.key)
    if was is None or was[0] != right:
        if len(_FACED) > 200:
            _FACED.clear()
        was = _FACED[w.key] = (right, now if was is not None else -1.0)
    p = (now - was[1]) / TURN_S
    if not 0 <= p < 1:
        return right, 1.0
    return right if p >= 0.5 else not right, max(0.12, abs(math.cos(p * math.pi)))


def _places(walkers: list, fight: dict | None, squeeze: float) -> dict[str, float]:
    """Where each walker is drawn. On a narrower picture everyone is closer together, but a pair that's fighting
    keeps its arm's length."""
    xs = {w.key: w.x * squeeze for w in walkers}
    if squeeze != 1.0 and fight:
        at = {w.key: w.x for w in walkers}
        for a, b in fight.get("pairs") or ():
            if a in at and b in at and abs(at[a] - at[b]) < SPRITE * 8:
                middle = (at[a] + at[b]) / 2
                for key in (a, b):
                    xs[key] = middle * squeeze + at[key] - middle
    return xs


def _puff(d, side: int, x: float, floor: float, p: float) -> None:
    """Dust kicked up each side of a landing, p 0..1."""
    if not 0 <= p < 1:
        return
    puff = _poof_picture(side)
    size = side * (0.25 + 0.35 * p)
    d.save()
    d.opacity(0.9 * (1 - p))
    for way in (-1, 1):
        d.image(f"walker-poof:{side}", puff, x + way * side * (0.3 + 0.35 * p) - size / 2, floor - size * 0.62, size,
                size * 0.7)
    d.restore()


GROW_S = 4.2  # a partner's evolution, start to end
GROW_AT = (1.4, 2.5, 2.8)  # it glows to white until; its old and new shapes flicker until; the flash until; then the new form cheers


def _white(made):
    """A strip's frames as white shapes (the evolution's glow). A few are kept."""
    key = ("white", made.key)
    got = _FIGHT_PICTURES.get(key)
    if got is None:
        from PySide6.QtGui import QColor, QPainter

        whites = [k for k in _FIGHT_PICTURES if k[0] == "white"]
        if len(whites) >= 8:  # (an evolution uses three)
            for k in whites:
                del _FIGHT_PICTURES[k]
        got = made.image.copy()
        p = QPainter(got)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(got.rect(), QColor(255, 255, 255))
        p.end()
        _FIGHT_PICTURES[key] = got
    return got


def _shape(d, made, frame: int, x: float, floor: float, lift: float, k: float, seen: float) -> None:
    """A strip's frame as a white shape, k times its size about its feet."""
    if seen <= 0.0:
        return
    d.save()
    d.opacity(seen)
    d.image(f"white:{made.key}", _white(made), x - made.ax * k, floor - lift - made.ay * k, made.w * k, made.h * k,
            src=made.crop(frame))
    d.restore()


def _glints(d, side: int, x: float, y: float, r: float, turn: float, size: float, seen: float, n: int = 8) -> None:
    glow = _glint_picture(side)
    d.save()
    d.opacity(seen)
    for i in range(n):
        a = i / n * math.tau + turn
        d.image(f"walker-glint:{side}", glow, x + math.cos(a) * r - size / 2, y + math.sin(a) * r * 0.6 - size / 2,
                size, size)
    d.restore()


def _halo(d, key: str, picture, x: float, y: float, floor: float, k: float, seen: float) -> None:
    """A round light about (x, y), k times its size, flattened so it never reaches the picture's bottom edge."""
    wide = picture.width() * k
    high = min(wide, 2 * (floor + FLOOR - 4 - y))
    if seen <= 0.0 or high <= 0.0:
        return
    d.save()
    d.opacity(min(1.0, seen))
    d.image(key, picture, x - wide / 2, y - high / 2, wide, high)
    d.restore()


def _evolve(d, w: Walker, side: int, right: bool, x: float, floor: float, now: float) -> tuple[float, float, float]:
    """(user 2026-12-25 "need animation for evolution") A partner grows into its next form: it rises glowing to a
    white shape while lights gather in, the old and new shapes flicker faster and faster, a flash and a ring, and the
    new form comes out of the white cheering as the lights fly off. Every family and Glimmer: it is made of the two
    forms' own pictures. What _put gives back."""
    t = now - w.grew_at
    glows, flickers, flashes = GROW_AT
    old = _strip(w.grew_from, w.glimmer, side, right, "idle")
    new = _strip(w.num, w.glimmer, side, right, "idle")
    cheer = _strip(w.num, w.glimmer, side, right, "cheer")
    if old is None or new is None or not hasattr(old.image, "copy"):  # not painted yet, or flat stills: the sparkle
        head = _put(d, w.num, w.glimmer, side, right, "idle", 0.0, x, floor)
        _sparkle(d, side, x, floor, head[2], t / GROW_S)
        return head
    up = side * 0.10
    warm = _glow_picture(side, (255, 236, 170))
    middle = floor - up - max(old.tall, new.tall) * 0.5
    if t < glows:
        p = t / glows
        lift = up * (1 - (1 - p) ** 2)
        _halo(d, f"walker-warm:{side}", warm, x, middle, floor, 0.7 + 0.5 * p, 0.75 * p)
        head = _put(d, w.grew_from, w.glimmer, side, right, "idle", 0.0, x, floor, lift)
        _shape(d, old, 0, x, floor, lift, 1.0, min(1.0, p * p * (1.0 + 0.25 * math.sin(t * 20.0)) + max(0.0, p - 0.9) * 10))
        _glints(d, side, x, middle, side * (1.0 - 0.8 * p), t * 3.0, side * (0.10 + 0.10 * p), min(1.0, p * 2.5))
        return head
    if t < flashes:
        _halo(d, f"walker-warm:{side}", warm, x, middle, floor, 1.2 + 0.08 * math.sin(t * 24.0), 0.8)
        if t < flickers:
            q = (t - glows) / (flickers - glows)
            made = new if int(q * 3.0 + q * q * 10.0) % 2 else old  # the shape changes faster and faster
            _shape(d, made, 0, x, floor, up, 1.0 + 0.05 * math.sin(q * math.pi * 9.0), 1.0)
            _glints(d, side, x, middle, side * 0.2, t * 3.0 + q * 6.0, side * 0.20, 1.0 - q)
        else:
            _shape(d, new, 0, x, floor, up, 1.0 + 0.12 * (1 - (t - flickers) / (flashes - flickers)), 1.0)
        tall = new.tall
        head = (x, floor - up - tall, tall)
    else:
        r = (t - flashes) / (GROW_S - flashes)
        lift = up * max(0.0, 1 - r * 3.0)
        _halo(d, f"walker-warm:{side}", warm, x, middle, floor, 1.2 + 0.6 * r, 0.8 * (1 - r) ** 2)
        at = (t - flashes) * 12.0 % 8.0 if cheer is not None else 0.0
        head = _put(d, w.num, w.glimmer, side, right, "cheer" if cheer is not None else "idle", at, x, floor, lift)
        made = cheer if cheer is not None else new
        _shape(d, made, made.at(at), x, floor, lift, 1.0, 1 - r * 3.5)
        _glints(d, side, x, middle - side * 0.5 * r, side * (0.25 + 1.1 * (1 - (1 - r) ** 2)), 1.0 + r * 2.0,
                side * 0.20 * (1 - r * 0.6), (1 - r) ** 1.5, 10)
        head = (head[0], head[1], new.tall)
    since = t - flickers
    if 0.0 <= since < 0.45:  # the flash, and a ring racing out along the ground
        p = since / 0.45
        _halo(d, f"walker-flash:{side}", _glow_picture(side, (255, 255, 255)), x, middle, floor, 1.4 + 1.2 * p, (1 - p) ** 1.5)
        _halo(d, f"walker-spark:{side}", _spark_picture(side), x, middle, floor, 1.4 + 1.6 * p, 1 - p)
        ring = _ring_picture(side)
        wide = side * (0.6 + 3.0 * (1 - (1 - p) ** 2))
        high = min(wide * 0.26, 2 * (FLOOR - 7))  # (flatter as it widens: it stays on the ground, inside the picture)
        d.save()
        d.opacity(1 - p)
        d.image(f"walker-ring:{side}", ring, x - wide / 2, floor - high / 2, wide, high)
        d.restore()
    return head


def growing(w: Walker, now: float) -> bool:
    return 0.0 <= now - w.grew_at < GROW_S


def _sparkle(d, side: int, x: float, floor: float, tall: float, p: float) -> None:
    """A partner just grew: a warm glow behind it and six glints rising around it, p 0..1. One kept picture."""
    if not 0 <= p < 1:
        return
    glow = _glint_picture(side)
    d.save()
    d.opacity(0.85 * math.sin(math.pi * p))
    size = side * (0.9 + 0.5 * p)
    d.image(f"walker-glint:{side}", glow, x - size / 2, floor - tall / 2 - size / 2, size, size)
    for i in range(6):
        turn = i / 6 * math.tau + p * 2.0
        r = side * (0.30 + 0.25 * p)
        g = side * 0.18 * (1 - p * 0.5)
        gx, gy = x + math.cos(turn) * r, floor - tall * (0.15 + 0.9 * p) + math.sin(turn) * r * 0.35
        d.image(f"walker-glint:{side}", glow, gx - g / 2, gy - g / 2, g, g)
    d.restore()


def _glint_picture(side: int):
    """The growing sparkle: a soft golden disc fading to nothing."""
    key = ("glint", side)
    made = _FIGHT_PICTURES.get(key)
    if made is not None:
        return made
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

    n = max(16, int(side * 0.85))
    image = QImage(n, n, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    glow = QRadialGradient(n / 2, n / 2, n / 2)
    glow.setColorAt(0.0, QColor(255, 250, 220, 230))
    glow.setColorAt(0.25, QColor(255, 214, 110, 170))
    glow.setColorAt(1.0, QColor(255, 190, 60, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(0, 0, n, n)
    p.end()
    _FIGHT_PICTURES[key] = image
    return image


def _snore(d, side: int, x: float, y: float, now: float) -> None:
    """Three z's drifting up from a sleeper, a step with each breath's picture."""
    beat = int(now * REST_HZ)
    for i in range(3):
        p = (beat / 6 + i / 3) % 1.0
        size = max(11, int(side * (0.18 + 0.10 * p)))
        z = PICTURES.label("z", size, False, ("#dfeee6", "#00000000"))
        d.save()
        d.opacity(math.sin(math.pi * min(1.0, p + 0.12)))
        # (Maple, 24/7 Mac: by width, two sizes the same width took turns and were sent to the card again and again)
        d.image(f"walker-z:{size}", z, x + side * (0.12 + 0.30 * p) - z.width() / 2,
                y - side * 0.55 * p - z.height() / 2, z.width(), z.height())
        d.restore()


def _name_rows(walkers: list, settings: dict[str, Any], side: int, colours: tuple[str, str],
               xs: dict[str, float]) -> dict[str, int]:
    """(Dew, 0.6 test build 2: names overlapped when walkers bunched) which row each name tag goes in: 0 over its
    walker, or a row up (at most 2) when the tag beside it would cover it. Left to right, each takes the lowest free
    row."""
    size = max(12, side // 5)
    taken: list[list[float]] = [[], [], []]  # each row: the right ends of the tags in it
    rows: dict[str, int] = {}
    for w in sorted(walkers, key=lambda v: xs[v.key]):
        width = PICTURES.label(w.tag(settings or {}), size, False, colours).width()
        left = xs[w.key] - width / 2
        row = next((r for r in range(3) if not taken[r] or taken[r][-1] + 6 <= left), 2)
        taken[row].append(left + width)
        rows[w.key] = row
    return rows


RUN_SPEED = 620.0  # canvas pixels a second, running up to a fight
GAP = 0.62  # between two fighters, in walkers
WORDS = ("BONK!", "POW!", "BOP!", "WHAM!", "THWACK!", "BIFF!")


def face_off(crowd: Crowd, fight: dict, settings: dict[str, Any], dt: float | None = None) -> set[str]:
    """This round's pairs run to their places, spread along the middle of the hill, and face each other (dt None:
    they're there at once). Who's fighting, or standing ready to."""
    if not fight.get("mode"):
        return set()
    side = SPRITE * number(settings, "size", 100, 40, 250) / 100
    held: set[str] = set()
    pairs = [(crowd.walkers.get(a), crowd.walkers.get(b)) for a, b in fight.get("pairs") or ()]
    pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
    pairs.sort(key=lambda p: (p[0].x + p[1].x, p[0].key))
    room = min(W - side * 2, len(pairs) * side * 4.6)
    for i, (a, b) in enumerate(pairs):
        middle = W / 2 - room / 2 + room * (i + 0.5) / len(pairs)
        spot = _PLACES.setdefault((fight.get("round"), a.key, b.key), (middle, a.x <= b.x))
        middle, a_left = spot
        gap = side * (GAP + _half(a.num) + _half(b.num))  # an arm's length between them
        for w, left in ((a, a_left), (b, not a_left)):
            goal = middle - gap / 2 if left else middle + gap / 2
            go = abs(goal - w.x) if dt is None else max(RUN_SPEED, abs(goal - w.x) * 3) * dt
            if abs(goal - w.x) <= go:
                w.x, w.heading, w.state = goal, 1.0 if left else -1.0, "idle"
            else:
                w.heading = 1.0 if goal > w.x else -1.0
                w.x += go * w.heading
                w.state = "run"
        held |= {a.key, b.key}
    if len(_PLACES) > 64:
        _PLACES.clear()
    if pairs and fight.get("mode") != "cup":  # the odd ones out this round watch from beside the ring, not in the
        # middle of someone's fight (a Tournament's waiting walkers just watch, as everyone else does)
        waiting = [w for w in (crowd.walkers.get(k) for k in fight.get("fighters") or ()) if w and w.key not in held]
        each = {-1: 0, 1: 0}  # how many already wait on each side
        for w in sorted(waiting, key=lambda v: v.key):
            side_of = -1 if w.x < W / 2 else 1
            goal = min(W - side, max(side, W / 2 + side_of * (room / 2 + side * (0.9 + 0.8 * each[side_of]))))
            each[side_of] += 1
            go = abs(goal - w.x) if dt is None else max(RUN_SPEED, abs(goal - w.x) * 3) * dt
            if abs(goal - w.x) <= go:
                w.x, w.heading, w.state = goal, float(-side_of), "idle"
            else:
                w.heading, w.state = 1.0 if goal > w.x else -1.0, "run"
                w.x += go * w.heading
            held.add(w.key)
    if fight.get("phase") == "ask":  # a duel waiting for !accept: the challenger stands ready
        held |= set(fight.get("fighters") or ())
    return held


def _lying(fight: dict) -> set[str]:
    """Who stays right where they are until the duel or royale is over: the knocked out (gone, and
    back when it's over) and the winner cheering."""
    if not fight.get("mode"):
        return set()
    return set(fight.get("out") or ()) | ({fight["winner"]} if fight.get("winner") else set()) | \
        set(fight.get("winners") or ())


_PLACES: dict[tuple, tuple[float, bool]] = {}  # (round, a, b): where they meet, and whether a is on the left


def _half(num: int) -> float:
    kind = find(str(num))
    return critter_rig.half(kind.name.lower()) if kind else 0.45


def _watch(w: Walker, held: set[str], crowd: Crowd, now: float, rnd=random) -> None:
    """Everyone else stops, turns to the nearest fight, and hops now and then."""
    if held:
        near = min((crowd.walkers[k].x for k in held if k in crowd.walkers), key=lambda x: abs(x - w.x), default=w.x)
        w.heading = 1.0 if near >= w.x else -1.0
    if w.state == "walk":
        w.state, w.started = "idle", now
    w.until = now + 0.5
    if rnd.random() < 0.012:
        w.state, w.started, w.until = "jump", now, now + EMOTE_S["jump"]


def _sample_bout(a: Walker, b: Walker) -> dict:
    """The Preview's duel: a turn-by-turn fight, the same every time, a moment before its finishing move."""
    was = walker_battle.CRITTER_OF[0]
    walker_battle.CRITTER_OF[0] = {a.key: (a.num, 18), b.key: (b.num, 16)}.get
    try:
        rnd = random.Random(4)
        bout = walker_battle.new_bout(a.key, b.key, "duel", 1.0, 18)
        t = 0.0
        while not bout["loser"] and t < 300:
            walker_battle.step(bout, t, rnd)
            t += 0.5
    finally:
        walker_battle.CRITTER_OF[0] = was
    return bout


def _fight_moves(fight: dict, walkers: list, now: float) -> tuple[dict, set]:
    """({key: what each fighter is doing}, {who's knocked out}) for this frame."""
    acts: dict[str, dict[str, Any]] = {}
    t = float(fight.get("phase_s") or 0.0)
    running = {w.key for w in walkers if w.state == "run"}
    bounce = {"do": "guard", "frame": now * 8 % 4, "hearts": None, "of": 0}
    if fight.get("phase") == "fight":
        kinds = {w.key: w.num for w in walkers}
        for bout in fight.get("bouts") or ():
            reach = GAP + sum(_half(kinds[key]) for key in (bout["a"], bout["b"]) if key in kinds)
            for key in (bout["a"], bout["b"]):
                acts[key] = {**walker_fight.moves(key, bout, t, now, reach), "reach": reach}
                if key in running and t < bout["blows"][0][0] - 0.35:
                    acts[key].update(do="run", frame=now * 15 % 8)
        for key in fight.get("fighters") or ():  # the odd one out this round warms up
            acts.setdefault(key, {**bounce, "do": "run", "frame": now * 15 % 8} if key in running else bounce)
    elif fight.get("phase") == "ask":
        for key in (fight.get("fighters") or ())[:1]:
            acts[key] = bounce
    elif fight.get("phase") == "done" and fight.get("winner"):
        out = set(fight.get("out") or ())
        for key in {fight["winner"], *(k for k in fight.get("winners") or () if k not in out)}:
            acts[key] = {"do": "cheer", "frame": (now * 12 + len(key)) % 8, "hearts": None, "of": 0}
    return acts, set(fight.get("out") or ())


def _hearts(d, side: int, x: float, y: float, left: int, of: int) -> float:
    """A fighter's hearts over its head. How tall the row is."""
    size = max(12, int(side * 0.21))
    for i in range(of):
        heart = _heart_picture(size, i < left)
        d.image(f"walker-heart:{size}:{int(i < left)}", heart, x + (i - of / 2) * size * 1.1, y - size, size, size)
    return size * 1.15


def _health(d, side: int, x: float, y: float, hp: int, most: int, kinds: str, effect: str = "") -> float:
    """A fighter's Health bar over its head, its type badges at the left end (user 2026-12-25 battle plan: "name,
    level, type icons and a health bar") and its status effect's badge at the right (user 2026-12-26). Plain fills
    and kept badges: no picture is made per frame. How tall the row is."""
    wide, tall = max(40.0, side * 0.95), max(5.0, side * 0.075)
    share = max(0.0, min(1.0, hp / max(1, most)))
    colour = (79, 216, 143, 255) if share > 0.5 else (244, 204, 99, 255) if share > 0.2 else (255, 107, 91, 255)
    badge = max(12, int(tall * 2.6))
    kinds_ = critter_types.types_of(kinds)
    left = x - (wide + (badge + 2) * len(kinds_)) / 2 + (badge + 2) * len(kinds_)
    top = y - tall - badge * 0.3
    d.fill((12, 18, 15, 225), left - 2, top - 2, wide + 4, tall + 4)
    d.fill(colour, left, top, wide * share, tall)
    for i, kind in enumerate(kinds_):
        icon = _type_picture(kind, badge)
        d.image(f"walker-type:{kind}:{badge}", icon, left - (badge + 2) * (len(kinds_) - i), top + tall / 2 - badge / 2,
                badge, badge)
    got = critter_move_fx.badge_picture(effect, badge) if effect else None
    if got is not None:
        key, picture = got
        d.image(key, picture, left + wide + 4, top + tall / 2 - picture.height() / 2, picture.width(), picture.height())
    return badge * 1.05 + 2


def _type_picture(kind: str, size: int):
    """A type's round badge (critter_types.icon, an SVG), drawn once a size."""
    key = ("type", kind, size)
    made = _FIGHT_PICTURES.get(key)
    if made is None:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer

        made = QImage(size, size, QImage.Format.Format_RGBA8888_Premultiplied)
        made.fill(Qt.GlobalColor.transparent)
        p = QPainter(made)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            QSvgRenderer(str(critter_types.icon(kind))).render(p, QRectF(0, 0, size, size))
        except Exception:  # noqa: BLE001 (no icon: a dot in the type's colour)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(critter_types.COLORS.get(kind, "#9aa59f")))
            p.drawEllipse(QRectF(0, 0, size, size))
        p.end()
        _FIGHT_PICTURES[key] = made
    return made


def _move_colour(move: str) -> str:
    kind = (critter_battle.moves().get(move) or {}).get("type", "Plain")
    return critter_types.COLORS.get(kind, "#f2f7f3")


def _moves_picture(rows: tuple, size: int):
    """The moves to pick from while a duel or a Tournament match waits for them: a row a fighter, "Fern  1 Scratch
    2 Leaf Swipe ...", each move in its type's colour, and a tick once it's picked. rows: ((name, (moves), picked))."""
    key = ("moves", rows, size)
    made = _FIGHT_PICTURES.get(key)
    if made is not None:
        return made
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen

    font = QFont()
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.Bold)
    metrics = QFontMetricsF(font)
    gap, pad, line = size * 0.9, size * 0.8, size * 1.7
    parts = []
    for name, known, picked in rows:
        row = [(name + (" \u2713" if picked else ""), "#f2f7f3")]
        row += [(f"{i} {m}", _move_colour(m)) for i, m in enumerate(known, 1)]
        parts.append(row)
    wide = max(sum(metrics.horizontalAdvance(t) for t, _ in row) + gap * (len(row) - 1) for row in parts)
    image = QImage(int(wide + pad * 2), int(line * len(parts) + pad), QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
    p.setBrush(QColor(18, 26, 22, 225))
    p.drawRoundedRect(QRectF(1, 1, image.width() - 2, image.height() - 2), size * 0.6, size * 0.6)
    p.setFont(font)
    for r, row in enumerate(parts):
        x = pad
        for text, colour in row:
            tw = metrics.horizontalAdvance(text)
            p.setPen(QColor(colour))
            p.drawText(QRectF(x, pad / 2 + line * r, tw + 2, line), Qt.AlignmentFlag.AlignVCenter, text)
            x += tw + gap
    p.end()
    if len(_FIGHT_PICTURES) > 60:
        _FIGHT_PICTURES.clear()
    _FIGHT_PICTURES[key] = image
    return image


def _word_picture(text: str, size: int, fill: str = "#ffd84a"):
    """A comic word for a blow: thick, tilted, gold (or a move's type colour) with a dark edge."""
    key = ("word", text, size, fill)
    made = _FIGHT_PICTURES.get(key)
    if made is None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import (
            QColor,
            QFont,
            QFontMetricsF,
            QImage,
            QPainter,
            QPainterPath,
            QPen,
        )

        font = QFont()
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.Black)
        wide = QFontMetricsF(font).horizontalAdvance(text)
        pad = size * 0.35
        made = QImage(int(wide + pad * 2), int(size * 1.7), QImage.Format.Format_RGBA8888_Premultiplied)
        made.fill(Qt.GlobalColor.transparent)
        shape = QPainterPath()
        shape.addText(pad, size * 1.2, font, text)
        p = QPainter(made)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.strokePath(shape, QPen(QColor("#3a1a08"), size * 0.32, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                 Qt.PenJoinStyle.RoundJoin))
        p.fillPath(shape, QColor(fill))
        p.end()
        if len(_FIGHT_PICTURES) > 90:  # (each hit's number is its own word)
            for k in [k for k in _FIGHT_PICTURES if k[0] == "word"]:
                del _FIGHT_PICTURES[k]
        _FIGHT_PICTURES[key] = made
    return made


def _heart_picture(size: int, full: bool):
    key = ("heart", size, full)
    made = _FIGHT_PICTURES.get(key)
    if made is None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

        made = QImage(size, size, QImage.Format.Format_RGBA8888_Premultiplied)
        made.fill(Qt.GlobalColor.transparent)
        p = QPainter(made)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 24, size / 24)
        heart = QPainterPath()
        heart.moveTo(12, 21)
        heart.cubicTo(-3, 11, 3, 2, 8, 3)
        heart.cubicTo(10, 3.4, 11.4, 5, 12, 6.6)
        heart.cubicTo(12.6, 5, 14, 3.4, 16, 3)
        heart.cubicTo(21, 2, 27, 11, 12, 21)
        p.setPen(QPen(QColor("#2a1014"), 2.6))
        p.setBrush(QColor("#ff5a67" if full else "#4a3c40"))
        p.drawPath(heart)
        p.end()
        _FIGHT_PICTURES[key] = made
    return made


def _paint_fight(d, fight: dict, walkers: list, xs: dict, spots: dict, side: int, floor: float, width: int) -> None:
    """The flash, word and dust of each blow, the winner's confetti, the points
    floaters and the banner."""
    from sprigcast import walker_arena

    t = float(fight.get("phase_s") or 0.0)
    where = {w.key: w for w in walkers}
    if fight.get("phase") == "fight":
        for bout in fight.get("bouts") or ():
            a, b = where.get(bout["a"]), where.get(bout["b"])
            if a is not None and b is not None:
                _paint_blows(d, bout, a, b, xs, t, side, floor, len(fight["bouts"]) <= 2)
    elif fight.get("phase") == "done" and fight.get("winner") in where:
        _confetti(d, xs[fight["winner"]], floor, side, t, fight["winner"])
    word = _points_word()
    for change in fight.get("changes") or ():
        key, amount, age = change["key"], int(change["amount"]), float(change["age_s"])
        if key not in spots or not amount or age >= walker_arena.CHANGE_S:
            continue
        sign = "+" if amount > 0 else "\u2212"  # a real minus sign, as the mockup
        text = f"{sign}{abs(amount)} {word}"
        colour = "#4fd88f" if amount > 0 else "#ff6b5b"
        label = PICTURES.label(text, max(14, side // 4), False, (colour, "#00000000"))
        rise = min(1.0, age / walker_arena.CHANGE_S)
        x, y = spots[key]
        d.save()
        d.opacity(1.0 if rise < 0.7 else (1 - rise) / 0.3)
        d.image(f"walker-points:{text}:{colour}:{side}", label, x - label.width() / 2,
                y - label.height() - 6 - rise * side * 0.6, label.width(), label.height())
        d.restore()
    words = _banner_words(fight, word)
    bouts = [b for b in fight.get("bouts") or () if "fighters" in b] if fight.get("phase") == "fight" else []
    picking = walker_battle.waiting(bouts[0], t) if bouts else 0.0
    if picking > 0 and any(not f["auto"] for b in bouts for f in b["fighters"].values()):
        words = (*words[:3], f"Turn {bouts[0]['turn'] + 1} · Pick a move · {int(math.ceil(picking))} s")
    banner = _banner_picture(*words, max(14, side // 5))
    top = max(8.0, floor - side * 2.75 - banner.height())  # over the names, still while they leap about
    d.image(f"walker-banner:{'|'.join(words)}:{side}", banner, (width - banner.width()) / 2, top, banner.width(),
            banner.height())
    if picking > 0 and len(bouts) == 1:  # a duel or a Tournament match: the moves to pick from, over the banner
        bout = bouts[0]
        names = fight.get("names") or {}
        rows = tuple((names.get(k, "")[:20], tuple(bout["fighters"][k]["moves"]), k in bout["picks"])
                     for k in (bout["a"], bout["b"]) if not bout["fighters"][k]["auto"])
        if rows:
            panel = _moves_picture(rows, max(11, side // 6))
            d.image(f"walker-moves:{rows}:{side}", panel, (width - panel.width()) / 2,
                    max(2.0, top - panel.height() - 6), panel.width(), panel.height())
    if fight.get("mode") == "cup" and fight.get("phase") == "next":  # between matches: the bracket, over the banner
        tag, bracket = _bracket_picture(fight, max(12, side // 6))
        y = max(4.0, top - bracket.height() - 8)
        d.image(tag, bracket, (width - bracket.width()) / 2, y, bracket.width(),
                bracket.height())


def _paint_blows(d, bout: dict, a: Walker, b: Walker, xs: dict, t: float, side: int, floor: float,
                 big: bool = True) -> None:
    """big: few enough fights at once for the words to have room."""
    last = bout["blows"][-1][0]
    battle = "fighters" in bout
    for i, (at, who, how, *more) in enumerate(bout["blows"][:-1] if not battle or bout["loser"] else bout["blows"]):
        age = t - at
        if how == "status":  # an effect: landed, its harm, shaken off, or a lost turn (walker_battle)
            if -0.05 <= age < 0.9 and at < walker_battle.FAR:
                on = a if who == a.key else b
                _shout(d, str(more[2]), max(13, int(side * 0.24)), xs[on.key], floor - side * 2.45 - age * side * 0.3,
                       0.0, age, 0.9, "#ff8a7a" if more[1] else
                       critter_types.COLORS.get(critter_move_fx.EFFECT_SHADES.get(more[0], ""), "#c9d1cc"))
            continue
        if battle and big and more and more[0] and at < walker_battle.FAR:
            _paint_move(d, more[0], how, t - at, a if who == a.key else b, b if who == a.key else a, xs, side, floor)
        if battle and big and more and more[0] and -0.35 <= age < 0.75:  # the move's name, in its type's colour, over its user
            user = a if who == a.key else b
            _shout(d, f"{more[0]}!", max(13, int(side * 0.22)), xs[user.key], floor - side * 2.25, 0.0, age + 0.35,
                   1.1, _move_colour(more[0]))
        if not 0 <= age < (0.9 if battle else 0.55) or at >= walker_battle.FAR:
            continue
        hitter, other = (a, b) if who == a.key else (b, a)
        way = 1 if other.x > hitter.x else -1
        x = xs[other.key] - way * side * _half(other.num) * 0.8
        if how == "help":  # a guard, a boost, a heal: its word over the one it changed
            note = str(more[2]) if len(more) > 2 else ""
            on = other if note == "Guard down!" else hitter
            _shout(d, note, max(13, int(side * 0.24)), xs[on.key], floor - side * 1.85 - age * side * 0.3, 0.0, age, 0.9,
                   "#4fd88f" if note.startswith("+") else _move_colour(more[0]) if note != "No effect" else "#c9d1cc")
            continue
        if how == "hit" and age < 0.22 and not (battle and big and more and more[0]):  # (a battle's move draws its own)
            _burst(d, f"walker-spark:{side}", _spark_picture(side), x, floor - side * 0.5, 0.8 + 2.2 * age, 1 - age / 0.24)
            if battle and more:  # the move's type colour on the hit
                kind = (critter_battle.moves().get(more[0]) or {}).get("type", "Plain")
                rgb = tuple(int(critter_types.COLORS.get(kind, "#ffffff")[j:j + 2], 16) for j in (1, 3, 5))
                _burst(d, f"walker-glow:{side}:{rgb}", _glow_picture(side, rgb), x, floor - side * 0.5,
                       0.7 + 1.4 * age, 0.8 * (1 - age / 0.22))
        if battle and how == "hit" and len(more) > 2:  # how much it took, and whether the type made it count
            times = float(more[2] or 1.0)
            text = f"-{more[1]}" + (" Super!" if times > 1 else " Weak..." if times < 1 else "")
            if len(more) > 3 and more[3]:  # a lucky hit
                _shout(d, "Lucky hit!", max(12, int(side * 0.2)), xs[other.key], floor - side * 2.2 - age * side * 0.35,
                       0.0, age, 0.9, "#b99cff")
        else:
            text = "MISS!" if how == "miss" else WORDS[(i * 5 + len(a.name) + len(b.name)) % len(WORDS)]
        high = 1.85 if battle else 0.95  # (a battle's words go over the Health bars, not on them)
        _shout(d, text, max(14, int(side * 0.28)), xs[other.key] if battle else x,
               floor - side * high - age * side * 0.35, -9 * way, age, 0.9 if battle else 0.55)
    if battle and not bout["loser"]:
        return
    loser, winner = (a, b) if bout["loser"] == a.key else (b, a)
    way = 1 if loser.x > winner.x else -1
    age = t - last
    if -walker_fight.CHARGE_S + 0.1 <= age < -0.25 and big:  # everyone sees it coming
        _shout(d, "FINAL BLOW!", max(14, int(side * 0.26)), xs[winner.key] - way * side * 0.3, floor - side * 1.95, -6 * way,
               age + walker_fight.CHARGE_S - 0.1, walker_fight.CHARGE_S - 0.35)
    if age < 0:
        return
    x = xs[loser.key] - way * side * _half(loser.num) * 0.5
    if age < 0.30:  # a white flash, a great star, a ring racing out along the ground
        p = age / 0.30
        flash = _glow_picture(side, (255, 255, 255))
        _burst(d, f"walker-flash:{side}", flash, x, floor - side * 0.5, 1.5 + 0.8 * p, (1 - p) ** 1.5)
        _burst(d, f"walker-spark:{side}", _spark_picture(side), x, floor - side * 0.5, 2.2 + 2.4 * p, 1 - p)
    if age < 0.50:
        p = 1 - (1 - age / 0.50) ** 2
        ring = _ring_picture(side)
        wide = side * (0.6 + 3.2 * p)
        d.save()
        d.opacity(1 - p)
        d.image(f"walker-ring:{side}", ring, x - wide / 2, floor - wide * 0.13, wide, wide * 0.26)
        d.restore()
        _puff(d, int(side * 1.5), x, floor, age / 0.50)
    if age < 1.3:
        _shout(d, "K.O.!", max(18, int(side * (0.62 if big else 0.40))), x, floor - side * (1.75 + 0.12 * min(1.0, age)), -8 * way, age, 1.3)
    landed = age - walker_fight.FALL_S * 0.86
    if landed > 0:
        back = walker_fight.moves(loser.key, bout, t, 0.0)["dx"]
        _puff(d, side, xs[loser.key] - way * side * (back - 0.45), floor, landed / 0.4)


def _paint_move(d, move: str, how: str, since: float, user: Walker, foe: Walker, xs: dict, side: int,
                floor: float) -> None:
    """A battle move's own animation (Hickory's critter_move_fx, user 2026-12-26 "animate the different moves to show
    the difference"), timed so a strike reaches the foe as its blow lands; `since` is from that moment. Kept small
    pictures, one every STEP_S, so only what moved is drawn again."""
    if how == "help":
        start = since + 0.1
        dx = 0.0
    else:
        start = since + critter_move_fx.lands(move)
        dx = xs[foe.key] - xs[user.key]
    if not 0 <= start < critter_move_fx.length(move):
        return
    got = critter_move_fx.picture(move, int(start / critter_move_fx.STEP_S), side * 0.8, dx, 0.0)
    if got is not None:
        key, picture, x, y = got
        d.image(key, picture, xs[user.key] + x, floor - side * 0.5 + y, picture.width(), picture.height())


def _burst(d, key: str, picture, x: float, y: float, k: float, seen: float) -> None:
    d.save()
    d.opacity(max(0.0, seen))
    d.image(key, picture, x - picture.width() * k / 2, y - picture.height() * k / 2, picture.width() * k,
            picture.height() * k)
    d.restore()


def _shout(d, text: str, size: int, x: float, y: float, tilt: float, age: float, lasts: float,
           fill: str = "#ffd84a") -> None:
    """A comic word that pops up, stays, and fades."""
    word = _word_picture(text, size, fill)
    k = 0.5 + 0.5 * min(1.0, age / 0.1) + 0.18 * max(0.0, 1 - abs(age - 0.12) / 0.07)
    d.save()
    d.opacity(min(1.0, max(0.0, (lasts - age) / 0.18)))
    d.translate(x, y)
    d.rotate(tilt)
    d.image(f"walker-word:{text}:{size}:{fill}", word, -word.width() * k / 2, -word.height() * k / 2, word.width() * k,
            word.height() * k)
    d.restore()


def _dusting(d, fight: dict, walkers: list, side: int) -> dict[str, float]:
    """{who's crumbling into dust: how far gone, 0..1}. The dust is made while they still fight, so it's there in time."""
    out: dict[str, float] = {}
    if fight.get("phase") != "fight":
        return out
    t = float(fight.get("phase_s") or 0.0)
    where = {w.key: w for w in walkers}
    for bout in fight.get("bouts") or ():
        w = where.get(bout["loser"])
        gone = walker_fight.dust_at(bout, t)
        if gone is not None:
            out[bout["loser"]] = gone
        elif w is not None and t > bout["blows"][-1][0] - 2 * walker_fight.CHARGE_S and w.state != "run":
            _strip(w.num, w.glimmer, side, w.heading > 0, "dust")
    return out


def _paint_dust(d, w: Walker, side: int, x: float, floor: float, gone: float) -> None:
    made = _strip(w.num, w.glimmer, side, w.heading > 0, "dust")
    if made is None or gone >= 1:
        return
    d.image(made.key, made.image, x - made.ax * made.grow, floor - made.ay * made.grow, made.w * made.grow,
            made.h * made.grow, src=made.crop(min(made.frames - 1, int(gone * made.frames))))


def _paint_charge(d, act: dict, side: int, x: float, foot: float, now: float) -> None:
    """The winner gathering itself: a golden glow that beats, and sparks rising into it."""
    glow = act.get("glow", 0.0)
    if glow <= 0:
        return
    beat = 1 + 0.10 * math.sin(now * 26)
    _burst(d, f"walker-aura:{side}", _glow_picture(side, (255, 200, 60)), x, foot - side * 0.5, (1.0 + 0.45 * glow) * beat,
           0.95 * glow)
    if act["do"] != "jump" or act.get("lift"):
        return
    size = max(3, side * 0.075)
    for i in range(9):
        p = (now * 1.9 + i * 0.37) % 1.0
        turn = i * 2.4
        d.save()
        d.opacity(glow * math.sin(math.pi * p))
        d.image("walker-ember", drawn.disc((255, 236, 150, 255), 16), x + math.cos(turn) * side * (0.85 - 0.45 * p) - size / 2,
                foot - side * (0.05 + 1.25 * p) - size / 2, size, size)
        d.restore()


def _paint_trail(d, w: Walker, fight: dict, reach: float, side: int, right: bool, x: float, floor: float, now: float) -> None:
    """Fading pictures of where a finishing move just was."""
    bout = next((b for b in fight.get("bouts") or () if w.key in (b["a"], b["b"])), None)
    if bout is None:
        return
    t, way = float(fight.get("phase_s") or 0.0), 1 if right else -1
    for i in (3, 2, 1):
        was = walker_fight.moves(w.key, bout, t - 0.035 * i, now - 0.035 * i, reach)
        if not was["trail"]:
            continue
        made = _strip(w.num, w.glimmer, side, right != was["flip"], was["do"])
        if made is None:
            continue
        d.save()
        d.opacity(0.42 - 0.11 * i)
        d.image(made.key, made.image, x + way * was["dx"] * side - made.ax * was["thin"],
                floor - was["lift"] * side - made.ay, made.w * was["thin"], made.h, src=made.crop(made.at(was["frame"])))
        d.restore()


def _dizzy(d, side: int, x: float, y: float, now: float) -> None:
    """Three stars going round a head that's had enough."""
    star = _spark_picture(side)
    n = star.width() * 0.42
    for i in range(3):
        turn = now * 5 + i * math.tau / 3
        d.image(f"walker-spark:{side}", star, x + math.cos(turn) * side * 0.30 - n / 2,
                y + math.sin(turn) * side * 0.09 - n / 2, n, n)


CONFETTI = ((255, 90, 103, 255), (255, 216, 74, 255), (79, 216, 143, 255), (110, 197, 255, 255), (200, 140, 255, 255))


def _confetti(d, x: float, floor: float, side: int, t: float, seed: str) -> None:
    """Three bursts of paper over the winner."""
    rnd = random.Random(seed)
    for i in range(42):
        age = t - (i % 3) * 0.9
        out, up, spin, late = rnd.uniform(-1.6, 1.6), rnd.uniform(2.2, 4.4), rnd.uniform(-400, 400), rnd.uniform(0, 0.15)
        age -= late
        if not 0 < age < 2.6:
            continue
        y = floor - side * (0.9 + up * age - 1.9 * age * age if age < 0.9 else
                            0.9 + up * 0.9 - 1.9 * 0.81 - 1.1 * (age - 0.9))  # up, over, then it flutters down
        if y > floor:
            continue
        size = side * 0.09
        d.save()
        d.opacity(min(1.0, (2.6 - age) / 0.5))
        d.translate(x + out * side * min(age, 1.1) + math.sin(age * 5 + i) * side * 0.08, y)
        d.rotate(spin * age)
        d.fill(CONFETTI[i % len(CONFETTI)], -size / 2, -size / 4, size, size / 2)
        d.restore()


def _points_word() -> str:
    from sprigcast import walker_arena

    return walker_arena._points_word() if walker_arena._bank() is not None else ""


def _banner_words(fight: dict, word: str) -> tuple[str, str, str, str]:
    """(title, accent, middle words, tail) as the mockup's banner: DUEL  Fern vs Hoot · 50 Leaves."""
    names = fight.get("names") or {}
    stake, pot = int(fight.get("stake") or 0), int(fight.get("pot") or 0)
    if fight.get("mode") == "duel":
        a, b = (list(fight.get("fighters") or []) + ["", ""])[:2]
        if fight.get("phase") == "done" and fight.get("winner"):
            return "Duel", "#ff8a5c", f"{names.get(fight['winner'], '')} wins", f"{stake} {word}" if stake and word else ""
        middle = f"{names.get(a, '')} vs {names.get(b, '')}"
        tail = "Type !accept" if fight.get("phase") == "ask" else ""
        return "Duel", "#ff8a5c", middle, " · ".join(x for x in (tail, f"{stake} {word}" if stake and word else "") if x)
    fighters, out = fight.get("fighters") or [], fight.get("out") or []
    if fight.get("mode") == "teams":
        return _team_words(fight, word)
    if fight.get("mode") == "cup":
        return _cup_words(fight, word)
    fallen = 0  # this round's knocked out, counted as they drop
    if fight.get("phase") == "fight":
        fallen = sum(1 for b in fight.get("bouts") or () if float(fight.get("phase_s") or 0.0) >= b["blows"][-1][0])
    if fight.get("phase") == "join":
        secs = int(math.ceil(float(fight.get("left_s") or 0)))
        return "Battle Royale", "#f4cc63", f"{len(fighters)} joined", f"Type !join · {secs} s"
    if fight.get("phase") == "done" and fight.get("winner"):
        return "Battle Royale", "#f4cc63", f"{names.get(fight['winner'], '')} wins", f"Pot {pot} {word}" if pot and word else ""
    return ("Battle Royale", "#f4cc63", f"{len(fighters) - fallen} of {len(fighters) + len(out)} left",
            f"Pot {pot} {word}" if pot and word else "")


def _team_words(fight: dict, word: str) -> tuple[str, str, str, str]:
    """TEAM BATTLE  Acorn 3 vs Dew 2 · Pot 40 Leaves (each side in the banner's middle, standing now)."""
    teams, pot = fight.get("teams") or {}, int(fight.get("pot") or 0)
    (a, _ac), (b, _bc) = walker_arena.TEAMS
    tail = f"Pot {pot} {word}" if pot and word else ""
    if fight.get("phase") == "join":
        secs = int(math.ceil(float(fight.get("left_s") or 0)))
        joined = [sum(1 for t in teams.values() if t == i) for i in range(2)]
        return "Team Battle", "#f4cc63", f"{a} {joined[0]} vs {b} {joined[1]}", f"Type !join · {secs} s"
    if fight.get("phase") == "done":
        won = next((teams.get(k) for k in fight.get("winners") or () if k in teams), 0)
        return "Team Battle", walker_arena.TEAMS[won][1], f"Team {walker_arena.TEAMS[won][0]} wins", tail
    t = float(fight.get("phase_s") or 0.0)
    gone = {bt["loser"] for bt in fight.get("bouts") or () if fight.get("phase") == "fight" and t >= bt["blows"][-1][0]}
    left = [sum(1 for k in fight.get("fighters") or () if teams.get(k) == i and k not in gone) for i in range(2)]
    return "Team Battle", "#f4cc63", f"{a} {left[0]} vs {b} {left[1]}", tail


def _cup_words(fight: dict, word: str) -> tuple[str, str, str, str]:
    """TOURNAMENT  Semi-final · Fern vs Hoot, or who's in while it takes walkers."""
    names, pot = fight.get("names") or {}, int(fight.get("pot") or 0)
    tail = f"Pot {pot} {word}" if pot and word else ""
    if fight.get("phase") == "join":
        secs = int(math.ceil(float(fight.get("left_s") or 0)))
        return "Tournament", "#b99cff", f"{len(fight.get('fighters') or [])} of {walker_arena.CUP_MOST} in", \
            f"Type !join · {secs} s"
    if fight.get("phase") == "done" and fight.get("winner"):
        return "Tournament", "#b99cff", f"{names.get(fight['winner'], '')} wins", tail
    stage = _cup_stage(len((fight.get("bracket") or [[]])[-1]))
    pairs = fight.get("pairs") or []
    if pairs:
        a, b = pairs[0]
        return "Tournament", "#b99cff", f"{stage} · {names.get(a, '')} vs {names.get(b, '')}", tail
    nxt = _cup_next(fight)
    if len(nxt) == 2:
        return "Tournament", "#b99cff", f"{stage} · Next: {names.get(nxt[0], '')} vs {names.get(nxt[1], '')}", tail
    return "Tournament", "#b99cff", stage, tail


def _cup_stage(walkers: int) -> str:
    return {2: "Final", 3: "Semi-final", 4: "Semi-final"}.get(walkers, "Quarter-final" if walkers <= 8 else "Round of 16")


def _cup_next(fight: dict) -> list[str]:
    """The two walkers of the Tournament's next match (between matches), else []."""
    rounds = fight.get("bracket") or []
    if not rounds:
        return []
    walkers, i = rounds[-1], int(fight.get("match") or 0) * 2
    return list(walkers[i:i + 2]) if i + 1 < len(walkers) else []


def _bracket_picture(fight: dict, size: int):
    """The Tournament's bracket, shown between matches: a column a round (the ones still to come as empty slots),
    lines joining each match to the slot its winner takes, the next match edged in the cup's colour, the knocked
    out dim. Painted once a match (kept), so it costs one picture. (tag, picture)"""
    names, out = fight.get("names") or {}, set(fight.get("out") or ())
    rounds = [list(r) for r in fight.get("bracket") or []]
    if rounds and fight.get("ahead"):
        rounds.append(list(fight["ahead"]))
    first = rounds[0] if rounds else []
    slots = [len(first)]
    while slots[-1] > 1:
        slots.append((slots[-1] + 1) // 2)
    nxt = set(_cup_next(fight))
    key = ("bracket", size, tuple(tuple(r) for r in rounds), tuple(sorted(out)), tuple(sorted(nxt)),
           tuple(names.get(k, "") for k in first))
    tag = f"walker-bracket:{abs(hash(key))}"
    made = _FIGHT_PICTURES.get(key)
    if made is not None:
        return tag, made
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen

    font = QFont()
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.Bold)
    metrics = QFontMetricsF(font)
    pill_w = min(size * 8.0, max((metrics.horizontalAdvance(names.get(k, "")[:12]) for k in first), default=size)
                 + size * 1.2)
    pill_h, gap, pad = size * 1.5, size * 1.6, size * 0.8
    cols = len(slots)
    w = int(pad * 2 + cols * pill_w + (cols - 1) * gap)
    h = int(pad * 2 + max(1, slots[0]) * pill_h * 1.2)
    image = QImage(w, h, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    accent = QColor("#b99cff")
    p.setPen(QPen(accent, max(1.5, size / 10)))
    p.setBrush(QColor(18, 26, 22, 230))
    p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), size, size)
    p.setFont(font)
    middles: list[list[float]] = []
    for c, count in enumerate(slots):
        step = (h - pad * 2) / max(1, count)
        middles.append([pad + step * (i + 0.5) for i in range(count)])
    line = QPen(QColor(242, 247, 243, 70), max(1.0, size / 12))
    for c in range(1, cols):  # each match's two slots join the slot its winner takes
        x0, x1 = pad + (c - 1) * (pill_w + gap) + pill_w, pad + c * (pill_w + gap)
        p.setPen(line)
        for i, y in enumerate(middles[c - 1]):
            to = middles[c][i // 2]
            mid = x0 + gap / 2
            p.drawPolyline([QPointF(x0, y), QPointF(mid, y), QPointF(mid, to), QPointF(x1, to)])
    for c, count in enumerate(slots):
        x = pad + c * (pill_w + gap)
        walkers = rounds[c] if c < len(rounds) else []
        for i in range(count):
            y = middles[c][i] - pill_h / 2
            k = walkers[i] if i < len(walkers) else ""
            still = bool(k) and k not in out
            p.setPen(QPen(accent, max(1.5, size / 9)) if k in nxt and c == len(rounds) - 1 else Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 40 if still else 14))
            p.drawRoundedRect(QRectF(x, y, pill_w, pill_h), pill_h / 2, pill_h / 2)
            if k:
                p.setPen(QColor("#f2f7f3") if still else QColor(242, 247, 243, 90))
                p.drawText(QRectF(x + size * 0.55, y, pill_w - size * 0.9, pill_h),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, names.get(k, "")[:12])
    p.end()
    if len(_FIGHT_PICTURES) > 60:
        _FIGHT_PICTURES.clear()
    _FIGHT_PICTURES[key] = image
    return tag, image


_FIGHT_PICTURES: dict = {}


def _banner_picture(title: str, accent: str, middle: str, tail: str, size: int):
    """The mockup's banner: a dark pill with an accent edge, the title in spaced capitals, the names bright."""
    key = ("banner", title, accent, middle, tail, size)
    made = _FIGHT_PICTURES.get(key)
    if made is not None:
        return made
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen

    head = QFont()
    head.setPixelSize(size)
    head.setWeight(QFont.Weight.Black)
    head.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, size * 0.14)
    body = QFont(head)
    body.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0)
    body.setPixelSize(int(size * 1.08))
    parts = [(title.upper(), head, QColor(accent)), (middle, body, QColor("#f2f7f3"))]
    if tail:
        parts.append((f"· {tail}", body, QColor(accent)))
    gap, pad_x, h = size * 0.7, size * 1.15, int(size * 2.4)
    widths = [QFontMetricsF(f).horizontalAdvance(t) for t, f, _ in parts]
    w = int(sum(widths) + gap * (len(parts) - 1) + pad_x * 2)
    image = QImage(w, h, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    edge = QColor(accent)
    p.setPen(QPen(edge, max(1.5, size / 10)))
    p.setBrush(QColor(18, 26, 22, 238))
    p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), (h - 2) / 2, (h - 2) / 2)
    x = pad_x
    for (text, font, colour), tw in zip(parts, widths):
        p.setFont(font)
        p.setPen(colour)
        p.drawText(QRectF(x, 0, tw + 2, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        x += tw + gap
    p.end()
    if len(_FIGHT_PICTURES) > 60:
        _FIGHT_PICTURES.clear()
    _FIGHT_PICTURES[key] = image
    return image


def _glow_picture(side: int, rgb: tuple[int, int, int]):
    """A soft round light, twice a walker wide."""
    key = ("glow", side, rgb)
    made = _FIGHT_PICTURES.get(key)
    if made is None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

        n = max(16, int(side * 1.5))
        made = QImage(n, n, QImage.Format.Format_RGBA8888_Premultiplied)
        made.fill(Qt.GlobalColor.transparent)
        p = QPainter(made)
        glow = QRadialGradient(n / 2, n / 2, n / 2)
        for at, seen in ((0.0, 235), (0.45, 150), (0.75, 45), (1.0, 0)):
            glow.setColorAt(at, QColor(*rgb, seen))
        p.fillRect(0, 0, n, n, glow)
        p.end()
        _FIGHT_PICTURES[key] = made
    return made


def _ring_picture(side: int):
    """The shock ring along the ground (drawn flattened)."""
    key = ("ring", side)
    made = _FIGHT_PICTURES.get(key)
    if made is None:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter, QPen

        n = max(32, int(side * 2))
        made = QImage(n, n, QImage.Format.Format_RGBA8888_Premultiplied)
        made.fill(Qt.GlobalColor.transparent)
        p = QPainter(made)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for thick, colour in ((0.13, QColor(255, 205, 80, 120)), (0.055, QColor(255, 250, 225, 255))):
            p.setPen(QPen(colour, n * thick))
            p.drawEllipse(QRectF(n * 0.08, n * 0.08, n * 0.84, n * 0.84))
        p.end()
        _FIGHT_PICTURES[key] = made
    return made


def _spark_picture(side: int):
    """The mockup's clash: a ten-point star, white at the middle, gold at the tips."""
    key = ("spark", side)
    made = _FIGHT_PICTURES.get(key)
    if made is not None:
        return made
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF, QRadialGradient

    n = max(16, int(side * 0.55))
    image = QImage(n, n, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pts = ((50, 0), (60, 35), (100, 30), (68, 55), (85, 100), (50, 72), (15, 100), (32, 55), (0, 30), (40, 35))
    shape = QPolygonF([QPointF(x * n / 100, y * n / 100) for x, y in pts])
    glow = QRadialGradient(n / 2, n / 2, n / 2)
    glow.setColorAt(0.0, QColor("#ffffff"))
    glow.setColorAt(0.4, QColor("#ffd36b"))
    glow.setColorAt(1.0, QColor(255, 211, 107, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawPolygon(shape)
    p.end()
    _FIGHT_PICTURES[key] = image
    return image


def _poof_picture(side: int):
    """The knocked-out puff: a soft white disc fading to nothing."""
    key = ("poof", side)
    made = _FIGHT_PICTURES.get(key)
    if made is not None:
        return made
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

    n = max(16, int(side * 0.85))
    image = QImage(n, n, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    glow = QRadialGradient(n / 2, n / 2, n / 2)
    glow.setColorAt(0.0, QColor(255, 255, 255, 170))
    glow.setColorAt(0.65, QColor(255, 255, 255, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(0, 0, n, n)
    p.end()
    _FIGHT_PICTURES[key] = image
    return image

def _off_air_words() -> str:
    """Off air is normal (V1 build 9 showed it as a problem): say when walkers come, and the Twitch extension's step."""
    extension_link.LINK.auth()  # the saved key (read once a run), so a paired extension says so after a restart
    if extension_link.LINK.status == "connected":
        return "Waiting: walkers come when you go live (Twitch extension paired)"
    return "Waiting: walkers come when you go live. Twitch extension: pair it in Tools → Twitch Extension"


# Twitch extension ----------------------------------------------------------------------------------------------


def extension_card_status() -> tuple[bool, str]:
    """(paired, words) for the Twitch Extension card's line: where it pairs, the one place (Tools → Twitch Extension)."""
    from sprigcast.core.lang import tr

    extension_link.LINK.auth()  # the saved key, read once a run: paired shows as paired off air too (Dew, V1 b10)
    if extension_link.LINK.status.startswith("connected"):
        return True, tr("Paired. Change it in Tools → Twitch Extension.")
    return False, tr("Not paired. Pair it in Tools → Twitch Extension.")



# What's sent to the extension, and when, is SprigCast's own (extension_link.look, every 5 s while paired and live),
# with or without this leaf: it pairs in Tools → Twitch Extension (the same card in Settings → Connections).


# Apps ----------------------------------------------------------------------------------------------------------


def _need(api) -> None:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Chat Walkers first (+ → Plugins → Chat Walkers).")


def _get(api, data):
    _need(api)
    return {"walkers": list(_SHOWN)}


def _test(api, data):
    _need(api)
    try:
        count = max(1, min(100, int(data.get("count", 10))))
    except (TypeError, ValueError):
        count = 10
    _ASKED.append(("test", count))
    return {"sent": count}


def _clear(api, data):
    _need(api)
    _ASKED.append(("clear", 0))
    return {}


def _house(api, data):
    _need(api)
    try:
        count = max(0, min(HOUSE_MOST, int(data.get("count", 0))))
    except (TypeError, ValueError):
        raise ApiError("bad_request", "count is how many house walkers to keep (0 to 30).") from None
    _ASKED.append(("house", count))
    return {"house": count}


def _royale(api, data, mode: str = "royale"):
    _need(api)
    if walker_arena.ARENA.busy():
        raise ApiError("busy", "A duel, Battle Royale, Team Battle or Tournament is already on.")
    try:
        entry = max(0, int(data.get("entry", 0) or 0))
    except (TypeError, ValueError):
        entry = 0
    _ASKED.append((mode, entry))
    return {"opened": True, "entry": entry}


register_action("walkers.house", "Keep this many house walkers on the hill (the garden's own, marked \"(house)\"; "
                "0 for none), until SprigCast closes. The House Walkers setting is the saved one.",
                {"count": "how many (0 to 30)"}, _house)
register_action("walkers.royale", "Open a Battle Royale now. House walkers join when the join time is up, so it "
                "runs even if no viewer joins.", {"entry": "?points to get in (default 0)"}, _royale)
register_action("walkers.teams", "Open a Team Battle now: viewers !join (or !join acorn / !join dew), Acorn vs Dew.",
                {"entry": "?points to get in (default 0)"}, lambda api, data: _royale(api, data, "teams"))
register_action("walkers.tourney", "Open a Tournament now: up to 16 viewers !join a bracket, one match at a time.",
                {"entry": "?points to get in (default 0)"}, lambda api, data: _royale(api, data, "cup"))
register_action("walkers.get", "Who's walking now, and as which critter.", {}, _get)
register_action("walkers.test", "Made-up walkers come in (even off air), to see how it looks.",
                {"count": "?how many (default 10)"}, _test)
register_action("walkers.clear", "Every walker walks off.", {}, _clear)


# The Leaderboard step in its settings, and Back Up, Restore and Clear Data in the pop-up's foot (user 2026-12-27:
# "every plugin that keeps counts gets a leaderboard with a monthly reset choice", "all data should have a backup
# or clear option"). Fights' wins are the counts; house walkers never count.

_MONTHLY = [True]  # Reset Each Month as the walkers' leaf has it now (read_chat keeps it), for the board


def board_rows() -> list[tuple]:
    """Most wins first (this month's, or in all with Reset Each Month off): who, this month, in all."""
    return [(r.get("name", ""), f"{int(r.get('month', 0)):,}", f"{int(r.get('all', 0)):,}")
            for r in walker_arena.WINS_BOARD.top(len(walker_arena.WINS_BOARD.rows), monthly=_MONTHLY[0])]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""), f"{int(w.get('wins', 0)):,} Wins")
            for w in reversed(walker_arena.WINS_BOARD.winners)]


if hasattr(community, "Leaderboard"):  # the shared plugin pop-up draws it
    ChatWalkersSource.leaderboard = community.Leaderboard(
        "Leaderboard", ("This Month", "In All"), board_rows, past_winners, walker_arena.WINS_BOARD.reset_month,
        files=("chat-walkers-wins.json",))


from sprigcast.events import EVENTS  # noqa: E402 - (TikTok gifts; the feed only sends them on Windows)

EVENTS.listen(_heard)
