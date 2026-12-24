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

from sprigcast import chat_levels, community

log = logging.getLogger(__name__)

FILE = "critter-partners.json"
STARTERS = (1, 4, 7)  # Moplet (Moss), Cinderpup (Ember), Puddlepip (Brook): the Village's first three families
START_LEVEL = 5
# The level each form grows into its next form at: every family its own, fixed for everyone (user 2026-12-24: "each
# as different levels to evolve not set one specific level", "Levels should be set n can't change"). Sprouts of
# three-form families grow at 12-18 and their Bloomed at 31-37; the starters at 16 and 36; Sprouts of two-form
# families take one bigger step, at 18-24. Forms not listed are last forms.
GROWS: dict[int, int] = {
    1: 16, 2: 36, 4: 16, 5: 36, 7: 16, 8: 36, 10: 14, 11: 36, 13: 16, 14: 32, 16: 18, 17: 35, 19: 13, 20: 31, 22:
    15, 23: 34, 25: 17, 26: 37, 28: 12, 29: 33, 31: 14, 32: 36, 34: 16, 35: 32, 37: 18, 38: 35, 40: 13, 41: 31, 43:
    15, 44: 34, 46: 17, 47: 37, 49: 12, 50: 33, 52: 14, 53: 36, 55: 16, 56: 32, 58: 18, 59: 35, 61: 13, 62: 31, 64:
    15, 65: 34, 67: 17, 68: 37, 70: 12, 71: 33, 73: 14, 74: 36, 76: 16, 77: 32, 79: 18, 80: 35, 82: 13, 83: 31, 85:
    15, 86: 34, 88: 17, 89: 37, 91: 12, 92: 33, 94: 14, 95: 36, 97: 16, 98: 32, 100: 21, 102: 24, 104: 20, 106: 23,
    108: 19, 110: 22, 112: 18, 114: 21, 116: 24, 118: 20, 120: 23, 122: 19, 124: 22, 126: 18, 128: 21, 130: 24, 132:
    20, 134: 23}
CURVE = {"base": 100, "growth": 50}  # XP a level: chat levels' default curve (chat_levels.need)
MAX_LEVEL = 100
MOST_VIEWERS = 20000
# the levels each stage turns up at in the wild (Critter Catch's LEVELS rolls them; here only for the lowest, the
# level a Journal critter caught before levels existed comes at)
WILD = {"Sprout": (2, 14), "Bloomed": (15, 29), "Elder": (30, 45), "Never grows": (5, 40), "Guardian": (50, 50)}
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


# The Village's families -------------------------------------------------------------------------------------------

_ROWS: list[tuple[int, str, str]] = []  # (number, name, stage)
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
    return GROWS.get(num)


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


def lowest(num: int) -> int:
    """The lowest level `num` turns up at in the wild."""
    return WILD.get(stage_of(num), (START_LEVEL,))[0]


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
    """key ("twitch:<id>", "kick:<name>"...) -> {"name", "now": own key, "own": {own key: xp}}."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.lock = threading.RLock()
        data = community.load_json(path)
        self.viewers: dict[str, dict] = dict(data.get("viewers") or {})
        self.carried = bool(data.get("carried"))  # Chat Walkers' old picks were looked at once
        self.version = 0  # goes up with every change: Chat Walkers looks only then
        self.saved_at = 0.0
        self._timer: threading.Timer | None = None

    def reload(self, path: Path | None) -> None:
        self.flush()
        with self.lock:
            self.path = path
            data = community.load_json(path)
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
        community.save_json(self.path, {"viewers": self.viewers, "carried": self.carried})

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

    def choose_starter(self, key: str, name: str, num: int) -> bool:
        """Their first partner; False when they already have one."""
        with self.lock:
            row = self._row(key, name)
            if row.get("now"):
                return False
            own = _own_key(num, False)
            row["own"].setdefault(own, xp_for(START_LEVEL))
            row["now"] = own
            self.save()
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

    def feed(self, key: str, amount: int, settings: dict[str, Any] | None = None) -> list[tuple[str, dict]]:
        """XP for the partner. Grows it (again and again while its level allows). What happened, for the words:
        [("grew", {...}), ...] or [("level", {...})]; [] for nothing new."""
        if amount <= 0:
            return []
        happened: list[tuple[str, dict]] = []
        with self.lock:
            row = self.viewers.get(key)
            if not row or not row.get("now"):
                return []
            own = row["now"]
            before = level_of(int(row["own"].get(own, 0)))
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
                xp = row["own"][new]
                level = level_of(xp)
                happened.append(("grew", {"name": row["name"], "old": name_of(num, glimmer),
                                          "new": name_of(after, glimmer), "level": level, "num": after,
                                          "glimmer": glimmer}))
                own, num = new, after
            row["now"] = own
            if not happened and level > before:
                happened.append(("level", {"name": row["name"], "critter": name_of(num, glimmer), "level": level}))
            self.save(soon=True)
        return happened

    def view(self, key: str, settings: dict[str, Any] | None = None) -> dict | None:
        """The extension's partner card: {"key", "num", "glimmer", "level", "xp": [have, need], "next", "at"}."""
        got = self.partner(key)
        if got is None:
            return None
        num, glimmer, level = got
        row = self.viewers[key]
        after = next_form(num)
        return {"key": name_of(num).lower(), "num": num, "glimmer": glimmer, "level": level,
                "xp": list(bar(int(row["own"].get(row["now"], 0)))),
                "next": name_of(after).lower() if after else None, "at": grows_at(num, settings)}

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
                    moved += 1
            self.save()
        return moved


