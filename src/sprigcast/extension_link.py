"""The link between SprigCast and the SprigCast Twitch extension (integrations/twitch-extension).

Paired once with a code from the extension's setup page (Tools → Twitch Extension → Connect, the same card in
Settings → Connections, or Chat Walkers' own Twitch Extension card). After that, only while you're live (with or without a Chat
Walkers leaf):
    every 5 s   what viewers see (which plugins are on, this month's leaderboards, the Chat Bot's points board,
                Streamer Punishments' list and what's owed, Break & End Guard's next break, end and raid) is sent,
                if it changed (≤ 4 KB)
                Twitch viewers' Critter Catch Field Journals that changed are sent (Twitch ids, names, caught bits)
                the Chat Bot commands viewers can use on Twitch, if they changed (names and short words, ≤ 4 KB)
                Twitch viewers' Chat Bot points that changed (Twitch ids, rank this month, earned, to spend: no
                names), so a viewer who shared their Twitch ID sees their own place; with levels on, their XP and
                level the same way
    every 10 s  walker picks viewers made in the extension are collected (only with a Chat Walkers leaf)
    every 3 s   what viewers did in the extension (a Catch, a throw, a meme, a request, a Word Bloom guess, a bingo
                card or call, a Canopy Quiz Final Bloom answer) is collected while one of those is on, with their Twitch ids; names come from the
                Chat Bot's points or Critter Catch, else Twitch. The answer to each goes back to that viewer only.
                The lists viewers pick from (Viewer Requests, Acorn Toss, Critter Memes, the Chat Bot's latest
                quotes) are sent when they change.
    every 10 s  live or not, when it changed: Next Stream's times, so the extension shows them offline too
    every 10 s  live or not, when it changed: which of these are on in SprigCast and the step that turns the others on
                (setup_now), for the streamer's own Configure page on Twitch. Viewers never get it.
While live, all of that goes over one link to the helper (a WebSocket that sleeps between messages: user
2026-12-25 "lets fix it", the calls above took ~9,000 of the free plan's 100,000 a day each 4-hour stream). The
helper says "waiting" when viewers did something, and only then are their picks and acts taken (and every five
minutes anyway). Off air, or with an older helper that has no link, the calls go as before.
The calls run on a helper thread. The key is kept like your other keys (encrypted on Windows). What viewers see is sent only
while live, and once more as the stream ends without the parts that were only true during it (sign_off), so the
extension never shows last stream's raid, break or game when you're offline. Nothing else is
sent off air, and nothing else is sent.
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import random
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from typing import Any

from sprigcast import community, phone_viewers

log = logging.getLogger(__name__)

EBS = "https://extension.slothbloom.com"
SECRET = "chat_walkers/extension"
SNAPSHOT_EVERY_S = 5.0
PICKS_EVERY_S = 10.0
ACTS_EVERY_S = 3.0  # while viewers can do something in the extension: a Catch shouldn't wait long
ACTS_KINDS = ("critter_catch", "word_bloom", "acorn_toss", "critter_memes", "critter_bingo", "doodle_patch",
              "wheel_puzzle", "canopy_quiz")
REQUESTS = "requests"  # Viewer Requests (not a leaf: on while its list is)
QUOTES_SENT = 40
MAX_EXTRAS = 16 * 1024
MAX_PICTURES = 120 * 1024  # the helper's limit for /v1/pictures
EXTRAS_EVERY_S = 20.0  # the lists (a folder of pictures, the quote book) are looked at this often
SETUP_EVERY_S = 10.0
SETUP_RETRY_S = 300.0  # after a round that didn't get through
MAX_SNAPSHOT = 4096
BOARD_ROWS = 10
KINDS = ("critter_catch", "chat_walkers", "fan_crown", "roll_call", "first_five", "punishments", "break_guard",
         "word_bloom", "acorn_toss", "critter_memes", "next_stream", "critter_bingo", "doodle_patch",
         "tier_vote", "picture_peek", "letter_race", "pond_cast", "wheel_puzzle", "canopy_quiz")
GAME_BOARDS = ("tier_vote", "picture_peek", "letter_race", "pond_cast")  # stream_games.Board files
BOT = "chat_points"  # the Chat Bot's points board (not a leaf: on while the bot's points are on for Twitch)
LEVELS = "levels"  # the Chat Bot's levels board (on while levels are on for Twitch)
LEVEL_ROWS = 15
LEVELS_PER_ROUND = 500  # viewers' levels sent in one round at most, beside their points
GAMES = "chat_games"  # the points games' Biggest Wins board (chat_games !wins: on while the games are on for Twitch)
POINTS_ROWS = 25  # the points board holds more than a plugin's: it's the one most viewers look for themselves on
MAX_COMMANDS = 4096
COMMAND_ROWS = 40
COMMAND_TEXT = 80
ACORN_PER_ROUND = 100  # viewers' Acorn Toss parts (Pouch, medals, Stamp Card) in one round (the helper's most)
RANKS_PER_ROUND = 800  # viewers' points sent in one round at most (the rest go 5 s later)
# The link (one WebSocket while live, instead of a call every few seconds)
LINK_POSTS = ("/v1/snapshot", "/v1/journals", "/v1/commands", "/v1/points", "/v1/setup", "/v1/extras",
              "/v1/schedule", "/v1/pictures", "/v1/told")  # (/v1/share always by a plain call: send_share)
LINK_FIRST_WAIT_S = 2.0
LINK_MOST_WAIT_S = 300.0
AUTH_RECHECK_S = 60.0  # an empty pairing is read again this often
LINK_PING_S = 50  # keeps home routers from dropping it; answered by the helper without waking it
LINK_TRIES = 3  # no hello this many times in a row: an older helper without the link, or no internet
LINK_RECHECK_S = 600.0  # then the calls go as before, and the link is tried again this much later
PICKS_FALLBACK_S = 300.0  # with the link up, picks and acts are taken when the helper says they wait (and this often)


def _post(path: str, auth: str, body: Any = None, method: str = "POST", timeout: float = 10.0) -> dict:
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    request = urllib.request.Request(f"{EBS}{path}", data=data, method=method,
                                     headers={"content-type": "application/json", "user-agent": "SprigCast",
                                              **({"authorization": f"Bearer {auth}"} if auth else {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # our own https address
        return json.loads(response.read() or b"{}")


def next_reset(month: str) -> str:
    """'Jan 1' for month '2026-12': when a monthly board starts again."""
    try:
        year, mon = (int(x) for x in month.split("-"))
    except ValueError:
        return ""
    year, mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    return date(year, mon, 1).strftime("%b 1")


def _rows(rows: list[tuple[str, int]]) -> list[list]:
    return [[str(name)[:25], int(value)] for name, value in rows if int(value) > 0][:BOARD_ROWS]


def boards(on: set[str], files: dict[str, dict], monthly: dict[str, bool]) -> dict[str, dict]:
    """This month's leaderboards from the plugins' own files, for the plugins that are on."""
    out: dict[str, dict] = {}

    def board(kind: str, rows: list[list], month: str) -> None:
        out[kind] = {"rows": rows, **({"resets": next_reset(month)} if monthly.get(kind, True) and month else {})}

    if "critter_catch" in on:
        data = files.get("critter_catch", {})
        keepers = sorted((k for k in (data.get("keepers") or {}).values() if int(k.get("month", 0)) > 0),
                         key=lambda k: (-int(k.get("month", 0)), k.get("at", 0)))
        board("critter_catch", _rows([(k.get("name", ""), k.get("month", 0)) for k in keepers]),
              str(data.get("month") or ""))
    if "fan_crown" in on:
        data = files.get("fan_crown", {})
        rows = sorted((data.get("board") or {}).values(), key=lambda r: (-r.get("points", 0), -r.get("captures", 0)))
        board("fan_crown", _rows([(r.get("name", ""), r.get("points", 0)) for r in rows]), str(data.get("month") or ""))
    if "roll_call" in on:
        data = files.get("roll_call", {})
        rows = sorted((data.get("rows") or {}).values(), key=lambda r: (-r.get("count", 0), r.get("first", 0)))
        board("roll_call", _rows([(r.get("name", ""), r.get("count", 0)) for r in rows]), str(data.get("month") or ""))
    if "first_five" in on:
        data = files.get("first_five", {})
        rows = sorted((data.get("rows") or {}).values(), key=lambda r: (-r.get("points", 0), -r.get("firsts", 0)))
        board("first_five", _rows([(r.get("name", ""), r.get("points", 0)) for r in rows]),
              str(data.get("month") or ""))
    if "chat_walkers" in on:  # Walker Wins: duels, royales, team battles and cups won this month (by name only)
        data = files.get("chat_walkers", {})
        month = str(data.get("month") or "")
        # the file only starts a new month on a win, so last month's counts never show as this month's
        old = monthly.get("canopy_quiz", True) and month != community.month_of(time.time())
        rows = [] if old else sorted(
            (data.get("rows") or {}).values(), key=lambda r: (-int(r.get("month", 0)), -int(r.get("all", 0))))
        board("chat_walkers", _rows([(r.get("name", ""), r.get("month", 0)) for r in rows]), month)
    if "word_bloom" in on:
        data = files.get("word_bloom", {})
        rows = sorted((data.get("rows") or {}).values(), key=lambda r: (-r.get("leaves", 0), r.get("first", 0)))
        board("word_bloom", _rows([(r.get("name", ""), r.get("leaves", 0)) for r in rows]),
              str(data.get("month") or ""))
    if "canopy_quiz" in on:  # Canopy Quiz: points won this month (never below 0 a game), every platform's players
        data = files.get("canopy_quiz", {})
        month = str(data.get("month") or "")
        old = monthly.get("canopy_quiz", True) and month != community.month_of(time.time())
        rows = [] if old else sorted(
            (data.get("rows") or {}).values(), key=lambda r: (-int(r.get("points", 0)), r.get("first", 0)))
        board("canopy_quiz", _rows([(r.get("name", ""), r.get("points", 0)) for r in rows]), month)
    for kind in GAME_BOARDS:
        if kind in on:
            from sprigcast.stream_games import extension_rows

            data = files.get(kind, {})
            board(kind, _rows(extension_rows(data)), str(data.get("month") or ""))
    return out


def wall(at: float | None, now_mono: float, now_wall: float) -> int | None:
    """A time.monotonic() moment as whole Unix seconds (viewers count down to it themselves)."""
    return None if at is None else int(round(now_wall + (at - now_mono)))


def punish_view(menu: list[list], now: dict | None, owed: list[dict], totals: dict[str, int],
                now_mono: float, now_wall: float) -> dict:
    """Streamer Punishments for viewers: what can be bought, the one in progress, what's owed, this month's totals."""
    out: dict[str, Any] = {"menu": [[str(row[0])[:45], int(row[1]), str(row[2]), *([1] if len(row) > 3 and row[3] else [])]
                                    for row in menu][:20],
                           "owed": [[int(o.get("reps", 0)), str(o.get("name", ""))[:38], str(o.get("viewer", ""))[:25]]
                                    for o in owed][:10],
                           "month": [[str(n)[:38], int(r)] for n, r in totals.items() if int(r) > 0][:10]}
    if now:
        out["now"] = {"reps": int(now.get("reps", 0)), "name": str(now.get("name", ""))[:38],
                      "viewer": str(now.get("viewer", ""))[:25], "phase": str(now.get("phase", "")),
                      **({"at": wall(now.get("at"), now_mono, now_wall)} if now.get("phase") == "grace" else {})}
    return out


def stream_view(guard: dict, picks: list[str], pick_cost: int | None, now_mono: float, now_wall: float) -> dict:
    """Break & End Guard for viewers: when the next break comes (or the break ends), when the stream ends, the raid."""
    out: dict[str, Any] = {}
    for key in ("next_break", "break_until", "end_at"):
        at = wall(guard.get(key), now_mono, now_wall)
        if at is not None:
            out[key] = at
    if guard.get("step") not in (None, "", "stopped"):
        out["step"] = str(guard["step"])
    if guard.get("raid"):
        out["raid"] = str(guard["raid"])[:25]
    if pick_cost:
        out["pick_cost"] = int(pick_cost)
        out["picks"] = [str(p)[:25] for p in picks][:20]
    return out


def snapshot(on: set[str], files: dict[str, dict], monthly: dict[str, bool], live: dict | None = None) -> str:
    """What every viewer sees, as the JSON sent; trimmed to fit 4 KB. `live`: the "punish" and "stream" parts,
    made on the UI thread from the plugins' own state, and "bot" (bot_view) for the points board."""
    shown: dict[str, Any] = {"on": sorted(on & {*KINDS, BOT, LEVELS, GAMES}), "boards": boards(on, files, monthly)}
    for kind, part in ((BOT, "board"), (LEVELS, "levels"), (GAMES, "games_board")):
        board = ((live or {}).get("bot") or {}).get(part)
        if kind in on and board is not None:
            shown["boards"][kind] = {**board, "rows": [list(r) for r in board.get("rows") or []]}
    for key, kind in (("punish", "punishments"), ("stream", "break_guard"), ("catch", "critter_catch"),
                      ("bloom", "word_bloom"), ("storm", "acorn_toss"), ("bingo", "critter_bingo"),
                      ("acorn", "acorn_toss"), ("pond", "pond_cast"), ("starters", "chat_walkers"),
                      ("fight", "chat_walkers"),
                      ("draw", "doodle_patch"), ("wheel", "wheel_puzzle"), ("quiz", "canopy_quiz")):
        if live and kind in on and live.get(key) is not None:
            shown[key] = live[key]
    if live and live.get("faces") is not None:  # Critter Faces: a webcam tool, on while its Viewers Can Pick is
        shown["faces"] = live["faces"]
    if live and live.get("voices") is not None:  # Viewer Voices (Tools → Voices): on while its switch is
        shown["voices"] = live["voices"]
    if live and live.get("subs") and BOT in on:  # the part of their points subscribers get back, by tier
        shown["subs"] = live["subs"]
    text = json.dumps(shown, separators=(",", ":"))
    punish = shown.get("punish") or {}
    quiz_clue = (shown.get("quiz") or {}).get("clue") or {}
    if len(text) > MAX_SNAPSHOT and quiz_clue.get("text"):  # the clue's words are on stream anyway
        quiz_clue["text"] = ""
        text = json.dumps(shown, separators=(",", ":"))
    while len(text) > MAX_SNAPSHOT and any(punish.get(k) for k in ("menu", "owed", "month")):
        for k in ("month", "owed", "menu"):
            if punish.get(k):
                punish[k].pop()
        text = json.dumps(shown, separators=(",", ":"))
    while len(text) > MAX_SNAPSHOT and any(b["rows"] for b in shown["boards"].values()):
        for b in shown["boards"].values():
            if b["rows"]:
                b["rows"].pop()
        text = json.dumps(shown, separators=(",", ":"))
    return text


