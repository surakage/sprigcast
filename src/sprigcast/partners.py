"""Partner critters: each viewer's own Village Critter, which walks with them and follows them into every game.

The user (2026-12-24): "allow the user to set there starter critter, so until they do it via command, twitch
extension then they wont show up as a chat walker... pic three to be starter they start off with and the more they
catch the more they can switch and allow them to level up using the chat level and if its a base form when it reach
a set level it evolves to its next form, it keeps doing that until it reach its final if caught the final form then
just level it up and that critter they set follows them across all games and activities in sprigcast". Then: "one
level per critter but they are caught at different levels not just level 1" (Critter Catch rolls the wild level).

How it works:
* A viewer picks one of three starters (!starter <name>, or the Twitch extension): their first partner, level 5.
* Every critter a viewer owns keeps its own level. The partner earns the XP the viewer earns in chat (chat_bot's
  add_xp calls feed()), on the chat levels curve (chat_levels.need).
* A Sprout grows into its family's Bloomed form, a Bloomed into its Elder, each family at its own fixed level (GROWS).
  The families are already in village.json: a Sprout, then the Bloomed (and Elder) numbered right after it.
  A last form, a critter that never grows and a Guardian only level up. A Glimmer grows into a Glimmer.
* Critter Catch hands over each catch at its level (caught()); !walker <name> switches to any owned critter.

The battle plan (user 2026-12-25: "have level n other things in play, moveset ... a true partner critter that supports
you through sprigcast"; plan doc "Village Critters: battle and partner plan", part 5):
* XP also comes from a won fight, a hand in a catch and a fish caught: the game calls earn(key, why, level, say).
* A partner knows the moves critter_battle.moves_at() gives for its level and stats from stats_at(). When a level or a
  grow brings a new move, chat hears it once ("learned Vine Whip").
* A viewer can swap any move their partner has unlocked into its four (user 2026-12-25: "allow them to be able to
  swap moves if they have unlocked any"): swap(), kept per critter as "picks". Until they swap, the newest four it has
  reached are its moves. Games read moves_of(key, num, level), never critter_battle.moves_at, for a viewer's critter.
* Bond: +1 for each stream the viewer turns up in (earns chat XP while live). At BOND_TOUCHES it gets a cosmetic
  touch (a sparkle by its name...). Bond never changes stats, moves or who wins.
* A team of three for team battles (user 2026-12-26; plan doc "Team battles: three critters a side"): the partner
  always leads, set_team() keeps the ones the viewer chose ("team"), and their strongest others fill open places.
  team_of(key) is who comes out; earn_team(key, foe_level) shares a win's XP over all three.
* cheer(key, won) is the one call an alert or a points game needs to show the partner cheering or drooping.

One small file per Twitch account (critter-partners.json, like the Field Journals), written only when something
changed. Plain math and a dict: no Qt, no pictures, no web calls. Words go out through a say() the caller gives (the
chat bot's own, which stays quiet off air).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable

from sprigcast import chat_levels, community, critter_battle, critter_growth

log = logging.getLogger(__name__)

FILE = "critter-partners.json"
STARTERS = (1, 4, 7)  # Moplet (Moss), Cinderpup (Ember), Puddlepip (Brook): the Village's first three families
START_LEVEL = 5
# The level each form grows into its next form at (every family its own, fixed for everyone) and the levels each
# stage turns up at in the wild: one table for Critter Catch and partners, in sprigcast/critter_growth.py.
CURVE = {"base": 100, "growth": 50}  # XP a level: chat levels' default curve (chat_levels.need)
MAX_LEVEL = 100
MOST_VIEWERS = 20000
SAVE_EVERY_S = 15.0  # chat XP lands once a second: the file is written at most this often (and on a change of pick)

ASK = "{name}, pick your starter critter to walk with you: {choices}. Type !starter <name>."
PICKED = "{name} picked {critter} as their starter! It walks with them now. Lv {level}."
HAS_ONE = "{name}, you already picked your starter. Switch critters with !walker <name>."
NOT_STARTER = "{name}, {wanted} isn't a starter. Pick one of {choices}."
GREW = "✨ {name}'s {old} grew into {new}! Lv {level}."
LEVEL_UP = "{name}'s {critter} reached Lv {level}!"
SHOW = "{name}'s partner: {critter}, Lv {level}{next}."
SHOW_NEXT = " ({left} more to grow into {next})"
NO_PARTNER = "{name}, you don't have a partner critter yet. Pick one with !starter."
SHOW_BATTLE = " {critter} has {stats}. Moves: {moves}."
SHOW_BOND = " Bond {bond}."
LEARNED = "{name}'s {critter} learned {move}!"
LEARNED_MANY = "{name}'s {critter} learned {moves}!"
LEARNED_FORGOT = "{name}'s {critter} learned {move}! It takes {old}'s place."
LEARNED_KEPT = "{name}'s {critter} learned {move}! Type !swap to use it."
# swap()'s answers: the Twitch extension shows them on one line, so 60 letters at most
SWAPPED = "{new} is in for {old}!"
SWAP_NO_PARTNER = "Pick a starter critter first."
SWAP_NOT_LEARNED = "Your partner hasn't learned that move."
SWAP_NOT_ACTIVE = "Your partner isn't using that move."
SWAP_ALREADY = "Your partner already uses that move."
SWAP_NO_STRIKE = "Keep at least one move that hits."
SWAP_LIST = "{name}, {critter} uses {moves}. Also learned: {spare}. Type !swap <number> <new move>."
SWAP_NONE = "{name}, {critter} uses every move it has learned: {moves}. New ones come as it levels."
# set_team()'s answers: one line of 60 letters at most in the extension, like swap()'s
TEAM_SET = "Your team is ready. {critter} leads!"
TEAM_NONE = "Name one to three of your critters."
TEAM_TWICE = "Each critter can be on your team once."
TEAM_NOT_YOURS = "You don't have {critter} yet."
TEAM_NO_CRITTER = "There's no critter called {critter}."
TEAM_SHOW = "{name}'s team: {team}. {lead} leads. Type !team and up to three critters to change it."
BONDED = "💛 {name} and {critter} have shared {bond} streams. {critter} got {touch}!"

# XP from the games (earn()): (XP, plus this for each level of the foe or wild critter). Chat gives 5 a line at most
# once a minute (chat_levels), so a won fight is worth a few lines of chat, never a whole stream.
EARN = {"win": (15, 0.5), "help": (5, 0.25), "fish": (5, 0.0)}
# (Violet; user 2026-12-26 "Gauge the xp gained by the level" .. "Make xp gain percentage base") a share of the level
# the partner is working on, so it means the same at Lv 5 and at Lv 60: this much when the wild one is the partner's
# own level, more for a higher one and less for a lower one (EARN_SHARE_SPAN). "again" = caught one they already
# have. A catch only comes with a visit, so these aren't counted against the hour's EARN_MOST_S.
EARN_SHARE = {"again": 0.10}
EARN_SHARE_SPAN = (0.25, 2.0)
EARN_MOST_S = (3600.0, 300)  # a viewer earns at most 300 XP from the games an hour: no farming duels between friends
# Bond (cosmetic only): streams shared -> the touch, words for chat and a word the games and extension go by
BOND_TOUCHES = ((3, "sparkle", "a sparkle by its name"), (10, "trail", "a little trail of leaves"),
                (25, "glow", "a soft glow"), (50, "crown", "a flower crown"))
BOND_GAP_S = 3 * 3600  # a stream that drops and starts again within this counts once
TEAM_SIZE = 3
TEAM_SHARE = 0.5  # of the lead's XP for each of the other two, whether or not they came out
STAT_WORDS = ("HP", "Power", "Guard", "Speed")


# The Village's families -------------------------------------------------------------------------------------------

_ROWS: list[tuple[int, str, str]] = []  # (number, name, stage)
_TYPES: dict[int, str] = {}  # number -> its type as village.json words it ("Moss", "Bloom / Spirit")
_NEXT: dict[int, int] = {}  # number -> the number it grows into


def _assets() -> Path:
    here = Path(__file__).resolve().parent / "store" / "assets" / "critters"
    if (here / "village.json").exists():
        return here
    from sprigcast import plugin_store  # installed in the plugins folder: the art stays with SprigCast

    return plugin_store.STORE_DIR / "assets" / "critters"


def rows() -> list[tuple[int, str, str]]:
    if not _ROWS:
        got = json.loads((_assets() / "village.json").read_text("utf-8"))
        _ROWS.extend((int(r[0]), str(r[1]), str(r[4])) for r in got)
        _TYPES.update((int(r[0]), str(r[3])) for r in got)
        for (num, _n, stage), (after, _m, stage2) in zip(_ROWS, _ROWS[1:]):
            if (stage, stage2) in (("Sprout", "Bloomed"), ("Bloomed", "Elder")) and after == num + 1:
                _NEXT[num] = after
    return _ROWS


def _row(num: int) -> tuple[int, str, str] | None:
    table = rows()
    return table[num - 1] if 1 <= num <= len(table) and table[num - 1][0] == num else \
        next((r for r in table if r[0] == num), None)


def name_of(num: int, glimmer: bool = False) -> str:
    row = _row(num)
    name = row[1] if row else "a critter"
    return f"{name} Glimmer" if glimmer else name


def type_of(num: int) -> str:
    rows()
    return _TYPES.get(int(num), "")


def stage_of(num: int) -> str:
    row = _row(num)
    return row[2] if row else ""


def next_form(num: int) -> int | None:
    rows()
    return _NEXT.get(num)


def grows_at(num: int, settings: dict[str, Any] | None = None) -> int | None:
    """The level `num` grows at, None for a last form. Fixed for everyone (user 2026-12-24: "Levels should be set n
    can't change"), so no setting changes it."""
    if next_form(num) is None:
        return None
    return critter_growth.grows_at(num)


def find(text: str) -> int | None:
    wanted = str(text or "").strip().lower().lstrip("#")
    if not wanted:
        return None
    for num, name, _stage in rows():
        if name.lower() == wanted or (wanted.isdigit() and num == int(wanted)):
            return num
    return None


def starters(settings: dict[str, Any] | None = None) -> list[int]:
    """The three starters, the same for everyone."""
    return list(STARTERS)


# Levels and catching ----------------------------------------------------------------------------------------------

def level_of(xp: int) -> int:
    return min(MAX_LEVEL, chat_levels.level_of(xp, CURVE))


def xp_for(level: int) -> int:
    """XP in all that `level` starts at."""
    return chat_levels.total(max(0, min(MAX_LEVEL, int(level))), CURVE)


def bar(xp: int) -> tuple[int, int]:
    """(XP into this level, XP this level takes), for the extension's bar."""
    got = chat_levels.progress(xp, CURVE)
    return got["into"], got["next"]


def stats(num: int, level: int) -> dict[str, int]:
    """{"Health", "Power", "Guard", "Speed"} at a level (critter_battle.stats_at; a Glimmer has the same)."""
    return dict(zip(critter_battle.STATS, critter_battle.stats_at(num, level)))


def moves(num: int, level: int) -> list[str]:
    """The moves it knows at a level, oldest first (critter_battle.moves_at: the newest four, always one strike)."""
    try:
        return list(critter_battle.moves_at(num, level))
    except Exception:  # noqa: BLE001 (a move missing from moves.json never breaks chat)
        log.info("partners: moves not read", exc_info=True)
        return []


def unlocked(num: int, level: int) -> list[str]:
    """Every move it has reached at a level, oldest first: what a viewer can swap between."""
    return list(dict.fromkeys(move for at, move in critter_battle.learns(num) if at <= max(1, int(level))))


def _strikes(names: list[str]) -> bool:
    return any((critter_battle.moves().get(m) or {}).get("kind") == "strike" for m in names)


def touch_of(bond: int) -> tuple[str, str] | None:
    """(word, chat words) of the newest cosmetic touch `bond` has reached, None before the first."""
    got = None
    for at, word, words in BOND_TOUCHES:
        if bond >= at:
            got = (word, words)
    return got


def lowest(num: int) -> int:
    """The lowest level `num` turns up at in the wild."""
    return critter_growth.wild_range(num, stage_of(num))[0] if stage_of(num) else START_LEVEL


# The record -------------------------------------------------------------------------------------------------------

def _own_key(num: int, glimmer: bool) -> str:
    return f"{num}g" if glimmer else str(num)


def _split(own_key: str) -> tuple[int, bool]:
    glimmer = own_key.endswith("g")
    try:
        return int(own_key.rstrip("g")), glimmer
    except ValueError:
        return 0, False


class Partners:
    """key ("twitch:<id>", "kick:<id>"...; a name only when a chat gives no id) -> {"name", "now": own key, "own": {own key: xp}, "team": [own keys they chose], "via": how they got
    their first partner ("chat", "extension", "phone", "carried"), "picked_at": when (Unix seconds)}."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.lock = threading.RLock()
        data = self._read(path)
        if data.get("unsaved"):  # no copy of the old file could be kept: nothing is saved over it this run
            self.path = None
        self.viewers: dict[str, dict] = dict(data.get("viewers") or {})
        self.carried = bool(data.get("carried"))  # Chat Walkers' old picks were looked at once
        self.version = 0  # goes up with every change: Chat Walkers looks only then
        self.saved_at = 0.0
        self._timer: threading.Timer | None = None

    @staticmethod
    def _read(path: Path | None) -> dict:
        """The file, or nothing when it is from before this season (community.SEASON: everyone starts as new, once;
        a copy is kept). Old Chat Walkers picks never become partners again ("carried")."""
        data = community.load_json(path)
        if community.in_season(data):
            return data
        if data.get("viewers"):
            if not community.keep_copy(path):
                return {"carried": True, "unsaved": True}
            community.forget_at_extension(path, data["viewers"])
            community.save_json(path, {"viewers": {}, "carried": True, "season": community.SEASON})
            log.info("partners: everyone starts as new this season (a copy of the old file is kept)")
        return {"carried": True}

    def reload(self, path: Path | None) -> None:
        self.flush()
        with self.lock:
            data = self._read(path)
            self.path = None if data.get("unsaved") else path
            self.viewers = dict(data.get("viewers") or {})
            self.carried = bool(data.get("carried"))
            self.version += 1

    def save(self, soon: bool = False) -> None:
        """Written now, or (soon: chat XP) within SAVE_EVERY_S on a helper timer, so a chat line never waits on
        the disk."""
        with self.lock:
            self.version += 1
            if soon and time.monotonic() - self.saved_at < SAVE_EVERY_S:
                if self._timer is None:
                    self._timer = threading.Timer(SAVE_EVERY_S, self.flush)
                    self._timer.daemon = True
                    self._timer.start()
                return
            self._write()

    def flush(self) -> None:
        with self.lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
                self._write()

    def _write(self) -> None:
        self.saved_at = time.monotonic()
        community.save_json(self.path, {"viewers": self.viewers, "carried": self.carried,
                                        "season": community.SEASON})

    def _row(self, key: str, name: str = "") -> dict:
        row = self.viewers.get(key)
        if row is None:
            if len(self.viewers) >= MOST_VIEWERS:
                self.viewers.pop(next(iter(self.viewers)))
            row = self.viewers[key] = {"name": (name or key.split(":", 1)[-1])[:40], "now": "", "own": {}}
        elif name:
            row["name"] = name[:40]
        return row

    def partner(self, key: str) -> tuple[int, bool, int] | None:
        """(number, glimmer, level) of the viewer's partner, None until they picked a starter."""
        row = self.viewers.get(key)
        if not row or not row.get("now"):
            return None
        num, glimmer = _split(row["now"])
        return (num, glimmer, level_of(int(row["own"].get(row["now"], 0)))) if num else None

    def owns(self, key: str, num: int, glimmer: bool = False) -> bool:
        row = self.viewers.get(key)
        return bool(row) and _own_key(num, glimmer) in row.get("own", {})

    def level(self, key: str, num: int, glimmer: bool = False) -> int:
        row = self.viewers.get(key) or {}
        return level_of(int(row.get("own", {}).get(_own_key(num, glimmer), 0)))

    @staticmethod
    def _picked(row: dict, via: str) -> None:
        row["via"], row["picked_at"] = via, int(time.time())

    def choose_starter(self, key: str, name: str, num: int, via: str = "chat") -> bool:
        """Their first partner, picked with !starter ("chat") or in the "extension"; False when they already have
        one."""
        with self.lock:
            row = self._row(key, name)
            if row.get("now"):
                return False
            own = _own_key(num, False)
            row["own"].setdefault(own, xp_for(START_LEVEL))
            row["now"] = own
            self._picked(row, via)
            self.save()
        # no names: only the critter, how and where (Maple 12-26: a pick in the extension left no trace)
        log.info("partners: a viewer picked their starter, %s, by %s on %s", name_of(num), via, key.partition(":")[0])
        for fn in list(ON_PICK.values()):
            try:
                fn(key, row["name"], num)
            except Exception:  # noqa: BLE001 (another part's trouble never loses the pick)
                log.info("partners: a pick hook failed", exc_info=True)
        return True

    def give(self, key: str, name: str, num: int, glimmer: bool, level: int) -> None:
        """A critter caught (or carried over) at `level`; a higher catch of one they own raises its level."""
        with self.lock:
            row = self._row(key, name)
            own = _own_key(num, glimmer)
            xp = xp_for(level)
            if int(row["own"].get(own, -1)) < xp:
                row["own"][own] = xp
                self.save()

    def switch(self, key: str, name: str, num: int, glimmer: bool) -> bool:
        with self.lock:
            row = self.viewers.get(key)
            own = _own_key(num, glimmer)
            if not row or own not in row.get("own", {}):
                return False
            if row["now"] != own:
                row["now"] = own
                if name:
                    row["name"] = name[:40]
                self.save()
        return True

    def moves_of(self, key: str, num: int, level: int) -> list[str]:
        """The moves this viewer's `num` uses at `level`: the ones they swapped in, else the newest four."""
        plain = moves(num, level)
        row = self.viewers.get(key) or {}
        # (a team fights with critters that aren't the partner now: their own picks count too)
        picks = next((four for own in (str(row.get("now") or ""), _own_key(num, False), _own_key(num, True))
                      if _split(own)[0] == num and (four := (row.get("picks") or {}).get(own))), None)
        if not picks:
            return plain
        have = unlocked(num, level)
        chosen = [m for m in picks if m in have][:critter_battle.KNOWS]
        for move in reversed(have):  # a place left open (a move this form doesn't learn): its newest other one
            if len(chosen) >= min(critter_battle.KNOWS, len(have)):
                break
            if move not in chosen:
                chosen.append(move)
        return chosen if _strikes(chosen) else plain

    def swap(self, key: str, out_move: str, in_move: str) -> str:
        """Put `in_move` where `out_move` is, for the critter that is their partner now. One short line back. A fight
        already going keeps the moves it started with."""
        with self.lock:
            got = self.partner(key)
            if got is None:
                return SWAP_NO_PARTNER
            num, _glimmer, level = got
            have = {m.lower(): m for m in unlocked(num, level)}
            old, new = (have.get(str(m or "").strip().lower()) for m in (out_move, in_move))
            now = self.moves_of(key, num, level)
            if new is None:
                return SWAP_NOT_LEARNED
            if old not in now:
                return SWAP_NOT_ACTIVE
            if new in now:
                return SWAP_ALREADY
            chosen = [new if m == old else m for m in now]
            if not _strikes(chosen):
                return SWAP_NO_STRIKE
            row = self.viewers[key]
            picks = row.setdefault("picks", {})
            if set(chosen) == set(moves(num, level)):  # back to the newest four: new moves come in by themselves again
                picks.pop(row["now"], None)
            else:
                picks[row["now"]] = chosen
            self.save()
        return community.words(SWAPPED, new=new, old=old)

    def _team_keys(self, row: dict) -> list[str]:
        """The own keys of their team, the partner first: the ones they chose, then their highest levels."""
        now, own = row.get("now"), row.get("own") or {}
        if not now:
            return []
        rest = sorted((k for k in own if _split(k)[0]), key=lambda k: -int(own[k]))
        chosen = [k for k in row.get("team") or [] if k in own]
        return list(dict.fromkeys([now, *chosen, *rest]))[:TEAM_SIZE]

    def team(self, key: str) -> list[tuple[int, bool, int]]:
        """[(number, glimmer, level), ...] of who comes out in a team battle, the lead (their partner) first: at most
        TEAM_SIZE, fewer when they own fewer, [] with no partner."""
        with self.lock:
            row = self.viewers.get(key) or {}
            return [(*_split(k), level_of(int(row["own"].get(k, 0)))) for k in self._team_keys(row)]

    def set_team(self, key: str, team: list[tuple[int, bool]]) -> str:
        """Their team of up to three: the first one leads, and becomes the partner that walks with them. All of it or
        nothing. One short line back."""
        with self.lock:
            row = self.viewers.get(key)
            if not row or not row.get("now"):
                return SWAP_NO_PARTNER
            chosen = [_own_key(int(num), bool(glimmer)) for num, glimmer in team]
            if not 1 <= len(chosen) <= TEAM_SIZE:
                return TEAM_NONE
            if len(set(chosen)) < len(chosen):
                return TEAM_TWICE
            again = {}  # caught, but not theirs here: a form that has grown since comes back at the level it was caught
            for own in chosen:
                if own not in row["own"]:
                    level = _journal_level(key, *_split(own))
                    if level is None:
                        return community.words(TEAM_NOT_YOURS, critter=name_of(*_split(own)))
                    again[own] = xp_for(level)
            row["own"].update(again)
            if again or row.get("team") != chosen or row["now"] != chosen[0]:
                row["team"], row["now"] = chosen, chosen[0]
                self.save()
        return community.words(TEAM_SET, critter=name_of(*_split(chosen[0])))

    def feed(self, key: str, amount: int, settings: dict[str, Any] | None = None,
             whose: tuple[int, bool] | None = None) -> list[tuple[str, dict]]:
        """XP for the partner (or for `whose`: another critter of theirs, a teammate). Grows it (again and again while its level allows). What happened, for the words:
        [("grew", {...}), ...] or [("level", {...})]; [] for nothing new."""
        if amount <= 0:
            return []
        happened: list[tuple[str, dict]] = []
        with self.lock:
            row = self.viewers.get(key)
            if not row or not row.get("now"):
                return []
            own = _own_key(*whose) if whose else row["now"]
            if own not in row["own"]:
                return []
            leads = own == row["now"]
            before = level_of(int(row["own"].get(own, 0)))
            first = _split(own)[0]
            knew, had = moves(first, before), unlocked(first, before)
            xp = int(row["own"].get(own, 0)) + int(amount)
            row["own"][own] = xp
            level = level_of(xp)
            num, glimmer = _split(own)
            while True:
                at, after = grows_at(num, settings), next_form(num)
                if at is None or after is None or level < at:
                    break
                new = _own_key(after, glimmer)
                row["own"].pop(own, None)
                row["own"][new] = max(xp, int(row["own"].get(new, 0)))  # owned already: the higher one stays
                picks = row.get("picks") or {}
                if own in picks:  # its swapped moves grow with it
                    picks.setdefault(new, picks.pop(own))
                if own in (row.get("team") or []):  # and its place on the team
                    row["team"] = list(dict.fromkeys(new if k == own else k for k in row["team"]))
                xp = row["own"][new]
                level = level_of(xp)
                happened.append(("grew", {"name": row["name"], "old": name_of(num, glimmer),
                                          "new": name_of(after, glimmer), "level": level, "num": after,
                                          "glimmer": glimmer}))
                own, num = new, after
            if leads:
                row["now"] = own
            if not happened and level > before:
                happened.append(("level", {"name": row["name"], "critter": name_of(num, glimmer), "level": level}))
            if level > before or num != first:
                kept = own in (row.get("picks") or {})  # they chose its four: a new move waits for !swap
                knows = moves(num, level)
                fresh = [m for m in unlocked(num, level) if m not in had]
                gone = [] if kept else [m for m in knew if m not in knows]
                new = fresh if kept else [m for m in knows if m in fresh]
                skip = len(new) - len(gone)  # the last ones learned took the old moves' places
                for i, move in enumerate(new):
                    happened.append(("learned", {"name": row["name"], "critter": name_of(num, glimmer),
                                                 "move": move, "kept": kept and leads,
                                                 "old": gone[i - skip] if 0 <= i - skip < len(gone) else ""}))
            self.save(soon=True)
        return happened

    def visit(self, key: str, started: float) -> tuple[str, dict] | None:
        """The viewer is here in the stream that started at `started` (wall clock): bond +1, once a stream (and once
        in BOND_GAP_S, so a dropped stream started again counts once). ("bonded", {...}) when it reached a touch."""
        with self.lock:
            row = self.viewers.get(key)
            if not row or not row.get("now") or started - float(row.get("seen", 0)) < BOND_GAP_S:
                return None
            row["seen"] = round(started)
            row["bond"] = bond = int(row.get("bond", 0)) + 1
            self.save(soon=True)
            reached = next((t for t in BOND_TOUCHES if t[0] == bond), None)
            if reached is None:
                return None
            num, glimmer = _split(row["now"])
            return "bonded", {"name": row["name"], "critter": name_of(num, glimmer), "bond": bond,
                              "touch": reached[2]}

    def bond(self, key: str) -> int:
        return int((self.viewers.get(key) or {}).get("bond", 0))

    def view(self, key: str, settings: dict[str, Any] | None = None) -> dict | None:
        """The extension's partner card: {"key", "num", "glimmer", "level", "xp": [have, need], "next", "at",
        "type", "stats": [Health, Power, Guard, Speed], "moves": [[name, type, kind, power], ...], "learned": every
        move it has unlocked, as "moves", "bond", "touch"}. ("moves" are the four it uses, in their places 1 to 4;
        "touch" is BOND_TOUCHES' word or None; "team" is [[number, glimmer, level], ...], the partner first.)"""
        got = self.partner(key)
        if got is None:
            return None
        num, glimmer, level = got
        row = self.viewers[key]
        after = next_form(num)
        known = critter_battle.moves()

        def listed(names: list[str]) -> list[list]:
            return [[m, known[m]["type"], known[m]["kind"], known[m]["power"]] for m in names if m in known]

        bond = int(row.get("bond", 0))
        touch = touch_of(bond)
        return {"key": name_of(num).lower(), "num": num, "glimmer": glimmer, "level": level,
                "xp": list(bar(int(row["own"].get(row["now"], 0)))),
                "next": name_of(after).lower() if after else None, "at": grows_at(num, settings),
                "type": type_of(num), "stats": list(critter_battle.stats_at(num, level)),
                "moves": listed(self.moves_of(key, num, level)), "learned": listed(unlocked(num, level)),
                "bond": bond, "touch": touch[0] if touch else None, "team": [list(t) for t in self.team(key)]}

    def carry_over(self, picks: dict[str, dict], caught: Callable[[str, int, bool], bool]) -> int:
        """Chat Walkers' old picks become partners when the viewer caught that critter (picked, not handed a random
        common). Once, for viewers with no record yet."""
        moved = 0
        with self.lock:
            if self.carried:
                return 0
            self.carried = True
            for key, pick in picks.items():
                if key in self.viewers or key.startswith("house:"):
                    continue
                try:
                    num, glimmer = int(pick.get("num") or 0), bool(pick.get("g"))
                except (TypeError, ValueError):
                    continue
                if num and caught(key, num, glimmer):
                    row = self._row(key, str(pick.get("name") or ""))
                    row["own"][_own_key(num, glimmer)] = xp_for(lowest(num))
                    row["now"] = _own_key(num, glimmer)
                    self._picked(row, "carried")
                    moved += 1
            self.save()
        return moved


PARTNERS = community.board(FILE, Partners(community.account_file(FILE)), Partners.reload)
# fn(key, name, num, glimmer) when a partner grows, one per owner: a plugin loaded again replaces its own (Violet: an
# old copy's hook would save a stale Field Journal over the live one)
ON_GROW: dict[str, Callable[[str, str, int, bool], None]] = {}
ON_PICK: dict[str, Callable[[str, str, int], None]] = {}  # fn(key, name, num) when a viewer picks their starter, the same way

# fn(key, num, glimmer) -> the level a critter in the viewer's Field Journal comes at, None when it isn't in there. The
# same way: set_team() asks, so a team can be picked from everything they caught, like !walker does.
IN_JOURNAL: dict[str, Callable[[str, int, bool], int | None]] = {}


def _journal_level(key: str, num: int, glimmer: bool) -> int | None:
    for fn in list(IN_JOURNAL.values()):
        try:
            level = fn(key, num, glimmer)
        except Exception:  # noqa: BLE001 (another part's trouble: as if it isn't in there)
            log.info("partners: a journal look-up failed", exc_info=True)
            continue
        if level is not None:
            return int(level)
    return None


def critter_id(key: str) -> str | None:
    """The viewer's partner as a picture name ("moplet", "pilfurr"; a Glimmer adds "-glimmer"), None until they
    picked a starter. For any game that shows the viewer's critter (Pond Cast's angler...): a dict look-up."""
    got = PARTNERS.partner(key)
    if got is None:
        return None
    num, glimmer, _level = got
    row = _row(num)
    if row is None:
        return None
    return f"{row[1].lower()}-glimmer" if glimmer else row[1].lower()


_BY_NAME: dict = {"version": -1, "names": {}}  # "place:lower name" -> key, made again only when the record changed


def key_by_name(place: str, name: str) -> str | None:
    """The viewer's key from their place and name, for a game or an alert with no user id: None when nobody by that
    name has a partner."""
    if _BY_NAME["version"] != PARTNERS.version:
        with PARTNERS.lock:
            _BY_NAME["names"] = {f"{k.split(':', 1)[0]}:{str(r.get('name') or '').lower()}": k
                                 for k, r in PARTNERS.viewers.items() if r.get("now")}
            _BY_NAME["version"] = PARTNERS.version
    return _BY_NAME["names"].get(f"{place}:{str(name or '').strip().lstrip('@').lower()}")


def critter_by_name(place: str, name: str) -> str | None:
    """critter_id() for a game that only has the viewer's place and name (an alert, a card): None when they have no
    partner. The rule for every game (user 2026-12-24): a viewer with no partner still plays everything, and the
    game shows no critter for them (never a random one)."""
    key = key_by_name(place, name)
    return critter_id(key) if key else None


# Chat words -------------------------------------------------------------------------------------------------------

def _choices(settings: dict[str, Any] | None) -> str:
    return ", ".join(name_of(n) for n in starters(settings))


def ask_line(name: str, settings: dict[str, Any] | None = None) -> str:
    return community.words(ASK, name=name, choices=_choices(settings))


STARTER_SAY_S = 2.0
_STARTED: dict[tuple, float] = {}  # (key, what they typed) -> when their !starter was last answered


def starter(key: str, name: str, wanted: str, settings: dict[str, Any] | None = None) -> str:
    """!starter [name]: the words to say. "" when this viewer was answered a moment ago: Chat Walkers and Critter
    Catch both hear it, and one answers."""
    now, mark = time.monotonic(), (key, wanted.strip().lower())
    if now - _STARTED.get(mark, -1e9) < STARTER_SAY_S:
        return ""
    if len(_STARTED) > 500:
        _STARTED.clear()
    _STARTED[mark] = now
    if PARTNERS.partner(key) is not None:
        return community.words(HAS_ONE, name=name)
    if not wanted.strip():
        return ask_line(name, settings)
    num = find(wanted)
    if num is None or num not in starters(settings):
        return community.words(NOT_STARTER, name=name, wanted=wanted.strip()[:30], choices=_choices(settings))
    PARTNERS.choose_starter(key, name, num)
    return community.words(PICKED, name=name, critter=name_of(num), level=START_LEVEL)


def show(key: str, name: str, settings: dict[str, Any] | None = None) -> str:
    """!critter: their partner and how far it is from growing."""
    got = PARTNERS.partner(key)
    if got is None:
        return community.words(NO_PARTNER, name=name)
    num, glimmer, level = got
    at, after = grows_at(num, settings), next_form(num)
    more = community.words(SHOW_NEXT, left=at - level, next=name_of(after, glimmer)) if at and after else ""
    line = community.words(SHOW, name=name, critter=name_of(num, glimmer), level=level, next=more)
    try:
        numbers = ", ".join(f"{word} {value}" for word, value in zip(STAT_WORDS, critter_battle.stats_at(num, level)))
        line += community.words(SHOW_BATTLE, critter=name_of(num, glimmer), stats=numbers,
                                moves=", ".join(PARTNERS.moves_of(key, num, level)) or "none yet")
    except Exception:  # noqa: BLE001 (the battle data missing: the short line still goes out)
        log.info("partners: battle numbers not shown", exc_info=True)
    bond = PARTNERS.bond(key)
    return line + (community.words(SHOW_BOND, bond=bond) if bond else "")


def moves_of(key: str, num: int, level: int) -> list[str]:
    """What every game uses for a viewer's critter: the four they chose, else its newest four."""
    return PARTNERS.moves_of(key, int(num), int(level))


def swap(key: str, out_move: str, in_move: str) -> str:
    """The Twitch extension's swap: one line of 60 letters at most."""
    return PARTNERS.swap(key, out_move, in_move)


def swap_line(key: str, name: str, text: str) -> str:
    """!swap: alone it lists the moves; "!swap 1 Vine Whip" or "!swap Tackle Vine Whip" swaps (the one in use may
    come first or last)."""
    got = PARTNERS.partner(key)
    if got is None:
        return community.words(NO_PARTNER, name=name)
    num, glimmer, level = got
    now = PARTNERS.moves_of(key, num, level)
    spare = [m for m in unlocked(num, level) if m not in now]
    wanted = " ".join(str(text or "").lower().replace(",", " ").split())
    numbered = ", ".join(f"{i} {m}" for i, m in enumerate(now, 1))
    if not spare:
        return community.words(SWAP_NONE, name=name, critter=name_of(num, glimmer), moves=numbered)
    if not wanted:
        return community.words(SWAP_LIST, name=name, critter=name_of(num, glimmer), moves=numbered,
                               spare=", ".join(spare))
    first, _, rest = wanted.partition(" ")
    named = sorted((m for m in critter_battle.moves() if f" {m.lower()} " in f" {wanted} "),
                   key=lambda m: f" {wanted} ".index(f" {m.lower()} "))
    if first.isdigit():
        out = now[int(first) - 1] if 1 <= int(first) <= len(now) else ""
        new = rest
    elif len(named) >= 2:
        out, new = named[:2]
        if out not in now and new in now:
            out, new = new, out
    else:
        return community.words(SWAP_LIST, name=name, critter=name_of(num, glimmer), moves=numbered,
                               spare=", ".join(spare))
    return f"{name}: {PARTNERS.swap(key, out, new)}"


def team_of(key: str) -> list[tuple[int, bool, int]]:
    """Who comes out for this viewer in a team battle: [(number, glimmer, level), ...], the lead first."""
    return PARTNERS.team(key)


def set_team(key: str, team: list[tuple[int, bool]]) -> str:
    """The extension's and phone's Team card: [(number, glimmer), ...], the lead first. One line of 60 letters at
    most."""
    return PARTNERS.set_team(key, team)


_TEAMED: dict[tuple, float] = {}  # (key, what they typed) -> when their !team was last answered


def team_line(key: str, name: str, text: str = "") -> str:
    """!team: alone it shows the team; "!team moplet, cinderpup glimmer, foghare" (or numbers) sets it. "" when this
    viewer was answered a moment ago: two leaves may hear it, and one answers."""
    said = " ".join(str(text or "").lower().split())
    now, mark = time.monotonic(), (key, said)
    if now - _TEAMED.get(mark, -1e9) < STARTER_SAY_S:
        return ""
    if len(_TEAMED) > 500:
        _TEAMED.clear()
    _TEAMED[mark] = now
    team = PARTNERS.team(key)
    if not team:
        return community.words(NO_PARTNER, name=name)
    if not said:
        return community.words(TEAM_SHOW, name=name, lead=name_of(*team[0][:2]),
                               team=", ".join(f"{name_of(num, glimmer)} Lv {level}" for num, glimmer, level in team))
    asked: list[tuple[int, bool]] = []
    words = said.replace(",", " ").split()
    for i, word in enumerate(words):
        if word == "glimmer":
            continue
        num = find(word)
        if num is None:
            return f"{name}: {community.words(TEAM_NO_CRITTER, critter=word[:30])}"
        glimmer = words[i + 1:i + 2] == ["glimmer"]
        # (a viewer who only has the Glimmer means that one)
        asked.append((num, glimmer or not PARTNERS.owns(key, num) and PARTNERS.owns(key, num, True)))
    return f"{name}: {PARTNERS.set_team(key, asked)}"


# The starter invite (user 2026-12-25: "when they join the chat for the first time send them a message along with there
# welcome message to pick a starter critter ... and explain how to do it", "if they already pick then that message just
# turns back to a welcome message"). The Chat Bot puts it after its hello; a viewer nobody welcomed gets Chat Walkers'
# own line instead. claim_invite() makes sure it's one of the two, once a stream.
INVITE = "Choose a starter critter to walk, fight and catch with you! Type {choices}."
TAKING_S = 10.0
_TAKING: dict[str, float] = {}  # leaf kind -> when it last said it answers !starter
_INVITED: dict[str, Any] = {"stream": None, "keys": set()}
_INVITE_LOCK = threading.Lock()  # chat is read by the Chat Bot (window) and by the leaves (render thread)


def takes_starters(kind: str) -> None:
    """A leaf that answers !starter says so while it's reading chat, so nobody is invited to type a word that does
    nothing."""
    _TAKING[kind] = time.monotonic()


def starters_taken_by(*kinds: str) -> bool:
    """Is one of these leaves (any, with none named) answering !starter now? So two leaves never answer one line:
    Critter Catch leaves it to Chat Walkers when that has starters on, and takes it itself otherwise."""
    now = time.monotonic()
    return any(now - at < TAKING_S for kind, at in list(_TAKING.items()) if not kinds or kind in kinds)


def claim_invite(key: str) -> bool:
    """True once a stream for each viewer: whoever gets it tells them how to pick a starter."""
    from sprigcast.plugin_hooks import live_for_viewers

    stream = live_for_viewers()
    with _INVITE_LOCK:
        if stream != _INVITED["stream"]:
            _INVITED["stream"], _INVITED["keys"] = stream, set()
        if key in _INVITED["keys"] or len(_INVITED["keys"]) >= MOST_VIEWERS:
            return False
        _INVITED["keys"].add(key)
        return True


def invite(key: str, text: str = "") -> str:
    """What goes after a viewer's welcome: how to pick a starter, "" when they have a partner, are picking one with
    this very line, were told this stream, or no leaf answers !starter now."""
    if PARTNERS.partner(key) is not None or text.strip().lower().startswith("!starter") \
            or not starters_taken_by() or not claim_invite(key):
        return ""
    names = [f"!starter {name_of(n)}" for n in starters()]
    return community.words(INVITE, choices=f"{', '.join(names[:-1])} or {names[-1]}")


GUIDE_URL = "https://sprigcast.slothbloom.com/critters"  # the guide's pages are the critters' names, lower case (Ivy)
GUIDE = "{name}, every Village Critter is in the critter guide: {link}"
GUIDE_ONE = "{name}, here's {critter} in the critter guide: {link}"
GUIDE_UNKNOWN = "{name}, there's no critter by that name. They're all in the critter guide: {link}"
GUIDE_SAY_S = 10.0
_GUIDED: dict[str, float] = {}  # key -> when their !critters was answered


def guide_link(num: int | None = None) -> str:
    """The critter guide on the website, or one critter's own page."""
    row = _row(num) if num else None
    return f"{GUIDE_URL}/{row[1].lower()}" if row else GUIDE_URL


def guide_line(key: str, name: str, wanted: str = "") -> str:
    """!critters [name or number] (user 2026-12-25: "also link the site to a command and extension"). "" when this
    viewer was answered in the last GUIDE_SAY_S: Chat Walkers and Critter Catch both hear it, and one answers."""
    now = time.monotonic()
    if now - _GUIDED.get(key, -1e9) < GUIDE_SAY_S:
        return ""
    if len(_GUIDED) > 500:
        _GUIDED.clear()
    _GUIDED[key] = now
    wanted = str(wanted or "").strip()
    if not wanted:
        return community.words(GUIDE, name=name, link=guide_link())
    num = find(wanted.lower().removesuffix("glimmer"))
    if num is None:
        return community.words(GUIDE_UNKNOWN, name=name, link=guide_link())
    return community.words(GUIDE_ONE, name=name, critter=name_of(num), link=guide_link(num))


def _stream_start() -> float | None:
    """When the stream viewers see started, on the wall clock (None off air or on a Test Only stream)."""
    try:
        from sprigcast.plugin_hooks import live_for_viewers

        since = live_for_viewers()
    except Exception:  # noqa: BLE001
        return None
    return None if since is None else time.time() - (time.monotonic() - since)


def _words(what: str, fill: dict) -> str:
    if what == "learned":
        line = LEARNED_KEPT if fill.get("kept") else LEARNED_FORGOT if fill.get("old") else LEARNED
        return community.words(line, **{k: v for k, v in fill.items() if k != "kept"})
    if what == "bonded":
        return community.words(BONDED, **fill)
    return community.words(GREW if what == "grew" else LEVEL_UP, **{k: v for k, v in fill.items()
                                                                     if k in ("name", "old", "new", "critter",
                                                                              "level")})


def feed(key: str, amount: int, say: Callable[[str], None] | None = None,
         settings: dict[str, Any] | None = None, level_lines: bool = False,
         whose: tuple[int, bool] | None = None) -> list[tuple[str, dict]]:
    """chat_bot.add_xp's hook: XP for their partner (or `whose`, a teammate); says each grow and each new move (and,
    if asked, each level). XP while live also counts the viewer in for this stream's bond."""
    try:
        happened = PARTNERS.feed(key, amount, settings, whose)
        started = _stream_start()
        bonded = PARTNERS.visit(key, started) if started is not None else None
        if bonded is not None:
            happened.append(bonded)
    except Exception:  # noqa: BLE001 (a partner problem never stops the chat bot)
        log.info("partners: XP not given", exc_info=True)
        return []
    learned = [fill for what, fill in happened if what == "learned"]
    for what, fill in happened:
        if say is not None and (what != "level" or level_lines) and not (what == "learned" and len(learned) > 1):
            _say_safely(say, _words(what, fill), what)
        if what == "grew":
            log.info("partners: a partner critter grew into its next form")
            for fn in list(ON_GROW.values()):
                try:
                    fn(key, fill["name"], fill["num"], fill["glimmer"])
                except Exception:  # noqa: BLE001
                    log.info("partners: a grow hook failed", exc_info=True)
    if say is not None and len(learned) > 1:  # a big gift of XP: one line for all its new moves
        _say_safely(say, community.words(
            LEARNED_MANY, name=learned[-1]["name"], critter=learned[-1]["critter"],
            moves=", ".join(f["move"] for f in learned[:-1]) + " and " + learned[-1]["move"]), "learned")
    return happened


def _say_safely(say: Callable[[str], None], words: str, what: str) -> None:
    """A line that can't be said never stops what follows it (the grow alert, the next line)."""
    try:
        say(words)
    except Exception:  # noqa: BLE001
        log.info("partners: the %s line wasn't said", what, exc_info=True)  # no words or names


_EARNED: dict[str, list[float]] = {}  # key -> [hour began (monotonic), XP earned in it]; only viewers who played


def _this_hour(key: str, amount: int) -> int:
    """How much of `amount` this viewer may still earn from the games this hour (EARN_MOST_S), counted as earned."""
    now = time.monotonic()
    hour = _EARNED.get(key)
    if hour is None or now - hour[0] >= EARN_MOST_S[0]:
        if len(_EARNED) >= MOST_VIEWERS:
            _EARNED.clear()
        hour = _EARNED[key] = [now, 0]
    amount = max(0, min(int(amount), EARN_MOST_S[1] - int(hour[1])))
    hour[1] += amount
    return amount


def earn_team(key: str, foe_level: int, say: Callable[[str], None] | None = None) -> int:
    """A won team battle (call it for the winner only: the losing team gains nothing). The lead gets what a won fight
    gives, 15 plus half the other team's average level, and each teammate TEAM_SHARE of that, all inside the hour's
    EARN_MOST_S. Returns the lead's XP. Never raises."""
    try:
        team = PARTNERS.team(key)
        if not team:
            return 0
        full = round(EARN["win"][0] + EARN["win"][1] * max(0, min(MAX_LEVEL, int(foe_level))))
        shares = [full] + [round(full * TEAM_SHARE)] * (len(team) - 1)
        shares = [_this_hour(key, share) for share in shares]
    except Exception:  # noqa: BLE001
        log.info("partners: team XP not given", exc_info=True)
        return 0
    for (num, glimmer, _level), share in zip(team, shares):
        if share:
            feed(key, share, say, whose=(num, glimmer))
    return shares[0]


def earn(key: str, why: str, level: int = 0, say: Callable[[str], None] | None = None) -> int:
    """XP for the partner from a game: why "win" (won a fight; level = the foe's), "help" (used a move on a wild
    critter in Critter Catch; level = the wild one's) or "fish" (caught a fish). Says a grow or a new move through
    `say` like chat XP does. Returns the XP given (0: no partner, not a known why, or this hour's EARN_MOST_S used up).
    Quick and never raises: a dict change, the file written later."""
    try:
        share, mine = EARN_SHARE.get(why), PARTNERS.partner(key)
        if share is not None and mine is not None:
            takes = max(1, xp_for(mine[2] + 1) - xp_for(mine[2])) if mine[2] < MAX_LEVEL else 0
            times = max(EARN_SHARE_SPAN[0], min(EARN_SHARE_SPAN[1], max(1, int(level)) / max(1, mine[2])))
            amount = max(1, round(takes * share * times)) if takes else 0
            if amount:
                feed(key, amount, say)
            return amount
        got = EARN.get(why)
        if got is None or mine is None:
            return 0
        amount = _this_hour(key, round(got[0] + got[1] * max(0, min(MAX_LEVEL, int(level)))))
        if amount <= 0:
            return 0
    except Exception:  # noqa: BLE001
        log.info("partners: game XP not given", exc_info=True)
        return 0
    feed(key, amount, say)
    return amount


def cheer(key: str, won: bool = True) -> dict | None:
    """For an alert or a points game that shows the viewer's partner beside its result (plan part 5): None when they
    have no partner (show none), else {"critter": critter_id(), "move": "cheer" or "droop", "level", "touch"}.
    "move" is the rig's own move name (cheer) or "droop" for a loss (a game without a droop film plays idle)."""
    critter = critter_id(key)
    got = PARTNERS.partner(key)
    if critter is None or got is None:
        return None
    touch = touch_of(PARTNERS.bond(key))
    return {"critter": critter, "move": "cheer" if won else "droop", "level": got[2],
            "touch": touch[0] if touch else None}


def caught(key: str, name: str, critter: Any, glimmer: bool, level: int) -> None:
    """Critter Catch's catch hook: the critter is theirs at its level."""
    PARTNERS.give(key, name, int(getattr(critter, "num", critter)), bool(glimmer), int(level))