PARTNERS = community.board(FILE, Partners(community.account_file(FILE)), Partners.reload)
# fn(key, name, num, glimmer) when a partner grows, one per owner: a plugin loaded again replaces its own (Violet: an
# old copy's hook would save a stale Field Journal over the live one)
ON_GROW: dict[str, Callable[[str, str, int, bool], None]] = {}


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


# Chat words -------------------------------------------------------------------------------------------------------

def _choices(settings: dict[str, Any] | None) -> str:
    return ", ".join(name_of(n) for n in starters(settings))


def ask_line(name: str, settings: dict[str, Any] | None = None) -> str:
    return community.words(ASK, name=name, choices=_choices(settings))


def starter(key: str, name: str, wanted: str, settings: dict[str, Any] | None = None) -> str:
    """!starter [name]: the words to say."""
    if PARTNERS.partner(key) is not None:
        return community.words(HAS_ONE, name=name)
    if not wanted.strip():
        return ask_line(name, settings)
    num = find(wanted)
    if num is None or num not in starters(settings):
        return community.words(NOT_STARTER, name=name, wanted=wanted.strip()[:30], choices=_choices(settings))
    PARTNERS.choose_starter(key, name, num)
    log.info("partners: a viewer picked a starter")  # no names
    return community.words(PICKED, name=name, critter=name_of(num), level=START_LEVEL)


def show(key: str, name: str, settings: dict[str, Any] | None = None) -> str:
    """!critter: their partner and how far it is from growing."""
    got = PARTNERS.partner(key)
    if got is None:
        return community.words(NO_PARTNER, name=name)
    num, glimmer, level = got
    at, after = grows_at(num, settings), next_form(num)
    more = community.words(SHOW_NEXT, left=at - level, next=name_of(after, glimmer)) if at and after else ""
    return community.words(SHOW, name=name, critter=name_of(num, glimmer), level=level, next=more)


def feed(key: str, amount: int, say: Callable[[str], None] | None = None,
         settings: dict[str, Any] | None = None, level_lines: bool = False) -> list[tuple[str, dict]]:
    """chat_bot.add_xp's hook: XP for their partner; says each grow (and, if asked, each level)."""
    try:
        happened = PARTNERS.feed(key, amount, settings)
    except Exception:  # noqa: BLE001 (a partner problem never stops the chat bot)
        log.info("partners: XP not given", exc_info=True)
        return []
    for what, fill in happened:
        if say is not None and (what == "grew" or level_lines):
            say(community.words(GREW if what == "grew" else LEVEL_UP, **{k: v for k, v in fill.items()
                                                                         if k in ("name", "old", "new", "critter",
                                                                                  "level")}))
        if what == "grew":
            log.info("partners: a partner critter grew into its next form")
            for fn in list(ON_GROW.values()):
                try:
                    fn(key, fill["name"], fill["num"], fill["glimmer"])
                except Exception:  # noqa: BLE001
                    log.info("partners: a grow hook failed", exc_info=True)
    return happened


def caught(key: str, name: str, critter: Any, glimmer: bool, level: int) -> None:
    """Critter Catch's catch hook: the critter is theirs at its level."""
    PARTNERS.give(key, name, int(getattr(critter, "num", critter)), bool(glimmer), int(level))