POND_PER_ROUND = 200
PARTNERS_ROUND_BYTES = 48 * 1024  # of partner cards in one call (the helper takes 64 KB; the rest go next round)
PARTNERS_EVERY_S = 15.0  # a partner's XP moves with every chat line: its bar is sent this often at most


FORGET_FILE = "extension-forget.json"  # Twitch ids whose journal and partner card the helper still has to let go of
FORGET_PER_ROUND = 200


def forget_viewers(ids) -> None:
    """After a reset (Critter Catch's one-time fresh start): these viewers' (as the helper names them) journals and partner cards at the
    helper go too. Kept in a file until the helper has taken it, so it also works off line or before pairing."""
    path = community.account_file(FORGET_FILE)
    old = [str(i) for i in (community.load_json(path).get("ids") or [])]
    new = [str(i) for i in ids if phone_viewers.key_of(i)]
    community.save_json(path, {"ids": sorted({*old, *new})})


def _forgotten(ids: list[str]) -> None:
    path = community.account_file(FORGET_FILE)
    left = [i for i in (community.load_json(path).get("ids") or []) if str(i) not in set(ids)]
    community.save_json(path, {"ids": left})


FIGHTERS_SHOWN = 60  # at most this many Twitch viewers get move buttons in one fight (a huge royale's rest use chat)


def fight_views(now: float) -> dict[str, dict]:
    """{Twitch id: that viewer's fight (walker_arena.fight_view, only what stays the same for the whole fight: who,
    against whom, and the moves to pick from)} for each whose critter is fighting. On the UI thread only: the arena
    isn't thread-safe. Health and turns aren't sent: they change every second or two, the link is seconds behind,
    and the stream shows them. So a row goes once a fight, and a tap means "my critter's next move"."""
    from sprigcast import walker_arena

    arena = walker_arena.ARENA
    out: dict[str, dict] = {}
    for bout in list(getattr(arena, "bouts", None) or []):
        for key in (bout.get("a"), bout.get("b")):
            uid = phone_viewers.uid_of(key)
            if not uid or uid in out or len(out) >= FIGHTERS_SHOWN:
                continue
            view = walker_arena.fight_view(arena, str(key), now)
            if view is None:
                continue
            fight = str(view.get("fight") or str(view.get("round", "")).rsplit("-", 1)[0])[:24]
            out[uid] = {"fight": fight, "you": _fighter(view.get("you")), "foe": _fighter(view.get("foe")),
                        "moves": [[str(m.get("name", ""))[:30], str(m.get("type", "Plain"))[:12],
                                   str(m.get("kind", "strike"))[:12], int(m.get("power") or 0)]
                                  for m in (view.get("moves") or [])[:4]]}
    return out


def _fighter(side: Any) -> dict:
    side = side if isinstance(side, dict) else {}
    return {"name": str(side.get("name", ""))[:25], "level": int(side.get("level") or 0),
            "types": [str(t)[:12] for t in (side.get("types") or [])[:2]]}


def partner_views() -> dict[str, dict]:
    """{Twitch id: that viewer's partner critter (partners.Partners.view)} for everyone who has one."""
    from sprigcast import partners

    out = {}
    with partners.PARTNERS.lock:  # chat XP lands on the window thread while this may run on the helper thread
        keys = [str(k) for k in partners.PARTNERS.viewers]
    for key in keys:
        if (uid := phone_viewers.uid_of(key)) and (view := partners.PARTNERS.view(key)) is not None:
            out[uid] = view
    return out


def pond_dexes(fish: dict[str, dict]) -> dict[str, dict]:
    """{Twitch id: that viewer's fish Dex (pond_game.dex_of: caught numbers as hex, how many, their longest)}."""
    from sprigcast import pond_game

    out = {}
    for key, mine in fish.items():
        if (uid := phone_viewers.uid_of(key)) and mine:
            out[uid] = pond_game.dex_of(dict(mine))
    return out


def twitch_journals(keepers: dict[str, dict]) -> dict[str, dict]:
    """Critter Catch keepers by the helper's name for them: a Twitch id, and "youtube:..." or "kick:..." while viewers
    can play from the phone app."""
    out = {}
    for key, row in keepers.items():
        if uid := phone_viewers.uid_of(key):
            out[uid] = {"name": str(row.get("name", ""))[:40], "v": str(row.get("v", "")), "g": str(row.get("g", "")),
                        "title": str(row.get("title", ""))[:40]}  # (Critter Catch milestones; "" till earned)
            if lv := caught_levels(row):
                out[uid]["lv"] = lv
    return out


def caught_levels(row: dict) -> str:
    """The level each caught critter was caught at (Briar 2026-12-26, for the phone's critter grid): two hex digits a
    critter, in number order over the critters in "v" only, "00" where none is kept. "" when no level is kept."""
    levels = row.get("lv") if isinstance(row.get("lv"), dict) else {}
    try:
        mask = int(str(row.get("v") or "0"), 16)
    except ValueError:
        return ""
    if not levels or not mask:
        return ""
    out = []
    for num in range(mask.bit_length()):
        if mask >> num & 1:
            try:
                out.append(f"{max(0, min(255, int(levels.get(str(num), 0)))):02x}")
            except (TypeError, ValueError):
                out.append("00")
    text = "".join(out)[:512]
    return text if text.strip("0") else ""


# The Chat Bot: its points board, each Twitch viewer's own place, the commands viewers can use ---------------------

_FILL = re.compile(r"\{([a-z0-9]+)(?::[^{}]*)?\}", re.IGNORECASE)
FILL_WORDS = {"user": "@you", "target": "@someone", "channel": "the streamer", "place": "Twitch"}
# Words that read like something private: a command saying them is left out of the extension (a reply is said in
# chat anyway, but a page that lists every command shouldn't be where one is found)
SECRETISH = re.compile(r"pass ?(word|code)|token|secret|api.?key|stream.?key|oauth|login|sign.?in code",
                       re.IGNORECASE)


def points_board(ranked: list[dict], unit: str, month: str) -> dict:
    """This month's points board: the top POINTS_ROWS names and what they earned this month, and when it starts
    again (the Chat Bot's board always starts again each month)."""
    rows = [[str(r.get("name", ""))[:25], int(r.get("score", 0))] for r in ranked if int(r.get("score", 0)) > 0]
    return {"rows": rows[:POINTS_ROWS], "unit": str(unit)[:20], **({"resets": next_reset(month)} if month else {})}


def twitch_ranks(ranked: list[dict], balances: dict[str, int]) -> dict[str, list[int]]:
    """{Twitch user id: [rank this month (0: not on the board), earned this month, points to spend]}, only for
    viewers kept by their Twitch id (a viewer kept by name can't be matched to who opened the extension)."""
    out: dict[str, list[int]] = {}
    for n, row in enumerate(ranked, 1):
        if uid := phone_viewers.uid_of(row.get("key")):
            out[uid] = [n, int(row.get("score", 0)), int(balances.get(row["key"], 0))]
    for key, points in balances.items():
        if (uid := phone_viewers.uid_of(key)) and uid not in out and int(points) > 0:
            out[uid] = [0, 0, int(points)]
    return out


@functools.lru_cache(maxsize=8192)
def _level(xp: int, base: int, growth: int) -> tuple[int, int, int]:
    """(level, XP into it, XP it takes) as the Chat Bot counts; kept, since most viewers' XP is the same next round."""
    from sprigcast import chat_levels

    got = chat_levels.progress(xp, {"base": base, "growth": growth})
    return got["level"], got["into"], got["next"]


def levels_view(everyone: list[dict], setting: dict) -> tuple[dict, dict[str, list[int]]]:
    """The levels board ([name, level] of the top LEVEL_ROWS, and each title with the level that gives it), and
    {Twitch user id: [place, level, XP into it, XP it takes, XP in all]}. `everyone`: chat_bot.level_standings()."""
    curve = (int(setting["base"]), int(setting["growth"]))
    board = {"rows": [[str(r["name"])[:25], _level(int(r["xp"]), *curve)[0]] for r in everyone[:LEVEL_ROWS]],
             "titles": [[int(t["level"]), str(t["title"])] for t in setting["titles"]]}
    mine = {}
    for n, row in enumerate(everyone, 1):
        if uid := phone_viewers.uid_of(row["key"]):
            mine[uid] = [n, *_level(int(row["xp"]), *curve), int(row["xp"])]
    return board, mine


def _plain_reply(text: str, unit: str) -> str:
    """A reply as a short line for the list: fill-ins as plain words ({user} "@you", {target} "@someone"; the rest
    "…"), at most COMMAND_TEXT letters."""
    words = {**FILL_WORDS, "pointsname": unit, "points": unit}
    plain = _FILL.sub(lambda m: words.get(m.group(1).lower(), "…"), str(text or ""))
    plain = " ".join(plain.split())
    return plain if len(plain) <= COMMAND_TEXT else plain[:COMMAND_TEXT - 1].rstrip() + "…"


def _levels_on(data: dict) -> bool:
    levels = data.get("levels") or {}
    return bool(data.get("enabled", True) and levels.get("enabled") and "twitch" in (levels.get("places") or ()))


def bot_commands(data: dict) -> list[list]:
    """The Chat Bot commands viewers can use on Twitch, A to Z: [name, what it says (short), "" or "subscribers" /
    "vips", points it costs]. Off, moderators-only or not on Twitch: left out; so is one that reads like something
    private. Only the fields every version of a command keeps are read (name, reply, places, who, enabled, cost)."""
    if not data.get("enabled", True):
        return []
    points = data.get("points") or {}
    unit = str(points.get("name") or "points")
    out = []
    for command in data.get("commands") or []:
        name, who = str(command.get("name") or ""), command.get("who") or "everyone"
        if (not name or not command.get("enabled", True) or who not in ("everyone", "subscribers", "vips")
                or "twitch" not in (command.get("places") or ("twitch",))):
            continue
        from sprigcast import chat_bot

        text = chat_bot.words_for(command, "twitch")
        if SECRETISH.search(text) or SECRETISH.search(name) or "{join}" in text:
            continue  # (also the raffle's !join: it only answers while a raffle is open, which says so)
        cost = int(command.get("cost") or 0)
        out.append([name[:25], _plain_reply(text, unit), "" if who == "everyone" else who, max(0, cost)])
    if points.get("enabled") and "twitch" in (points.get("places") or ()):
        out.append([str(points.get("points_word") or "points")[:25], f"Your {unit} and your place this month", "", 0])
        out.append([str(points.get("top_word") or "top")[:25], f"This month's top {unit}", "", 0])
        from sprigcast import chat_games  # (user 2026-12-17) the points games show on the Commands list too

        games = chat_games.clean(data.get("games"))
        for word, game in chat_games.words(games).items():
            if game != "accept":
                out.append([word[:25], chat_games.short(game, games, unit), "", 0])
    levels = data.get("levels") or {}
    if _levels_on(data):
        out.append([str(levels.get("level_word") or "level")[:25], "Your level, XP and title", "", 0])
    return sorted(out, key=lambda r: r[0])[:COMMAND_ROWS]


WALKER_WORDS = (  # Chat Walkers' chat words for the Commands list: (word, what it does, the setting it needs or "")
    ("jump", "Your walker hops", ""), ("wave", "Your walker waves", ""), ("dance", "Your walker dances", ""),
    ("sleep", "Your walker naps", ""), ("cheer", "Your walker cheers", ""), ("run", "Your walker dashes along", ""),
    ("guard", "Gloves up", ""), ("dodge", "Duck aside", ""), ("punch", "Throw a few jabs", ""),
    ("walker", "Which critter you walk as", ""), ("duel", "Box another walker: !duel @name", "duels"),
    ("royale", "Start a Battle Royale", "viewer_royale"), ("wins", "Your walker wins", ""),
    ("champions", "This month's top three walkers", ""),
)


def walker_commands(settings: dict) -> list[list]:
    """Chat Walkers' words viewers can type, as Commands rows (only the ones that are on). !teams and !tourney are
    the streamer's or a mod's, so they're left out like other mod-only commands."""
    on = {**{"duels": False, "royale": False, "viewer_royale": False, "chat_replies": True}, **(settings or {})}
    out = []
    for word, text, needs in WALKER_WORDS:
        if needs and not on.get(needs):
            continue
        if needs == "viewer_royale" and not on.get("royale"):
            continue
        if word in ("wins", "champions", "walker") and not on.get("chat_replies", True):
            continue
        name = str(on.get("command") or "walker").lstrip("!") if word == "walker" else word
        cost = int(on.get("viewer_royale_cost") or 0) if word == "royale" else 0
        out.append([name[:25], text, "", max(0, cost)])
    return out


def commands_text(rows: list[list]) -> str:
    """The commands as the JSON sent, trimmed to fit MAX_COMMANDS (the last ones A to Z go first)."""
    shown = {"commands": [list(r) for r in rows]}
    text = json.dumps(shown, separators=(",", ":"))
    while len(text) > MAX_COMMANDS and shown["commands"]:
        shown["commands"].pop()
        text = json.dumps(shown, separators=(",", ":"))
    return text


def bot_view(data: dict, ranked: list[dict], balances: dict[str, int], month: str,
             everyone: list[dict] | None = None, wins: list[dict] | None = None) -> dict:
    """The Chat Bot's part of a round: {"commands"}, plus {"board", "ranks"} while its points are on for Twitch,
    {"levels", "xp"} while its levels are (`everyone`: chat_bot.level_standings()), and {"games_board"} (this
    month's biggest wins, `wins`: chat_bot.games_board) while its points games are on too."""
    out: dict[str, Any] = {"commands": bot_commands(data)}
    points = data.get("points") or {}
    if data.get("enabled", True) and points.get("enabled") and "twitch" in (points.get("places") or ()):
        out["board"] = points_board(ranked, str(points.get("name") or "points"), month)
        out["ranks"] = twitch_ranks(ranked, balances)
        if (data.get("games") or {}).get("enabled") and wins is not None:
            out["games_board"] = {"rows": [[str(r.get("name", ""))[:25], int(r.get("best", 0))] for r in wins][:BOARD_ROWS],
                                  "unit": str(points.get("name") or "points")[:20],
                                  **({"resets": next_reset(month)} if month else {})}
    if _levels_on(data):
        out["levels"], out["xp"] = levels_view(everyone or [], data["levels"])
    return out


def live_bot() -> dict | None:
    """bot_view from the Chat Bot's settings and points as they are now (on the UI thread, where points change)."""
    try:
        from sprigcast import chat_bot

        ranked, balances, month = chat_bot.standings()
        data = chat_bot.load()
        return bot_view(data, ranked, balances, month, chat_bot.level_standings() if _levels_on(data) else None,
                        chat_bot.games_board("", BOARD_ROWS)["wins"])
    except Exception:  # noqa: BLE001 (the rest of the round still goes)
        log.debug("twitch extension: the chat bot's part couldn't be read", exc_info=True)
        return None


class Link:
    def __init__(self):
        self.status = "not connected: get a code from the extension's setup page"
        self._auth: str | None = None
        self._auth_read_at = 0.0
        self._auth_refused = False
        self.said_unpaired = False
        self._last_snapshot = ""
        self._last_journals: dict[str, dict] = {}
        self._last_pond: dict[str, dict] = {}  # each viewer's fish Dex as last sent (Pond Cast)
        self._last_quiz: dict[str, list[int]] = {}  # each viewer's Canopy Quiz place as last sent
        self._last_partners: dict[str, dict] = {}  # each viewer's partner critter as last sent (Starter Critters)
        self._partners_at = float("-inf")
        self._last_fights: dict[str, dict] = {}  # each fighting viewer's fight as last sent (move buttons)
        self._last_commands = ""
        self._last_ranks: dict[str, list[int]] = {}
        self._last_levels: dict[str, list[int]] = {}
        self._last_setup: dict[str, list] = {}
        self._last_share: dict | None = None  # what the helper was last told about the phone app (phone_viewers)
        self._share_at = float("-inf")
        self._setup_at = float("-inf")
        self._snapshot_at = 0.0
        self._picks_at = 0.0
        self._last_extras = ""
        self._last_pictures = ""
        self._last_schedule: dict | None = None
        self._signed_off = False  # off air, and the helper was told so (sign_off)
        self._off_at = float("-inf")
        self._schedule_at = float("-inf")
        self.acts: list[dict] = []  # what viewers did in the extension, with their names (appended on a helper thread)
        self._names: dict[str, str] = {}  # Twitch id -> name, looked up once a run
        self._acts_lock = threading.Lock()
        self.extras_at = float("-inf")
        self._busy = threading.Lock()
        self._missing: set[str] = set()  # helper paths that answered 404 (an older helper): not sent this run
        self.picks: list[dict] = []  # collected, for the plugin to apply (appended on a helper thread)
        self.link = None  # the LinkSocket while live (made on the UI thread)
        self.link_up = False  # the helper said hello on it: posts go there (read on the helper thread too)
        self._waiting = False  # the helper said picks or acts wait
        self.look_now = None  # start() sets it: a look() right away on the UI thread, not at the next 5 s tick
        self._link_off_until = 0.0  # (monotonic) no link before this: it didn't come up, the calls go as before
        self._socket_factory = None  # (tests)

    def auth(self) -> str:
        # (Mac 24/7, 2026-12-26: after a restart no pairing was read and nothing said so, all stream long) An empty
        # read isn't kept for good: it's read again each AUTH_RECHECK_S, so a store that answered late still pairs.
        if not self._auth and self._auth is not None and not self._auth_refused and time.monotonic() - self._auth_read_at >= AUTH_RECHECK_S:
            self._auth = None
        if self._auth is None:
            self._auth_read_at = time.monotonic()
            try:
                from sprigcast.app.settings_dialog import read_secret

                self._auth = read_secret(SECRET)
            except Exception:  # noqa: BLE001 (no Qt in some tests)
                self._auth = ""
            if self._auth:
                self.status = "connected"
        return self._auth

    def pair(self, code: str) -> None:
        """Swaps the setup page's code for this channel's key (on a helper thread)."""
        from sprigcast.core import workers

        typed = "".join(ch for ch in str(code or "").upper() if ch.isalnum())
        if len(typed) != 6:
            self.status = "type the 6-letter code from the extension's setup page"
            return
        self.status = "connecting…"

        def go() -> None:
            try:
                answer = _post("/v1/pair/finish", "", {"code": typed})
                auth = f"{answer['channel']}.{answer['key']}"
            except Exception as exc:  # noqa: BLE001
                log.info("twitch extension: pairing didn't work (%s)", type(exc).__name__)
                self.status = "that code didn't work: get a new one and try again"
                return
            from sprigcast.app.settings_dialog import save_secret

            save_secret(SECRET, auth)
            self._auth = auth
            self._auth_refused = False
            self._sent_nothing()
            self._setup_at = float("-inf")  # the setup page is open now: it hears right away
            self.share_soon()
            self.status = "connected"
            log.info("twitch extension: connected")

        workers.run(go, name="extension-pair")

    def forget(self) -> None:
        from sprigcast.app.settings_dialog import save_secret
        from sprigcast.core import workers

        auth = self.auth()
        save_secret(SECRET, "")
        self._auth = ""
        self.status = "not connected: get a code from the extension's setup page"
        if not auth:
            return

        def tell() -> None:  # so the extension's setup page on Twitch stops saying Connected
            try:
                _post("/v1/unpair", auth, {})
            except Exception as exc:  # noqa: BLE001 (off line, or an older helper: this computer has forgotten it anyway)
                log.info("twitch extension: the helper wasn't told about disconnecting (%s)", type(exc).__name__)

        workers.run(tell, name="extension-unpair")

    def tick(self, on: set[str], monthly: dict[str, bool], now: float | None = None, live: dict | None = None) -> None:
        """On the UI thread every few seconds while live: sends what changed, collects picks."""
        auth = self.auth()
        if not auth:
            return
        now = time.monotonic() if now is None else now
        send_snapshot = now - self._snapshot_at >= SNAPSHOT_EVERY_S
        acting = bool(on & {*ACTS_KINDS, REQUESTS})
        if self.link_up:  # the helper says when something waits: no call every few seconds
            take_picks = (bool(on & {"chat_walkers", *ACTS_KINDS, REQUESTS})
                          and (self._waiting or now - self._picks_at >= PICKS_FALLBACK_S))
        else:
            take_picks = (("chat_walkers" in on and now - self._picks_at >= PICKS_EVERY_S)
                          or (acting and now - self._picks_at >= ACTS_EVERY_S))
        if not (send_snapshot or take_picks):
            return
        if not self._busy.acquire(blocking=False):
            return  # the last round is still going: this one waits for the next tick
        if send_snapshot:
            self._snapshot_at = now
            self._signed_off = False  # live: the stream's own parts go out, and come off again when it ends
        if take_picks:
            self._picks_at = now
            self._waiting = False
        from sprigcast.core import workers

        workers.run(lambda: self._round(auth, set(on), dict(monthly), send_snapshot, take_picks, live),
                    name="extension-link")

    # The link -----------------------------------------------------------------------------------------------------

    def keep_link(self, live: bool) -> None:
        """On the UI thread each round: the link is open while live (and paired, with a helper that has it)."""
        auth = self.auth()
        paired = isinstance(auth, str) and "." in auth  # "<channel>.<key>"
        want = live and paired and time.monotonic() >= self._link_off_until
        if want and self.link is None:
            self.link = LinkSocket(self, self._socket_factory)
            self.link.start()
        elif not want and self.link is not None:
            link, self.link = self.link, None
            self.link_up = False
            link.stop()

    def _link_hello(self) -> None:
        self.link_up = True
        self._resend_all()  # anything sent while it was going down goes again, once
        self.share_soon()
        log.info("twitch extension: linked (one connection while live)")

    def _link_down(self, code: int, said_hello: bool) -> None:
        self.link_up = False
        if code == 4401:  # unpaired, or the key changed
            self.status = "not connected: get a new code from the extension's setup page"
            self._auth = ""
            self._auth_refused = True  # the helper said this key is over: not read again until paired anew
            self.keep_link(False)
        elif not said_hello and self.link is not None and self.link.tries >= LINK_TRIES:
            # an older helper (no /v1/link yet) or no internet: the calls go as before, nothing is lost
            self._link_off_until = time.monotonic() + LINK_RECHECK_S
            log.info("twitch extension: the link didn't come up (an older helper, or no internet); calls as before")
            self.keep_link(False)

    def _link_waiting(self) -> None:
        """The helper says viewers did something (UI thread): taken right away (user 2026-12-26: "the delay for
        throw anyway for it to be instant or faster"; it used to wait for the next 5 s tick, then one more for the
        act to play)."""
        self._waiting = True
        self._soon()

    def _soon(self) -> None:
        """A look() as soon as the UI thread is free (any thread)."""
        link = self.link
        if link is not None and self.look_now is not None:
            link.soon()

    def _link_post(self, path: str, body: Any, into: list | None = None) -> bool:
        """A post over the link, if it's up (any thread): True when it goes that way. With `into`, it's kept there
        and the round sends them all in one message."""
        link = self.link
        if not (self.link_up and link is not None and path in LINK_POSTS):
            return False
        text = body.decode() if isinstance(body, bytes) else json.dumps(body, separators=(",", ":"))
        if into is None:
            link.post([(path, text)])
        else:
            into.append((path, text))
        return True

    def partners_soon(self) -> None:
        """A viewer's partner just changed by their own tap: it goes with the next round, not in PARTNERS_EVERY_S."""
        self._partners_at = float("-inf")

    def schedule_due(self, now: float) -> bool:
        return "/v1/schedule" not in self._missing and now - self._schedule_at >= SETUP_EVERY_S

    def send_schedule(self, times: dict | None, now: float) -> None:
        """Next Stream's times, live or not: sent only when they changed (none: an empty schedule)."""
        self._schedule_at = now
        times = times or {"next": 0, "slots": [], "label": ""}
        auth = self.auth()
        if not auth or times == self._last_schedule or not self._busy.acquire(blocking=False):
            return
        self._last_schedule = times
        from sprigcast.core import workers

        workers.run(lambda: self._send(auth, lambda: [("/v1/schedule", times, "POST")]), name="extension-schedule")

    def tell(self, told: dict[str, str]) -> None:
        """The answers to viewers' acts, each to its viewer only (a helper thread of its own: never held up by a
        round)."""
        auth = self.auth()
        if not auth or not told or "/v1/told" in self._missing:
            return
        if self._link_post("/v1/told", {"told": dict(list(told.items())[:50])}):
            return
        from sprigcast.core import workers

        def go() -> None:
            try:
                _post("/v1/told", auth, {"told": dict(list(told.items())[:50])})
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    self._missing.add("/v1/told")
                log.info("twitch extension: an answer to viewers didn't go (%s)", exc.code)
            except Exception as exc:  # noqa: BLE001
                log.info("twitch extension: an answer to viewers didn't go (%s)", type(exc).__name__)

        workers.run(go, name="extension-told")

    def setup_due(self, now: float) -> bool:
        """Time to look at what's on in SprigCast again (setup_now), for a helper that takes it."""
        return "/v1/setup" not in self._missing and now - self._setup_at >= SETUP_EVERY_S

    def send_setup(self, parts: dict[str, list], now: float) -> None:
        """What's on in SprigCast, for the Configure page: sent only when it changed."""
        self._setup_at = now
        auth = self.auth()
        if not auth or parts == self._last_setup or not self._busy.acquire(blocking=False):
            return
        self._last_setup = parts
        from sprigcast.core import workers

        workers.run(lambda: self._send(auth, lambda: [("/v1/setup", {"parts": parts}, "POST")]), name="extension-setup")

    def forget_viewer(self, key: str) -> None:
        """Nothing of theirs counts as sent any more (the helper dropped its rows itself), and nothing is said as gone."""
        uid = key.removeprefix("twitch:")  # (the helper's name for them)
        for sent in (self._last_journals, self._last_ranks, self._last_levels, self._last_pond, self._last_quiz,
                     self._last_partners, self._last_fights, self._names):
            sent.pop(uid, None)

    def resend(self) -> None:
        """Every viewer's row goes again (who the helper gets them for just changed)."""
        self._resend_all()

    def share_soon(self) -> None:
        """The switch for the phone app was just turned (or the link came up): the helper hears on the next look."""
        self._share_at = float("-inf")
        self._last_share = None
        self._missing.discard("/v1/share")  # (an older helper may have been updated since)

    def send_share(self, now: float) -> None:
        """Viewers playing from the phone app, live or not: the helper is told when the switch or the streamer's names
        change, and again when the link opens. Nothing at all goes from a SprigCast that never turned it on."""
        if now - self._share_at < SETUP_EVERY_S or "/v1/share" in self._missing:
            return
        auth = self.auth()
        if not auth:
            return
        self._share_at = now
        body = phone_viewers.share_body()
        if body == self._last_share or not (body["on"] or phone_viewers.told_on()):
            return
        if not self._busy.acquire(blocking=False):
            self._share_at = float("-inf")  # a call is going: the next look tries again
            return
        self._last_share = body
        from sprigcast.core import workers

        def took() -> None:  # (after the call went through)
            if "/v1/share" not in self._missing:
                phone_viewers.told(body["on"])

        workers.run(lambda: self._send(auth, lambda: [("/v1/share", body, "POST"), ("local:shared", took, "CALL")]),
                    name="extension-share")

    @staticmethod
    def _files() -> dict[str, dict]:
        """The plugins' own files the boards are made from (read on the helper thread)."""
        files = {kind: community.load_json(community.account_file(name)) for kind, name in
                 (("critter_catch", "critter-catch.json"), ("fan_crown", "fan_crown.json"),
                  ("roll_call", "roll_call.json"), ("first_five", "first_five.json"),
                  ("word_bloom", "word_bloom.json"), ("chat_walkers", "chat-walkers-wins.json"),
                  ("canopy_quiz", "canopy_quiz-wins.json"),
                  *((kind, f"{kind}.json") for kind in GAME_BOARDS))}
        if not community.in_season(files["critter_catch"]):  # (user 2026-12-25) all start as new: an older
            files["critter_catch"] = {}  # file's catches aren't shown (Critter Catch empties it when it loads)
        return files

    def sign_off_due(self, now: float) -> bool:
        """Off air, and the helper may still hold the stream's last moments (once after each stream, and once after
        SprigCast opens, in case it was closed in the middle of one)."""
        return not self._signed_off and now - self._off_at >= SETUP_RETRY_S

    def sign_off(self, on: set[str], monthly: dict[str, bool], bot: dict | None, now: float) -> None:
        """(user 2026-12-25: offline, the panel still said "Next stop" with last stream's raid) What viewers see is
        sent once more without anything that was only true during the stream: the boards stay, the raid, the break
        and end times, the critter to catch, the game in progress and the like go."""
        auth = self.auth()
        if not auth or not self._busy.acquire(blocking=False):
            return  # a call is going: the next look tries again
        self._off_at = now
        self._signed_off = True
        from sprigcast.core import workers

        def jobs() -> list:
            text = snapshot(on, self._files(), monthly, {"bot": bot} if bot is not None else None)
            if text == self._last_snapshot:
                return []
            self._last_snapshot = text
            return [("/v1/snapshot", text.encode(), "POST")]

        workers.run(lambda: self._send(auth, jobs), name="extension-sign-off")

    def jobs(self, on: set[str], monthly: dict[str, bool], send_snapshot: bool, take_picks: bool,
             live: dict | None = None) -> list:
        """What this round sends: the plugins' files are read here, on the helper thread."""
        jobs: list = []
        if send_snapshot:
            files = self._files()
            jobs += self._forget_jobs(files["critter_catch"].get("keepers") or {})
            text = snapshot(on, files, monthly, live)
            if text != self._last_snapshot:
                self._last_snapshot = text
                jobs.append(("/v1/snapshot", text.encode(), "POST"))
            if "critter_catch" in on:
                journals = twitch_journals(files["critter_catch"].get("keepers") or {})
                changed = {uid: row for uid, row in journals.items() if self._last_journals.get(uid) != row}
                if changed:
                    self._last_journals = journals
                    jobs.append(("/v1/journals", {"keepers": changed}, "POST"))
            bot = (live or {}).get("bot")
            if bot is not None:
                jobs += self._bot_jobs(bot)
            if {"acorn_toss", "critter_catch", "critter_memes", "doodle_patch"} & on:  # Pouches (saved snaps and drawing turns too), medals, Stamp Cards
                from sprigcast import acorn_extras

                rows = acorn_extras.twitch_rows(acorn_extras.take_changed(ACORN_PER_ROUND),
                                                int((live or {}).get("stamp_goal") or 5))
                if rows:
                    jobs.append(("/v1/points", {"viewers": {}, "acorn": rows}, "POST"))
            if "pond_cast" in on and (pond := _loaded("pond_cast")) is not None:  # each viewer's own fish Dex
                try:
                    dexes = pond_dexes(dict(pond._log().fish))
                except Exception:  # noqa: BLE001 (the Log changed under us: the next round reads it again)
                    dexes = self._last_pond
                changed = dict(list((uid, row) for uid, row in dexes.items() if self._last_pond.get(uid) != row)[:POND_PER_ROUND])
                if changed:
                    self._last_pond = {**self._last_pond, **changed}
                    jobs.append(("/v1/points", {"viewers": {}, "pond": changed}, "POST"))
            if "chat_walkers" in on and time.monotonic() - self._partners_at >= PARTNERS_EVERY_S:
                self._partners_at = time.monotonic()  # each viewer's partner critter, its level and bar
                try:
                    views = partner_views()
                except Exception:  # noqa: BLE001 (the record changed under us: the next round reads it again)
                    views = self._last_partners
                changed, size = {}, 0  # a card with its moves is up to 800 bytes: a round's rows fit one call
                for uid, row in views.items():
                    if self._last_partners.get(uid) == row:
                        continue
                    size += len(json.dumps(row, separators=(",", ":"))) + len(uid) + 4
                    if size > PARTNERS_ROUND_BYTES or len(changed) >= POND_PER_ROUND:
                        break
                    changed[uid] = row
                if changed:
                    self._last_partners = {**self._last_partners, **changed}
                    jobs.append(("/v1/points", {"viewers": {}, "partners": changed}, "POST"))
            fights = (live or {}).get("fights")
            if fights is not None:  # each fighting viewer's own fight (move buttons); None once it's over
                changed = {uid: row for uid, row in fights.items() if self._last_fights.get(uid) != row}
                changed.update({uid: None for uid in self._last_fights if uid not in fights})
                if changed:
                    self._last_fights = dict(fights)
                    jobs.append(("/v1/points", {"viewers": {}, "fights": changed}, "POST"))
            quiz = (live or {}).get("quiz_viewers")
            if quiz is not None:  # Canopy Quiz: each Twitch viewer's own place this game and this month
                changed = self._changed(quiz, self._last_quiz, [0] * 4, RANKS_PER_ROUND)
                if changed:
                    jobs.append(("/v1/points", {"viewers": {}, "quiz": changed}, "POST"))
            extras = (live or {}).get("extras")
            if extras is not None:
                text = extras_text(extras)
                if text != self._last_extras:
                    self._last_extras = text
                    jobs.append(("/v1/extras", text.encode(), "POST"))
            pictures = (live or {}).get("pictures")
            if pictures is not None:
                text = pictures_text(pictures, (live or {}).get("meme_pictures"))
                if text != self._last_pictures:
                    self._last_pictures = text
                    jobs.append(("/v1/pictures", text.encode(), "POST"))
        if take_picks:
            jobs.append(("/v1/picks", None, "GET"))
        return jobs

    def _forget_jobs(self, keepers: dict) -> list:
        """What a reset wiped (forget_viewers) goes at the helper too: an empty journal and no partner card, for
        each viewer who hasn't got a new one since. The ids leave the file once the helper took the round."""
        ids = [str(i) for i in (community.load_json(community.account_file(FORGET_FILE)).get("ids") or [])][:FORGET_PER_ROUND]
        if not ids:
            return []
        try:
            have_partner = set(partner_views())
        except Exception:  # noqa: BLE001 (the record changed under us: the next round reads it again)
            return []
        have_journal = set(twitch_journals(keepers))
        jobs: list = []
        journals = {uid: {"name": "", "v": "", "g": "", "title": ""} for uid in ids if uid not in have_journal}
        partners_gone = {uid: None for uid in ids if uid not in have_partner}
        if journals:
            jobs.append(("/v1/journals", {"keepers": journals}, "POST"))
        if partners_gone:
            jobs.append(("/v1/points", {"viewers": {}, "partners": partners_gone}, "POST"))
        for uid in ids:
            self._last_journals.pop(uid, None)
            self._last_partners.pop(uid, None)
        jobs.append(("local:forgotten", lambda: _forgotten(ids), "CALL"))
        return jobs

    def _bot_jobs(self, bot: dict) -> list:
        """The Chat Bot's commands if they changed, and the Twitch viewers' points and levels that changed, in one
        call (at most RANKS_PER_ROUND and LEVELS_PER_ROUND a round; a viewer gone from the ledger is sent as zeros,
        which the helper drops). A helper from before levels takes the points and leaves the levels."""
        jobs: list = []
        text = commands_text(bot.get("commands") or [])
        if text != self._last_commands:
            self._last_commands = text
            jobs.append(("/v1/commands", text.encode(), "POST"))
        points = self._changed(bot.get("ranks") or {}, self._last_ranks, [0] * 3, RANKS_PER_ROUND)
        levels = self._changed(bot.get("xp") or {}, self._last_levels, [0] * 5, LEVELS_PER_ROUND)
        if points or levels:
            jobs.append(("/v1/points", {"viewers": points, **({"levels": levels} if levels else {})}, "POST"))
        return jobs

    @staticmethod
    def _changed(rows: dict[str, list[int]], last: dict[str, list[int]], gone: list[int], most: int) -> dict:
        """The rows to send now, kept in `last` as sent."""
        changed = {uid: row for uid, row in rows.items() if last.get(uid) != row}
        changed.update({uid: list(gone) for uid in last if uid not in rows})
        batch = dict(list(changed.items())[:most])
        for uid, row in batch.items():
            if row == gone:
                last.pop(uid, None)
            else:
                last[uid] = row
        return batch

    def _sent_nothing(self) -> None:
        """Everything goes again next round (after pairing, or a round that didn't go through)."""
        self._resend_all()
        self._signed_off = False  # (tried again SETUP_RETRY_S after the last try)
        self._setup_at = time.monotonic() + SETUP_RETRY_S - SETUP_EVERY_S  # (off air too, so not every few seconds)
        self._share_at = self._setup_at

    def _resend_all(self) -> None:
        """What viewers see goes again next round (the link came up: a post or two may have been lost on the
        last one as it went down)."""
        self._last_snapshot, self._last_journals, self._last_commands, self._last_ranks = "", {}, "", {}
        self._last_levels, self._last_setup = {}, {}
        self._last_share = None
        self._last_pond = {}
        self._last_quiz = {}
        self._last_partners, self._partners_at = {}, float("-inf")
        self._last_fights = {}
        from sprigcast import acorn_extras

        acorn_extras.mark_all()
        self._last_extras, self._last_schedule, self._last_pictures = "", None, ""

    def _round(self, auth: str, on: set[str], monthly: dict[str, bool], send_snapshot: bool,
               take_picks: bool, live: dict | None = None) -> None:
        self._send(auth, lambda: self.jobs(on, monthly, send_snapshot, take_picks, live))

    def _send(self, auth: str, jobs) -> None:
        """On the helper thread, holding _busy: jobs() made and sent, and what the helper said kept in `status`."""
        linked: list[tuple[str, str]] = []  # this round's posts over the link: one message
        try:
            todo = list(jobs())
            # A round with a CALL (the reset's clean-up) goes by plain calls: the CALL may only run once the helper
            # really took the posts before it, and over the link they're only queued (Heather, 2026-12-25).
            by_link = not any(method == "CALL" for _path, _body, method in todo)
            for path, body, method in todo:
                if path in self._missing:
                    continue
                if method == "CALL":  # (reached only when every call before it went through)
                    body()
                    continue
                if by_link and method == "POST" and self._link_post(path, body, linked):
                    continue
                try:
                    answer = _post(path, auth, body, method)
                except urllib.error.HTTPError as exc:
                    if exc.code != 404 or path in ("/v1/snapshot", "/v1/picks"):
                        raise
                    # An older helper without this part (Dew, build 16: "the helper answered 404": the Chat Bot's
                    # commands and points came after it was put up): the rest still goes, this part waits.
                    self._missing.add(path)
                    log.info("twitch extension: the helper doesn't take %s yet (it needs an update); the rest goes",
                             path)
                    continue
                if path == "/v1/picks":
                    picked = [p for p in answer.get("picks") or [] if isinstance(p, dict)]
                    unnamed = {str(p.get("user")) for p in picked if not p.get("name") and str(p.get("user", "")).isdigit()}
                    if unnamed:  # a starter picked by a viewer the helper has no name for yet
                        names = self.names_of(unnamed)
                        for p in picked:
                            p["name"] = p.get("name") or names.get(str(p.get("user"))) or ""
                    self.picks.extend(picked)
                    del self.picks[:-200]
                    acts = [a for a in answer.get("acts") or [] if isinstance(a, dict) and phone_viewers.key_of(a.get("user"))]
                    acts = [phone_viewers.cleaned(a) for a in acts]
                    if acts:
                        names = self.names_of({str(a["user"]) for a in acts if str(a["user"]).isdigit()})
                        from sprigcast import extension_perks

                        tiers = extension_perks.tiers({str(a["user"]) for a in acts if str(a["user"]).isdigit()})  # asked of Twitch here
                        for a in acts:
                            sent = a.get("name") if a.get("from") == "phone" else ""  # (from their signed-in pass)
                            a["name"] = names.get(str(a["user"])) or str(sent or "")[:40] or "A viewer"
                            a["tier"] = tiers.get(str(a["user"]), 0)
                            if a.get("kind") == "drawing":  # Doodle Patch: its picture waits at the helper on its own
                                a["picture"] = self.drawing(auth, str(a.get("id", "")))
                        with self._acts_lock:
                            self.acts.extend(acts)
                            del self.acts[:-300]
                        self._soon()  # played now, not at the next tick
            if linked and self.link is not None:
                self.link.post(linked)
            self.status = "connected" if not self._missing - {"/v1/setup", "/v1/share"} else \
                "connected (the extension's helper needs an update for the Chat Bot's commands and points)"
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                self.status = "not connected: get a new code from the extension's setup page"
                self._auth = ""
                self._auth_refused = True  # the helper said this key is over: not read again until paired anew
            else:
                self.status = f"connected, but the helper answered {exc.code}"
                log.info("twitch extension: the helper answered %s", exc.code)
            self._sent_nothing()
        except Exception as exc:  # noqa: BLE001
            log.info("twitch extension: couldn't reach the helper (%s)", type(exc).__name__)
            self.status = "connected, but the helper couldn't be reached"
            self._sent_nothing()
        finally:
            self._busy.release()
            if self._waiting:  # more came in while this round ran
                self._soon()


    @staticmethod
    def drawing(auth: str, drawing_id: str) -> str:
        """A viewer's drawing (Doodle Patch), taken from the helper, which lets go of it then: its data URL, or ""."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,32}", drawing_id):
            return ""
        try:
            got = _post(f"/v1/drawing?id={drawing_id}", auth, None, "GET")
        except Exception as exc:  # noqa: BLE001 (it's said to the viewer as a drawing that couldn't be read)
            log.info("twitch extension: a drawing couldn't be fetched (%s)", type(exc).__name__)
            return ""
        url = got.get("picture")
        return url if isinstance(url, str) and len(url) <= 32 * 1024 else ""

    def take_acts(self) -> list[dict]:
        with self._acts_lock:
            acts, self.acts = self.acts, []
        return acts

    def names_of(self, uids: set[str]) -> dict[str, str]:
        """Twitch id -> name, on the helper thread: the Chat Bot's points and Critter Catch know most viewers;
        the rest are asked of Twitch once (kept for the run)."""
        out = {u: self._names[u] for u in uids if u in self._names}
        todo = [u for u in uids if u not in out]
        if todo:
            try:
                from sprigcast import chat_bot

                ledger = chat_bot._ledger()["viewers"]
                for u in list(todo):
                    row = ledger.get(f"twitch:{u}")
                    if row and row.get("name"):
                        out[u] = self._names[u] = str(row["name"])[:40]
            except Exception:  # noqa: BLE001 (no points file yet)
                pass
            todo = [u for u in todo if u not in out]
        if todo and (cc := _loaded("critter_catch")) is not None:
            for u in list(todo):
                row = cc.JOURNAL.keepers.get(f"twitch:{u}")
                if row and row.get("name"):
                    out[u] = self._names[u] = str(row["name"])[:40]
            todo = [u for u in todo if u not in out]
        if todo:
            try:
                from urllib.parse import urlencode

                from sprigcast.output import twitch_auth

                query = urlencode([("id", u) for u in todo[:100]])
                for row in twitch_auth.helix_get(lambda _uid: f"/users?{query}").get("data") or []:
                    out[str(row["id"])] = self._names[str(row["id"])] = str(row.get("display_name") or row.get("login"))[:40]
            except Exception as exc:  # noqa: BLE001 (not signed in to Twitch: "A viewer")
                log.info("twitch extension: viewers' names couldn't be looked up (%s)", type(exc).__name__)
        return out


def extras_text(extras: dict) -> str:
    """The lists viewers pick from, as the JSON sent, trimmed to fit MAX_EXTRAS (quotes go first, then memes'
    pictures)."""
    shown = {k: v for k, v in extras.items() if v is not None}
    text = json.dumps(shown, separators=(",", ":"))
    for key in ("quotes", "memes"):
        while len(text) > MAX_EXTRAS and shown.get(key):
            if key == "memes":
                if not shown["memes"].get("pics"):
                    break
                shown["memes"]["pics"].pop()
            else:
                shown["quotes"].pop()
            text = json.dumps(shown, separators=(",", ":"))
    return text


def pictures_text(pictures: dict[str, str], memes: dict[str, str] | None = None) -> str:
    """Acorn Toss's own throwables' small pictures (and Critter Memes' own, under "memes") as the JSON sent, the last
    left out past MAX_PICTURES: both count toward the one limit, throwables first."""
    out: dict[str, dict[str, str]] = {"throws": {}}
    if memes:
        out["memes"] = {}
    size = 40
    for into, given in (("throws", pictures), ("memes", memes or {})):
        for key, url in given.items():
            if size + len(key) + len(url) + 8 > MAX_PICTURES:
                break
            out[into][key] = url
            size += len(key) + len(url) + 8
    return json.dumps(out, separators=(",", ":"))


def _link_url(auth: str) -> str:
    channel = auth.split(".", 1)[0]
    return EBS.replace("https://", "wss://", 1).replace("http://", "ws://", 1) + f"/v1/link?channel={channel}"


class LinkSocket:
    """The link's one WebSocket (UI thread): opened with the key in its Authorization header (never the URL), then a
    round's posts in one message; a ping every LINK_PING_S; again with a growing, jittered wait when it drops. Posts
    may come from the helper thread: they're handed to the UI thread."""

    def __init__(self, owner: Link, factory=None):
        from PySide6.QtCore import QObject, QTimer, Signal

        class _Relay(QObject):
            out = Signal(str)
            soon = Signal()

        self.owner = owner
        self._factory = factory
        self.socket = None
        self.tries = 0  # opens in a row without a hello
        self._hello = False
        self._wanted = False
        self._wait = LINK_FIRST_WAIT_S
        self._up_at = 0.0
        self._heard_at = 0.0
        self._relay = _Relay()
        self._relay.out.connect(self._send_text)  # queued when emitted from another thread
        from PySide6.QtCore import Qt

        self._relay.soon.connect(self._look, Qt.ConnectionType.QueuedConnection)  # never inside the socket's own call
        self._retry = QTimer(singleShot=True)
        self._retry.timeout.connect(self._open)
        self._ping = QTimer(interval=LINK_PING_S * 1000)
        self._ping.timeout.connect(self._send_ping)

    def soon(self) -> None:
        self._relay.soon.emit()

    def _look(self) -> None:
        look = self.owner.look_now
        if look is not None:
            look()

    def start(self) -> None:
        self._wanted = True
        self._open()

    def _open(self) -> None:
        if not self._wanted:
            return
        self._drop_socket()
        if self._factory is not None:
            socket = self._factory()
        else:
            from PySide6.QtWebSockets import QWebSocket

            socket = QWebSocket()
        from PySide6.QtCore import QUrl
        from PySide6.QtNetwork import QNetworkRequest

        self.socket = socket
        self._hello = False
        self.tries += 1
        socket.connected.connect(lambda s=socket: self._connected(s))
        socket.disconnected.connect(lambda s=socket: self._closed(s))
        socket.textMessageReceived.connect(lambda text, s=socket: self._text(s, text))
        auth = self.owner.auth()
        request = QNetworkRequest(QUrl(_link_url(auth)))
        request.setRawHeader(b"Authorization", f"Bearer {auth}".encode())
        request.setRawHeader(b"User-Agent", b"SprigCast")
        socket.open(request)

    def _connected(self, socket) -> None:
        if socket is self.socket:
            self._heard_at = time.monotonic()
            self._ping.start()

    def _text(self, socket, text: str) -> None:
        if socket is not self.socket:
            return
        self._heard_at = time.monotonic()
        if text == "pong":
            return
        try:
            message = json.loads(text)
        except ValueError:
            return
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "hello":
            self._hello, self.tries, self._up_at = True, 0, time.monotonic()
            self.owner._link_hello()
        elif kind == "waiting":
            self.owner._link_waiting()
        elif kind == "error":
            log.info("twitch extension: the helper didn't take %s over the link (%s)",
                     str(message.get("path") or "the key")[:30], message.get("status") or message.get("error"))

    def _closed(self, socket) -> None:
        if socket is not self.socket:
            return
        raw = socket.closeCode() if hasattr(socket, "closeCode") else 0
        code = int(getattr(raw, "value", raw))  # a real QWebSocket gives a CloseCode enum
        said_hello = self._hello
        if self._up_at and time.monotonic() - self._up_at >= 2 * LINK_PING_S:
            self._wait = LINK_FIRST_WAIT_S  # it stayed up a while: the wait starts over
        self._up_at = 0.0
        self._drop_socket()
        self.owner._link_down(code, said_hello)
        if not self._wanted:
            return
        if code == 4409:
            log.info("twitch extension: another SprigCast with this channel's key took the link")
            self._wait = LINK_MOST_WAIT_S  # don't fight over it: the other one keeps it, this one asks rarely
        wait = self._wait * random.uniform(0.8, 1.2)
        self._wait = min(self._wait * 2, LINK_MOST_WAIT_S)
        self._retry.start(int(wait * 1000))

    def _send_ping(self) -> None:
        socket = self.socket
        if socket is None:
            return
        if self._heard_at and time.monotonic() - self._heard_at > 2 * LINK_PING_S + 5:
            log.info("twitch extension: no answer on the link, connecting again")  # (after sleep or a new network)
            self._closed(socket)
            return
        socket.sendTextMessage("ping")

    def post(self, items: list[tuple[str, str]]) -> None:
        """(path, body text) pairs, sent in one message (any thread)."""
        message = {"type": "posts", "items": [{"path": path, "body": text} for path, text in items]}
        self._relay.out.emit(json.dumps(message, separators=(",", ":")))

    def _send_text(self, text: str) -> None:
        if self.socket is not None and self._hello:
            self.socket.sendTextMessage(text)

    def _drop_socket(self) -> None:
        self._ping.stop()
        socket, self.socket = self.socket, None
        if socket is not None:
            for signal in (socket.connected, socket.disconnected, socket.textMessageReceived):
                with contextlib.suppress(RuntimeError, TypeError):  # (none left to let go of)
                    signal.disconnect()
            socket.close()
            if hasattr(socket, "deleteLater"):
                socket.deleteLater()

    def stop(self) -> None:
        self._wanted = False
        self._retry.stop()
        self._drop_socket()


LINK = Link()


# Each round, from SprigCast's own timer (not a plugin's: a streamer without Chat Walkers pairs in Settings →
# Connections, and the link sends while paired with or without a Chat Walkers leaf) ----------------------------


def _loaded(kind: str):
    """The plugin's module as SprigCast loaded it (its added copy), or None. Never `sprigcast.store.<kind>`: importing
    that ran a second copy of the plugin beside the loaded one, with its own timer and state (PC live 2026-12-07:
    "break guard: viewer raid picks open" said twice, by sprigcast_plugin_break_guard and sprigcast.store.break_guard),
    so breaks, ads, the ending and raid picks could each run twice."""
    import sys

    from sprigcast.core.source import source_class

    try:
        return sys.modules.get(source_class(kind).__module__)
    except Exception:  # noqa: BLE001 (not loaded: its tab shows nothing)
        return None


def faces_view(view: dict, now_wall: float) -> dict:
    """Critter Faces for the Face & Voice page, kept small: names and pictures are in the zip (faces.json), so only
    each filter's Bits (0: free), the one on now [id, by, ends], when the next free pick can go on, and whether the
    camera is showing. "ready" is a time, not a countdown, so the snapshot doesn't change every second."""
    on = view.get("on")
    ready = int(now_wall + int(view.get("wait") or 0)) if view.get("wait") else 0
    if ready and abs(ready - _FACES_READY[0]) <= 1:  # (Marigold) "wait" is rounded up: a second either way is the same
        ready = _FACES_READY[0]
    _FACES_READY[0] = ready
    return {"b": [[str(row[0]), int(row[3])] for row in view.get("faces") or []][:80],
            "on": [str(on[0]), str(on[1])[:40], int(on[2])] if on else None,
            "ready": ready, "shown": bool(view.get("shown", True))}


_FACES_READY = [0]


def voices_view(view: dict) -> dict:
    """Viewer Voices for the Face & Voice page's Voices tab, kept small: names, groups and pictures are in the zip
    (voices.json), so only each voice's Bits (0: free), the one on now [id, by, ends] and how many wait their turn.
    Voices queue (one after another), so a pick while one is on waits instead of being refused."""
    on = view.get("on")
    return {"b": [[str(row[0]), int(row[5])] for row in view.get("voices") or []][:80],
            "on": [str(on[0]), str(on[1] or "")[:40], int(on[2])] if on else None,
            "waiting": int(view.get("waiting") or 0)}


def live_parts(found: dict[str, dict]) -> dict:
    """Streamer Punishments' and Break & End Guard's state now, for the extension's tabs (only those added)."""
    now_mono, now_wall = time.monotonic(), time.time()
    out: dict = {}
    if "punishments" in found and (p := _loaded("punishments")) is not None:
        settings = {**p.PunishmentsSource.defaults, **found["punishments"]}
        out["punish"] = punish_view(p.extension_menu(settings), p.TRACK.now, list(p.TRACK.owed), dict(p.TRACK.totals),
                                    now_mono, now_wall)
        if boosts := p.extension_boosts(settings):  # and SprigCast's own ones for Bits
            out["punish"]["boosts"] = boosts
    from sprigcast.extension_acts import faces

    if (f := faces()) is not None:  # Critter Faces: a tool on the webcam, never in `found`
        try:
            view = f.extension_view(f.settings())
        except Exception:  # noqa: BLE001 (the page waits for the next round)
            log.info("twitch extension: the face filters couldn't be read", exc_info=True)
            view = None
        if view:
            out["faces"] = faces_view(view, now_wall)
    try:
        from sprigcast import voice_viewers

        voice = voice_viewers.extension_view(now_wall)
    except Exception:  # noqa: BLE001 (the page waits for the next round)
        log.info("twitch extension: viewer voices couldn't be read", exc_info=True)
        voice = None
    if voice:
        out["voices"] = voices_view(voice)
    if "break_guard" in found and (b := _loaded("break_guard")) is not None:
        settings = {**b.BreakGuardSource.defaults, **found["break_guard"]}
        g = b.GUARD
        with g.lock:
            guard = {"next_break": g.next_break if g.break_until is None else None, "break_until": g.break_until,
                     "end_at": g.end_at if not g.ended else None, "step": g.finish_step, "raid": g.raiding}
            picks = list(g.picks)
        cost = int(settings.get("raid_pick_cost", 500) or 500) if settings.get("viewer_raid_picks", False) else None
        out["stream"] = stream_view(guard, picks, cost, now_mono, now_wall)
    if "chat_walkers" in found:  # whose critters are fighting now: their pages show move buttons
        try:
            out["fights"] = fight_views(now_mono)
        except Exception:  # noqa: BLE001 (a fight changed shape under us: the next round reads it again)
            log.info("twitch extension: the fights couldn't be read", exc_info=True)
            out["fights"] = {}
        if out["fights"]:
            # in the snapshot: only these pages ask for their fight, once each time its id changes
            out["fight"] = {"id": next(iter(out["fights"].values()))["fight"], "in": sorted(out["fights"])}
    if "critter_catch" in found and (c := _loaded("critter_catch")) is not None:
        settings = {**c.CritterCatchSource.defaults, **found["critter_catch"]}
        if settings.get("extension_button", True) and (view := c.extension_view(now_mono, now_wall, settings)) is not None:
            if isinstance(view.get("shop"), dict):
                view = {**view, "shop": _shop_short(view["shop"])}
            out["catch"] = view
        elif settings.get("extension_button", True) and (shop := c.extension_shop(settings)):
            out["shop"] = _shop_short(shop)  # no critter out: the Basket shop card still shows (bag, prices, Bits packs)
    if "word_bloom" in found and (w := _loaded("word_bloom")) is not None:
        out["bloom"] = w.extension_view(now_mono, now_wall)
    if "acorn_toss" in found and (a := _loaded("acorn_toss")) is not None:
        out["storm"] = a.storm_view({**a.AcornTossSource.defaults, **found["acorn_toss"]}, now_mono)
        out["acorn"] = a.extension_view(found["acorn_toss"], now_mono)
        out["stamp_goal"] = out["acorn"].get("stamps", {}).get("goal", 5)
    if "critter_bingo" in found and (b := _loaded("critter_bingo")) is not None:
        out["bingo"] = b.extension_view(now_mono, now_wall)
    if "pond_cast" in found and (pc := _loaded("pond_cast")) is not None and hasattr(pc, "extension_boosts"):
        pond_settings = {**pc.PondCastSource.defaults, **found["pond_cast"]}
        out["pond"] = {"boosts": pc.extension_boosts(pond_settings)}
        if hasattr(pc, "extension_shop"):  # the bait shop: [id, Leaves each] (names and what each does are in the zip)
            out["pond"]["bait"] = [[str(row[0]), int(row[2])] for row in pc.extension_shop(pond_settings).get("items") or []][:12]
    if "wheel_puzzle" in found and (wh := _loaded("wheel_puzzle")) is not None:
        out["wheel"] = wh.extension_view(now_mono, now_wall)
    if "doodle_patch" in found and (dp := _loaded("doodle_patch")) is not None:  # the Draw page's prices
        out["draw"] = dp.extension_view(found["doodle_patch"])
    if "canopy_quiz" in found and (cq := _loaded("canopy_quiz")) is not None:  # the Quiz page, and each viewer's place
        out["quiz"] = cq.extension_view(now_mono, now_wall)
        out["quiz_viewers"] = cq.extension_viewers()
    if found.get("chat_walkers", {}).get("starters", True) and "chat_walkers" in found:
        from sprigcast import partners  # Starter Critters: the three a viewer picks their first from

        out["starters"] = partners.starters()
    from sprigcast import extension_perks

    out["subs"] = extension_perks.shown()
    return out


def extras_now(found: dict[str, dict]) -> dict:
    """The lists viewers pick from (on the UI thread): Viewer Requests, Acorn Toss's throwables, Critter Memes'
    pictures, the Chat Bot's latest quotes."""
    from sprigcast import viewer_requests

    out: dict[str, Any] = {"requests": [[i["id"], i["name"], i["cost"]] for i in viewer_requests.items("twitch")] or None}
    if "acorn_toss" in found and (a := _loaded("acorn_toss")) is not None:
        out["throws"] = a.menu(found["acorn_toss"])
    if "critter_memes" in found and (m := _loaded("critter_memes")) is not None:
        out["memes"] = m.menu(found["critter_memes"])
    try:
        from sprigcast import chat_quotes

        rows = chat_quotes.listing("", 0, QUOTES_SENT, newest_first=True).get("quotes") or []
        out["quotes"] = [[int(r["id"]), str(r["text"])[:300], str(r.get("game") or "")[:40], str(r.get("at") or "")[:10]]
                         for r in rows] or None
    except Exception:  # noqa: BLE001 (no quote book yet)
        out["quotes"] = None
    return out


# What's on in SprigCast, for the streamer's Configure page (user 2026-12-23: "let them know its disabled until they
# install the plugin or turn on chatbot points or level ... along with other redemptions") ------------------------

STORE_NAMES = {"break_guard": "Break & End Guard", "punishments": "Streamer Punishments", "chat_walkers": "Chat Walkers",
               "critter_catch": "Critter Catch", "fan_crown": "Fan Crown", "roll_call": "Roll Call",
               "first_five": "First Five", "word_bloom": "Word Bloom", "next_stream": "Next Stream",
               "acorn_toss": "Acorn Toss", "critter_memes": "Critter Memes", "critter_bingo": "Critter Bingo",
               "tier_vote": "Tier Vote", "picture_peek": "Picture Peek", "letter_race": "Letter Race",
               "pond_cast": "Pond Cast", "doodle_patch": "Doodle Patch", "wheel_puzzle": "Lucky Leaf Wheel",
               "canopy_quiz": "Canopy Quiz"}
SPENDS = ("acorn_toss", "critter_memes", "doodle_patch", REQUESTS)  # viewers spend Chat Bot points on these
REDEEMED = ("punishments", "fan_crown", "roll_call", "first_five")  # viewers use these with Twitch channel points only


def setup_of(found: dict[str, dict], installed: set[str], bot: dict, commands: int, signed_in: bool,
             requests: int = 0, quotes: int = 0) -> dict[str, list]:
    """{part: [on, words]} for each switch on the Configure page. Off: the step that turns it on. On: "" or what's
    left off in it. `found`: the plugins in the garden with their settings; `bot`: the Chat Bot's settings;
    `commands`: how many of its commands viewers can use on Twitch."""
    out: dict[str, list] = {}
    for kind, name in STORE_NAMES.items():
        settings = found.get(kind)
        if settings is None:
            out[kind] = [False, "Installed, but not in use yet. Add it to a bloom." if kind in installed else
                         f"Not installed. Add {name} in Tools › Plugins › Store."]
        elif kind in REDEEMED and not signed_in:
            out[kind] = [False, "Sign in to Twitch in SprigCast, so viewers can redeem it."]
        else:
            out[kind] = [True, ""]
    if out["punishments"][0] and not (str(found["punishments"].get("effects", "")).strip()
                                      or str(found["punishments"].get("exercises", "")).strip()):
        out["punishments"] = [False, "Nothing to redeem yet. Add an effect or exercise in its settings."]
    if out["break_guard"][0] and not found["break_guard"].get("viewer_raid_picks", False):
        out["break_guard"][1] = "Raid suggestions for channel points are off in its settings."
    if out["critter_catch"][0]:
        if not found["critter_catch"].get("jar_rewards", True):
            out["critter_catch"][1] = "Baskets for channel points are off in its settings."
        elif not signed_in:
            out["critter_catch"][1] = "Sign in to Twitch in SprigCast, so viewers can redeem Baskets."
    if out["critter_catch"][0]:
        out["catch_button"] = [True, ""] if found["critter_catch"].get("extension_button", True) else \
            [False, "The Catch button is off. Turn on Catch Button In the Twitch Extension in Critter Catch's settings."]
    else:
        out["catch_button"] = [False, "Needs Critter Catch. " + out["critter_catch"][1]]
    if out["next_stream"][0] and not str(found["next_stream"].get("when", "")).strip():
        out["next_stream"] = [False, "No times yet. Add When in Next Stream's settings."]
    from sprigcast.extension_acts import faces

    if (f := faces()) is None:
        out["critter_faces"] = [False, "Not installed. Add Critter Faces in Tools › Plugins › Store."]
    else:
        try:
            picking = bool(f.settings().get("extension", False))
        except Exception:  # noqa: BLE001 (reads as off)
            picking = False
        out["critter_faces"] = [True, ""] if picking else \
            [False, "Turn on Viewers Can Pick in Critter Faces' settings."]
    try:
        from sprigcast import voice_viewers

        voicing = voice_viewers.load()["on"]
    except Exception:  # noqa: BLE001 (reads as off)
        voicing = False
    out["voices"] = [True, ""] if voicing else [False, "Turn on Viewers Change Your Voice in Tools › Voices › Viewer Voices."]
    out[REQUESTS] = [True, ""] if requests else \
        [False, "No requests yet. Turn on Viewer Requests and write your list in Tools › Twitch Extension."]
    where = "in Tools › Chat › Chat Bot"
    out["quotes"] = [True, ""] if quotes else [False, f"No quotes yet. Add some with !addquote or {where} › Quotes."]
    points = bot.get("points") or {}
    if not (bot.get("enabled", True) and points.get("enabled") and "twitch" in (points.get("places") or ())):
        for part in SPENDS:
            if out[part][0]:
                out[part][1] = "Free for now: viewers pay with Chat Bot points once Points are on for Twitch."
    if not bot.get("enabled", True):
        for part in ("commands", BOT, LEVELS):
            out[part] = [False, f"The Chat Bot is off. Turn it on {where}."]
        return out
    out["commands"] = [True, ""] if commands else [False, f"No commands viewers can use on Twitch yet. Add one {where}."]
    for part, key, name in ((BOT, "points", "Points"), (LEVELS, "levels", "Levels")):
        setting = bot.get(key) or {}
        if not setting.get("enabled"):
            out[part] = [False, f"{name} are off. Turn them on {where} › {name}."]
        elif "twitch" not in (setting.get("places") or ()):
            out[part] = [False, f"{name} are off for Twitch. Turn them on {where} › {name}."]
        else:
            out[part] = [True, ""]
    return out


def setup_now(api) -> dict[str, list]:
    """setup_of from SprigCast as it is now (on the UI thread)."""
    from sprigcast import chat_bot
    from sprigcast.core.source import source_class
    from sprigcast.output import twitch_auth

    found: dict[str, dict] = {}
    for source in api.col.sources:
        if source.kind in STORE_NAMES and source.kind not in found:
            found[source.kind] = {**getattr(source_class(source.kind), "defaults", {}), **source.settings}
    installed = {kind for kind in STORE_NAMES if source_class(kind) is not None}
    bot = chat_bot.load()
    from sprigcast import viewer_requests

    try:
        from sprigcast import chat_quotes

        quotes = chat_quotes.count()
    except Exception:  # noqa: BLE001 (no quote book)
        quotes = 0
    return setup_of(found, installed, bot, len(bot_commands(bot)), twitch_auth.remembered_login() != "",  # (None: not known)
                    len(viewer_requests.items()), quotes)


def look(api) -> None:
    """Every 5 s on the UI thread: while paired, the Configure page hears what's on in SprigCast (setup_now, every 10 s
    if it changed); while live too, the extension hears what changed (the plugins added in your blooms, and the Chat
    Bot's points and commands)."""
    from sprigcast.plugin_hooks import live_for_viewers

    if api is None:
        return
    if not LINK.auth():
        if live_for_viewers() is not None and not LINK.said_unpaired:
            LINK.said_unpaired = True  # once a run: the log says why the extension hears nothing
            log.info("twitch extension: live, but not paired on this computer, so the extension gets nothing "
                     "(Tools › Twitch Extension has the code box)")
        return
    now = time.monotonic()
    if LINK.setup_due(now):
        LINK.send_setup(setup_now(api), now)
    LINK.send_share(now)
    found: dict[str, dict] = {}
    for source in api.col.sources:
        if source.kind in KINDS and source.kind not in found:
            found[source.kind] = source.settings
    if LINK.schedule_due(now):
        times = None
        if "next_stream" in found and (ns := _loaded("next_stream")) is not None:
            times = ns.schedule({**ns.NextStreamSource.defaults, **found["next_stream"]})
        LINK.send_schedule(times, now)
    LINK.keep_link(live_for_viewers() is not None)
    if live_for_viewers() is None:  # a Test Only stream isn't live for viewers
        acts = LINK.take_acts()
        paid = [a for a in acts if int(a.get("bits") or 0) > 0]
        if paid:  # Bits are never lost: off air, what was bought waits in the viewer's Pouch
            from sprigcast import extension_acts

            LINK.tell(extension_acts.kept_all(paid))
        for act in acts:
            if act.get("kind") == "forget":  # Delete My Data never waits for the next stream
                from sprigcast import extension_acts

                extension_acts.forget(act)
        if LINK.sign_off_due(now):
            on, bot = _on_and_bot(found)
            LINK.sign_off(on, {kind: bool(settings.get("monthly_reset", True)) for kind, settings in found.items()},
                          bot, now)
        return
    if LINK.acts:
        from sprigcast import extension_acts

        LINK.tell(extension_acts.handle(LINK.take_acts(), found))
    monthly = {kind: bool(settings.get("monthly_reset", True)) for kind, settings in found.items()}
    live = live_parts(found)
    if now - LINK.extras_at >= EXTRAS_EVERY_S:  # (sent only when they changed)
        LINK.extras_at = now
        live["extras"] = extras_now(found)
        if "acorn_toss" in found and (a := _loaded("acorn_toss")) is not None:
            live["pictures"] = a.thumbnails(found["acorn_toss"])
        if "critter_memes" in found and (m := _loaded("critter_memes")) is not None:
            live.setdefault("pictures", {})
            live["meme_pictures"] = m.thumbnails(found["critter_memes"])
    on, bot = _on_and_bot(found)
    if bot is not None:
        live["bot"] = bot
    LINK.tick(on, monthly, live=live)


def _on_and_bot(found: dict[str, dict]) -> tuple[set[str], dict | None]:
    """Which parts are on for viewers, and the Chat Bot's part (its boards and commands) when its points are on."""
    on = set(found)
    from sprigcast import viewer_requests

    if viewer_requests.items():
        on.add(REQUESTS)
    bot = live_bot()
    if bot is not None:
        if "chat_walkers" in found:  # (user 2026-12-23) the walkers' chat words on the Commands list too
            names = {row[0] for row in bot.get("commands") or []}
            extra = [row for row in walker_commands(found["chat_walkers"]) if row[0] not in names]
            bot["commands"] = sorted([*(bot.get("commands") or []), *extra], key=lambda r: r[0])[:COMMAND_ROWS]
        if "board" in bot:
            on.add(BOT)
        if "levels" in bot:
            on.add(LEVELS)
        if "games_board" in bot:
            on.add(GAMES)
    return on, bot


def _shop_short(shop: dict) -> dict:
    """The Basket shop as the panel needs it: the snapshot holds 4 KB for everything, so the long list of items with
    what each does (the phone app's) stays out."""
    return {key: shop[key] for key in ("open", "prices", "packs", "names", "baskets") if key in shop}


def _safe_look(api) -> None:
    try:
        look(api)
    except Exception:  # noqa: BLE001 (the next round tries again)
        log.info("twitch extension: a round couldn't be made", exc_info=True)


_TIMER: list = [None]


def start() -> None:
    """The main window, once: look() every 5 s (nothing is read or sent until paired; what viewers see, only while live)."""
    if _TIMER[0] is None:
        _TIMER[0] = community.every(int(SNAPSHOT_EVERY_S * 1000), _safe_look)
        LINK.look_now = lambda: _safe_look(community.window_api())
