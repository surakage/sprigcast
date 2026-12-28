"""Points games in chat (user 2026-12-17, Tools > Chat Bot > Points > Games): viewers play with the Chat Bot's points.

Built into the Chat Bot (the user's pick over a plugin): chat only, nothing drawn, no connection of its own. It
answers in heard(), right after !points / !top, and moves on once a second in tick(). Points stay in the Chat
Bot's ledger (chat_bot.add_points / points_of), so per-account points, leaderboards and the Ignore List all hold.

Alone (win or lose against the house):
    !roulette <bet>          win_chance % to double the bet, else it's lost
    !slots <bet>             three reels: a pair pays back 1.5x, three alike 5x, three sloths 15x (about even
                             over time, so points don't run away)
    !coinflip heads|tails <bet>   50/50, a win doubles it
Against each other (points move between viewers, never made up):
    !duel @name <bet>        they have DUEL_ASK_S to type !accept; a coin decides, the winner takes the loser's bet.
                             When Chat Walkers' own duels are on in a bloom, its !duel (walkers bump on screen)
                             answers instead (chat_bot.plugin_words).
    !pot <bet>               opens a pot (or puts more in one that's open) for pot_join_s seconds; when it
                             closes, one winner takes the whole pot, chance by how much each put in. The losers
                             lose only what they put in.

The board (user 2026-12-23 "implement all"):
    !bigwins                 this month's biggest single wins and the best win streak, and the asker's own (kept in
                             the Chat Bot's ledger rows: chat_bot.games_record / games_board). The Twitch extension
                             shows the same board (extension_link GAMES). Not !wins: Chat Walkers' !wins
                             counts its fight wins.
A loss limit per stream (loss_limit, 0 = none): once a viewer is that far down this stream, bets that could take
them further are refused, so nobody loses everything in a few minutes. Wins this stream give room back.
An opt-in card on stream (store/leaves_games.py) shows the big moments: it reads SHOWN, which play() and tick() swap
whole; nothing is drawn when the card isn't in a bloom.

Partner critters (user 2026-12-25, Hickory's partner plan part 5): a viewer's own partner (partners.cheer, handed in as
Bank.partner) cheers their win and droops at their loss: a few words after the result in chat ("Moplet cheers!"), and
on the card its still picture hops beside a big moment (a duel shows the loser's drooping too). A viewer with no
partner plays the same and no critter is shown, never a random one.

Together (user 2026-12-28, the chat bot review: "Add all the missing and partial"; "Make it an overall experience"):
    !heist <bet>             opens a crew (or joins the open one) for heist_join_s seconds; then the crew sneaks
                             into the Honey Vault. Each one makes it out on their own roll: heist_chance %, plus
                             CREW_BONUS for each other crew member (up to CREW_MOST) and PARTNER_BONUS when their
                             partner critter keeps watch. Out = back HEIST_PAYS x the bet; caught = the bet is lost.
                             Even a full crew with partners stays just under even, so points don't run away.
    !emotebingo              (moderators and you) the bot picks one of bingo_emotes in secret for bingo_s seconds;
                             the first viewer to post it alone on a line (a line with two of them doesn't count)
                             wins bingo_prize. Not !bingo: that is Critter Bingo's.
Items (the critter Bag and Pouch, critter_items; nothing changes hands until the other one says yes):
    !give @name <item> [n]   offers them the item; they have DUEL_ASK_S to type !accept.
    !trade @name <item> [n] for <item> [n]   a swap: they !accept and both sides move at once, or nothing does.
                             (Violet) Only a viewer who caught a critter beyond their starter can hand items on,
                             at most GIVE_DAY_MOST a day, and nothing moves for someone in the team battle on now.
Everything here uses the Chat Bot's own pieces: the points ledger, levels (XP for a play, not for a gift), the
partner critter cheering, the card on stream and the Twitch extension's Commands list.

A <bet> is a number, "all", "half" or a percent ("25%"), held between min_bet and max_bet. Each viewer can play
once per cooldown_s (the spam gate), and only while you're live when live_only is on (points are earned live).
Nothing is held back while a duel or pot waits: points move only when it ends, and each player gives at most what
they still have then, so leaving early never costs more than was put in and nothing needs refunding (like
walker_arena).

Wins move points without counting them as earned (chat_bot._bank: add_points(earned=False)), so the month and
all-time boards show what viewers earned by chatting, watching and plugins, never how much they bet. Help lines
("Use !slots <bet>", "you have 40 Leaves") go to each viewer once per HINT_GAP_S, so they can't flood chat.

Settings live in chat-bot.json under "games" (clean() below). Test Chat (chat_bot.try_line) only describes a game:
nothing is bet.
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger(__name__)

DUEL_ASK_S = 30.0
HINT_GAP_S = 15.0  # a help line ("Use !slots <bet>", "the games open when live") goes to one viewer once per this
REELS = ("🍃", "🌸", "🍯", "⭐", "🦥")
JACKPOT = "🦥"
REEL_NAMES = {"🍃": "Leaves", "🌸": "Blossoms", "🍯": "Honey Pots", "⭐": "Stars", "🦥": "Sloths"}  # the card's words
PAIR_PAYS, THREE_PAYS, JACKPOT_PAYS = 1.5, 5, 15  # what comes back, the bet included
# "wins" is the board, not a game: nothing is bet (it stays last: control/native.py reads GAMES[:-1])
GAMES = ("roulette", "slots", "coinflip", "duel", "pot", "heist", "bingo", "give", "trade", "wins")
GAME_NAMES = {"roulette": "Roulette", "slots": "Slots", "coinflip": "Coin Flip", "duel": "Duel", "pot": "Pot",
              "heist": "Heist", "bingo": "Emote Bingo", "give": "Give Items", "trade": "Trade Items",
              "wins": "Biggest Wins"}
ITEM_GAMES = ("give", "trade")  # items move, never points: no bet, no loss limit, open off stream too
HEIST_PAYS = 1.6  # what comes back to each one who makes it out, the bet included
CREW_BONUS, CREW_MOST, PARTNER_BONUS = 2, 8, 4  # % added to each roll
GIVE_MOST = 99  # of one item in one offer
# (Violet 12-28) free daily Baskets must not be funnelled from new or alt accounts: a giver must have caught a critter
# beyond their starter, and one viewer hands on at most GIVE_DAY_MOST items a day (a trade's side counts too)
GIVE_DAY_MOST = 20
BINGO_EMOTES = "🦥 🍃 🌸 🍯 ⭐ 🐸 🍄 🌙"
BOARD_NAMES = 3  # names on the !bigwins line (YouTube's 200 characters)
BIG_WIN = 500  # a win this big (or more) is a big moment on the card
WORD_RE = re.compile(r"^[a-z0-9_]{1,25}$")

DEFAULTS: dict[str, Any] = {
    "enabled": False, "live_only": True, "min_bet": 10, "max_bet": 1000, "cooldown_s": 30,
    "win_chance": 45, "pot_join_s": 60, "loss_limit": 5000,
    "heist_chance": 50, "heist_join_s": 60, "bingo_prize": 200, "bingo_s": 120, "bingo_emotes": BINGO_EMOTES,
    "on": {g: True for g in GAMES},
    # Chat Walkers' own !wins counts its fights; Critter Bingo owns !bingo
    "words": {**{g: g for g in GAMES}, "wins": "bigwins", "bingo": "emotebingo"},
}


def emotes_of(raw: Any) -> str:
    """The Emote Bingo list: 2 to 20 emotes (or emoji) apart by spaces, no doubles; the default when it isn't one."""
    seen: list[str] = []
    for one in str(raw or "").split():
        if len(one) <= 25 and one not in seen:
            seen.append(one)
    return " ".join(seen[:20]) if len(seen) >= 2 else BINGO_EMOTES


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clean(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    on = raw.get("on") if isinstance(raw.get("on"), dict) else {}
    words = raw.get("words") if isinstance(raw.get("words"), dict) else {}
    picked: dict[str, str] = {}
    for game in GAMES:
        plain = DEFAULTS["words"][game]
        word = str(words.get(game) or plain).strip().lstrip("!").lower()
        word = word if WORD_RE.match(word) and word not in picked.values() else plain
        picked[game] = word
    low = _int(raw.get("min_bet"), DEFAULTS["min_bet"], 1, 10 ** 9)
    return {"enabled": bool(raw.get("enabled", DEFAULTS["enabled"])),
            "live_only": bool(raw.get("live_only", DEFAULTS["live_only"])),
            "min_bet": low,
            "max_bet": max(low, _int(raw.get("max_bet"), DEFAULTS["max_bet"], 1, 10 ** 9)),
            "cooldown_s": _int(raw.get("cooldown_s"), DEFAULTS["cooldown_s"], 0, 3600),
            "win_chance": _int(raw.get("win_chance"), DEFAULTS["win_chance"], 1, 99),
            "pot_join_s": _int(raw.get("pot_join_s"), DEFAULTS["pot_join_s"], 15, 600),
            "loss_limit": _int(raw.get("loss_limit"), DEFAULTS["loss_limit"], 0, 10 ** 9),
            "heist_chance": _int(raw.get("heist_chance"), DEFAULTS["heist_chance"], 1, 90),
            "heist_join_s": _int(raw.get("heist_join_s"), DEFAULTS["heist_join_s"], 15, 600),
            "bingo_prize": _int(raw.get("bingo_prize"), DEFAULTS["bingo_prize"], 1, 10 ** 6),
            "bingo_s": _int(raw.get("bingo_s"), DEFAULTS["bingo_s"], 15, 900),
            "bingo_emotes": emotes_of(raw.get("bingo_emotes")),
            "on": {g: bool(on.get(g, True)) for g in GAMES},
            "words": picked}


def words(games: dict[str, Any]) -> dict[str, str]:
    """{chat word: game} for the games that are on (plus !accept while duels, gifts or trades are on)."""
    if not games["enabled"]:
        return {}
    out = {games["words"][g]: g for g in GAMES if games["on"][g]}
    if games["on"]["duel"] or games["on"]["give"] or games["on"]["trade"]:
        out.setdefault("accept", "accept")
    return out


def bet_of(text: str, have: int, games: dict[str, Any]) -> int | None:
    """A bet typed in chat: a number (1,000 too), all, half or n%; None when it isn't one."""
    text = str(text or "").strip().lower().replace(",", "")
    if text in ("all", "allin", "max"):
        amount = have
    elif text == "half":
        amount = have // 2
    elif text.endswith("%") and text[:-1].isdigit():
        amount = have * min(100, int(text[:-1])) // 100
    elif text.isdigit():
        amount = int(text)
    else:
        return None
    return min(amount, games["max_bet"])


def spin(rnd=random) -> tuple[list[str], float]:
    """Three reels and what they pay back (0 for a loss)."""
    reels = [rnd.choice(REELS) for _ in range(3)]
    kinds = len(set(reels))
    if kinds == 1:
        return reels, JACKPOT_PAYS if reels[0] == JACKPOT else THREE_PAYS
    return reels, PAIR_PAYS if kinds == 2 else 0.0


@dataclass
class Duel:
    a: str
    a_name: str
    b: str
    b_name: str
    bet: int
    platform: str
    ends: float


@dataclass
class Pot:
    platform: str
    ends: float
    shares: dict[str, int] = field(default_factory=dict)  # key -> put in
    names: dict[str, str] = field(default_factory=dict)


@dataclass
class Bingo:
    platform: str
    emote: str
    prize: int
    ends: float


@dataclass
class Offer:
    """A !give or !trade waiting for the other one's !accept: give = (item id, how many) from a to b; want = what b
    hands back in a trade (None for a gift)."""
    a: str
    a_name: str
    b: str
    b_name: str
    give: tuple[str, int]
    want: tuple[str, int] | None
    platform: str
    ends: float


@dataclass
class Table:
    played: dict[str, float] = field(default_factory=dict)  # key -> when they last played (the cooldown)
    hinted: dict[str, float] = field(default_factory=dict)  # key -> when they last got a help line (HINT_GAP_S)
    duels: dict[str, Duel] = field(default_factory=dict)  # challenged key -> their duel
    pots: dict[str, Pot] = field(default_factory=dict)  # place -> its open pot
    lost: dict[str, int] = field(default_factory=dict)  # key -> how far down they are this stream (wins give back)
    heists: dict[str, Pot] = field(default_factory=dict)  # place -> its crew (a Pot: who put in how much)
    bingos: dict[str, Bingo] = field(default_factory=dict)  # place -> its Emote Bingo
    offers: dict[str, Offer] = field(default_factory=dict)  # asked key -> the gift or trade waiting for them
    given: dict[str, tuple[str, int]] = field(default_factory=dict)  # key -> (day, items handed on that day)

    def busy(self) -> bool:
        """Something waits on the clock (tick has work)."""
        return bool(self.duels or self.pots or self.heists or self.bingos or self.offers)

    def reset(self) -> None:
        self.heists.clear()
        self.bingos.clear()
        self.offers.clear()
        self.lost.clear()
        self.played.clear()
        self.hinted.clear()
        self.duels.clear()
        self.pots.clear()


TABLE = Table()

# What the card on stream shows (store/leaves_games.py): swapped whole, never changed in place. at/ends: monotonic.
SHOWN: dict[str, Any] = {"kind": "", "big": "", "small": "", "at": 0.0, "ends": 0.0, "pot": None, "partners": ()}


def show(kind: str, big: str, small: str = "", now: float = 0.0, pot: "Pot | None" = None,
         partners: tuple = ()) -> None:
    """partners: partners.cheer() answers to draw beside it (the winner's first), Nones left out."""
    globals()["SHOWN"] = {"kind": kind, "big": big, "small": small, "at": now, "ends": pot.ends if pot else 0.0,
                          "pot": pot, "partners": tuple(p for p in partners if p)}


def critter_name(cheer: dict | None) -> str:
    """"Moplet" for partners.cheer()'s {"critter": "moplet"...} ("Moplet" too for "moplet-glimmer")."""
    critter = str((cheer or {}).get("critter") or "").split("-glimmer")[0]
    return critter.replace("-", " ").title()


def cheer_words(*cheers: dict | None) -> str:
    """" Moplet cheers!" / " Pilfurr droops." after a result line ("" with no partner)."""
    said = [f"{critter_name(c)} {'cheers!' if c.get('move') == 'cheer' else 'droops.'}" for c in cheers
            if c and critter_name(c)]
    return (" " + " ".join(said)) if said else ""


class Bank:
    """What the games need from the Chat Bot's points (tests hand in their own)."""

    def __init__(self, points_of: Callable[[str], int], add: Callable[..., int], save: Callable[[], None],
                 unit: str, record: Callable[[str, int, str], None] | None = None,
                 board: Callable[[str], dict] | None = None,
                 partner: Callable[[str, bool], dict | None] | None = None):
        self.points_of, self.add, self.save, self.unit = points_of, add, save, unit
        self.partner = partner or (lambda key, won: None)  # partners.cheer: the viewer's critter, or None
        self.record = record or (lambda key, net, name: None)  # each play's result, for the board
        self.board = board or (lambda key: {"wins": [], "streak": None, "mine": None})


def _settle(bank: Bank, key: str, net: int, name: str) -> None:
    """A play ended: net is what it won (above 0) or lost. Counts toward the loss limit and the board."""
    TABLE.lost[key] = TABLE.lost.get(key, 0) - net
    bank.record(key, net, name)


def room(key: str, games: dict[str, Any]) -> int | None:
    """How much more they may lose this stream (None: no limit)."""
    if not games["loss_limit"]:
        return None
    return max(0, games["loss_limit"] - max(0, TABLE.lost.get(key, 0)))


def board_line(key: str, name: str, games: dict[str, Any], bank: Bank) -> str:
    """!bigwins: this month's biggest single wins, the best streak, and the asker's own."""
    got = bank.board(key)
    unit = bank.unit
    rows = got.get("wins") or []
    if not rows:
        return f"🏆 No wins yet this month. Try !{games['words']['slots']} or !{games['words']['roulette']}!"
    top = " · ".join(f"{n}. {r['name'][:20]} {r['best']:,}" for n, r in enumerate(rows[:BOARD_NAMES], 1))
    text = f"🏆 Biggest wins this month: {top} {unit}."
    streak = got.get("streak")
    if streak and streak["best"] >= 2:
        text += f" Best streak: {streak['name'][:20]}, {streak['best']} in a row."
    mine = got.get("mine")
    if mine and mine["best"]:
        text += f" {name[:20]}: best {mine['best']:,}, {mine['streak']} in a row now."
    return text[:200]


def _take(bank: Bank, key: str, amount: int) -> int:
    taken = min(max(0, amount), bank.points_of(key))
    if taken:
        bank.add(key, -taken)
    return taken


def describe(game: str, games: dict[str, Any], unit: str) -> str:
    """Test Chat's answer: what the game does (nothing is bet)."""
    w = games["words"]
    return {
        "roulette": f"!{w['roulette']} <bet>: {games['win_chance']}% chance to double it.",
        "slots": f"!{w['slots']} <bet>: a pair pays 1.5x, three alike 5x, three {JACKPOT} 15x.",
        "coinflip": f"!{w['coinflip']} heads|tails <bet>: a win doubles it.",
        "duel": f"!{w['duel']} @name <bet>: they !accept, the winner takes the bet.",
        "pot": f"!{w['pot']} <bet>: the pot closes in {games['pot_join_s']}s, one winner takes it all.",
        "heist": f"!{w['heist']} <bet>: join the crew in {games['heist_join_s']}s; who makes it out gets "
                 f"{HEIST_PAYS}x back.",
        "bingo": f"!{w['bingo']} (moderators): the first to post the secret emote wins {games['bingo_prize']:,}.",
        "give": f"!{w['give']} @name <item>: they !accept to get it from your Bag or Pouch.",
        "trade": f"!{w['trade']} @name <item> for <item>: they !accept and you swap.",
        "accept": "!accept takes a duel, a gift or a trade someone offered you.",
        "wins": f"!{w['wins']}: this month's biggest wins and the best win streak.",
    }[game] + f" (Test Chat bets no {unit}.)"


def short(game: str, games: dict[str, Any], unit: str) -> str:
    """A game in a few words, for the Twitch extension's Commands list."""
    return {"roulette": f"Bet {unit}: {games['win_chance']}% chance to double it",
            "slots": f"Spin the slots with your {unit}",
            "coinflip": f"Heads or tails for {unit}",
            "duel": f"Duel someone for {unit}",
            "pot": f"Put {unit} in a pot, one winner takes it all",
            "heist": f"Team up for a heist with your {unit}",
            "bingo": "Emote Bingo (moderators start it)",
            "give": "Give an item from your Bag or Pouch",
            "trade": "Trade items with someone",
            "wins": "This month's biggest wins"}.get(game, "")


def play(game: str, args: list[str], key: str, name: str, platform: str, boss: bool, games: dict[str, Any],
         bank: Bank, now: float, live: bool, say: Callable[[str], None], find: Callable[[str], tuple[str, str]],
         rnd=random) -> str:
    """One game command. Says its answer through say(); returns it too ("" when it stays quiet)."""
    unit = bank.unit

    def answer(text: str) -> str:
        say(text)
        return text

    def hint(text: str) -> str:
        """A help line, not a game: once per HINT_GAP_S per viewer, so typing it wrong over and over can't flood
        chat (nor, in chat_bot, earn XP)."""
        if not boss and now - TABLE.hinted.get(key, -1e9) < HINT_GAP_S:
            return ""
        TABLE.hinted[key] = now
        return answer(text)

    if game == "wins":
        return hint(board_line(key, name, games, bank))  # once per HINT_GAP_S each, like a help line
    if game == "accept":  # (a duel only opens live; a gift or trade can wait off stream too)
        return _accept(key, games, bank, now, say, rnd)
    if game == "bingo":
        return _bingo_start(platform, games, bank, now, rnd, answer, hint, name) if boss else ""
    if game in ITEM_GAMES:
        if not boss and now - TABLE.played.get(key, -1e9) < games["cooldown_s"]:
            return ""
        return _offer(game, args, key, name, platform, now, answer, hint, find, games)
    if games["live_only"] and not live:
        return hint(f"{name}, the games open when the stream is live.")
    if not boss and now - TABLE.played.get(key, -1e9) < games["cooldown_s"]:
        return ""  # the spam gate: quiet, like a command's cooldown
    have = bank.points_of(key)
    usage = {"coinflip": f"!{games['words']['coinflip']} heads|tails <bet>",
             "duel": f"!{games['words']['duel']} @name <bet>"}.get(game, f"!{games['words'][game]} <bet>")
    side = ""
    if game == "coinflip":
        side = next((a.lower() for a in args if a.lower() in ("heads", "tails", "h", "t")), "")
        args = [a for a in args if a.lower() not in ("heads", "tails", "h", "t")]
        side = {"h": "heads", "t": "tails"}.get(side, side)
    other_key = other_name = ""
    if game == "duel":
        target = next((a for a in args if a.startswith("@")), args[0] if args else "")
        args = [a for a in args if a != target]
        other_key, other_name = find(target) if target else ("", "")
        if not other_key or other_key == key:
            return hint(f"Use {usage} (someone who has {unit}).")
    bet = bet_of(args[0], have, games) if args else None
    if bet is None or (game == "coinflip" and not side):
        return hint(f"Use {usage}. Bets: {games['min_bet']:,}-{games['max_bet']:,} {unit}, all, half or 25%.")
    if bet < games["min_bet"]:
        return hint(f"{name}, the smallest bet is {games['min_bet']:,} {unit}.")
    if have < bet:
        return hint(f"{name}, you have {have:,} {unit}.")
    left_room = room(key, games)
    if left_room is not None and bet > left_room:
        if left_room < games["min_bet"]:
            return hint(f"{name}, that's the games' limit for this stream ({games['loss_limit']:,} {unit} down). "
                        f"Come back next stream!")
        return hint(f"{name}, you can bet up to {left_room:,} more {unit} this stream (the games' limit).")
    TABLE.played[key] = now
    if game == "roulette":
        won = rnd.random() * 100 < games["win_chance"]
        left = bank.add(key, bet if won else -bet, name if won else "")
        _settle(bank, key, bet if won else -bet, name)
        pal = bank.partner(key, won)
        if won:
            said = f"🎯 {name} won {bet:,} {unit} at roulette and now has {left:,}!"
            if bet >= BIG_WIN:
                show("win", f"{name} won {bet:,} {unit}!", "Roulette", now, partners=(pal,))
        else:
            said = f"💨 {name} lost {bet:,} {unit} at roulette and now has {left:,}."
        said += cheer_words(pal)
    elif game == "slots":
        reels, pays = spin(rnd)
        back = int(bet * pays)
        left = bank.add(key, back - bet, name)
        _settle(bank, key, back - bet, name)
        pal = bank.partner(key, back > bet)
        line = " | ".join(reels)
        if pays >= THREE_PAYS or back - bet >= BIG_WIN:
            show("jackpot" if pays >= JACKPOT_PAYS else "slots", f"{name} wins {back:,} {unit}!",
                 f"Three {REEL_NAMES[reels[0]]}!" if pays >= THREE_PAYS else "Slots", now, partners=(pal,))
        if pays >= JACKPOT_PAYS:
            said = f"[ {line} ] JACKPOT! {name} wins {back:,} {unit} (now {left:,})!"
        elif back > bet:
            said = f"[ {line} ] {name} wins {back:,} {unit} (now {left:,})!"
        elif back:
            said = f"[ {line} ] {name} gets {back:,} back (now {left:,})."
        else:
            said = f"[ {line} ] {name} lost {bet:,} {unit} (now {left:,})."
        said += cheer_words(pal)
    elif game == "coinflip":
        landed = rnd.choice(("heads", "tails"))
        won = landed == side
        left = bank.add(key, bet if won else -bet, name)
        _settle(bank, key, bet if won else -bet, name)
        pal = bank.partner(key, won)
        if won and bet >= BIG_WIN:
            show("win", f"{name} won {bet:,} {unit}!", f"Coin Flip: {landed.title()}", now, partners=(pal,))
        said = (f"🪙 {landed.title()}! {name} {'won' if won else 'lost'} {bet:,} {unit} (now {left:,})."
                + cheer_words(pal))
    elif game == "duel":
        busy = {key, other_key}
        if busy & set(TABLE.duels) or any(d.a in busy for d in TABLE.duels.values()):
            TABLE.played.pop(key, None)
            return hint(f"{name}, one of you already has a duel waiting.")
        TABLE.duels[other_key] = Duel(key, name, other_key, other_name, bet, platform, now + DUEL_ASK_S)
        bank.save()
        return answer(f"⚔️ {name} challenges {other_name} to a duel for {bet:,} {unit}! {other_name}, type !accept "
                      f"within {int(DUEL_ASK_S)} seconds.")
    elif game == "heist":
        crew = TABLE.heists.get(platform)
        opened = crew is None
        if opened:
            crew = TABLE.heists[platform] = Pot(platform, now + games["heist_join_s"])
        crew.shares[key] = min(have, crew.shares.get(key, 0) + bet)
        crew.names[key] = name
        total = sum(crew.shares.values())
        show("heist", f"Heist: {len(crew.shares)} in the crew", f"{total:,} {unit} at stake · "
             f"!{games['words']['heist']} <bet> to join", now, crew)
        bank.save()
        if opened:
            return answer(f"🍯 {name} is planning a heist on the Honey Vault with {bet:,} {unit}! Type "
                          f"!{games['words']['heist']} <bet> in the next {games['heist_join_s']} seconds to join the "
                          f"crew. A bigger crew has better odds.")
        return answer(f"🍯 {name} joins the heist with {crew.shares[key]:,}. The crew: {len(crew.shares)}.")
    else:  # pot
        pot = TABLE.pots.get(platform)
        opened = pot is None
        if opened:
            pot = TABLE.pots[platform] = Pot(platform, now + games["pot_join_s"])
        pot.shares[key] = min(have, pot.shares.get(key, 0) + bet)
        pot.names[key] = name
        total = sum(pot.shares.values())
        show("pot", f"Pot: {total:,} {unit}", f"{len(pot.shares)} in · !{games['words']['pot']} <bet> to join", now, pot)
        if opened:
            return answer(f"💰 {name} opened a pot with {bet:,} {unit}! Type !{games['words']['pot']} <bet> in the "
                          f"next {games['pot_join_s']} seconds to get in. One winner takes it all.")
        return answer(f"💰 {name} is in the pot with {pot.shares[key]:,}. The pot: {total:,} {unit} from "
                      f"{len(pot.shares)} players.")
    bank.save()
    log.info("chat games: %s played", game)
    return answer(said)


def _accept(key: str, games: dict[str, Any], bank: Bank, now: float, say, rnd) -> str:
    duel = TABLE.duels.get(key)
    if duel is None or now > duel.ends:
        offer = TABLE.offers.get(key)
        if offer is None or now > offer.ends:
            return ""
        text = _hand_over(offer)
        say(text)
        return text
    if bank.points_of(key) < duel.bet:
        text = f"{duel.b_name}, you need {duel.bet:,} {bank.unit} for that duel."
        say(text)
        return text
    del TABLE.duels[key]
    winner, loser = ((duel.a, duel.a_name), (duel.b, duel.b_name))[::1 if rnd.random() < 0.5 else -1]
    took = _take(bank, loser[0], duel.bet)
    if took:
        bank.add(winner[0], took, winner[1])
        _settle(bank, winner[0], took, winner[1])
        _settle(bank, loser[0], -took, loser[1])
    pals = (bank.partner(winner[0], True), bank.partner(loser[0], False))
    if took:
        show("duel", f"{winner[1]} beats {loser[1]}!", f"Duel for {took:,} {bank.unit}", now, partners=pals)
    bank.save()
    log.info("chat games: a duel ended")
    text = (f"⚔️ {winner[1]} beats {loser[1]} and takes {took:,} {bank.unit}!" + cheer_words(*pals))[:200]
    say(text)
    return text


# Emote Bingo --------------------------------------------------------------------------------------------------------


def _bingo_start(platform: str, games: dict[str, Any], bank: Bank, now: float, rnd, answer, hint, name: str) -> str:
    if platform in TABLE.bingos:
        return hint(f"{name}, an Emote Bingo is already running.")
    pool = games["bingo_emotes"].split()
    bingo = TABLE.bingos[platform] = Bingo(platform, rnd.choice(pool), games["bingo_prize"], now + games["bingo_s"])
    show("bingo", "Emote Bingo!", f"Find the secret emote · {bingo.prize:,} {bank.unit}", now, bingo)
    log.info("chat games: Emote Bingo opened")
    return answer(f"🎲 Emote Bingo! I picked one of these: {' '.join(pool)}. Post it on its own line in the next "
                  f"{games['bingo_s']} seconds to win {bingo.prize:,} {bank.unit}!"[:200])


def bingo_heard(text: str, key: str, name: str, platform: str, games: dict[str, Any], bank: Bank,
                now: float) -> str:
    """Any chat line while an Emote Bingo is open: the win line when it names the secret emote (and no other one of
    the list), else "". Light: nothing runs when no bingo is open."""
    bingo = TABLE.bingos.get(platform)
    if bingo is None or now > bingo.ends or not text:
        return ""
    pool = games["bingo_emotes"].split()
    tokens = text.split()
    named = {e for e in pool if (e in tokens if e.isascii() else e in text)}
    if named != {bingo.emote}:
        return ""
    del TABLE.bingos[platform]
    left = bank.add(key, bingo.prize, name)
    _settle(bank, key, bingo.prize, name)
    bank.save()
    pal = bank.partner(key, True)
    show("bingo_win", f"{name} found it!", f"Emote Bingo · {bingo.prize:,} {bank.unit}", now, partners=(pal,))
    log.info("chat games: Emote Bingo won")
    return (f"🎲 BINGO! {name} found {bingo.emote} and wins {bingo.prize:,} {bank.unit} (now {left:,})!"
            + cheer_words(pal))[:200]


# Give and trade items -----------------------------------------------------------------------------------------------


def _items():
    from sprigcast import critter_items

    return critter_items


def _item_and_count(words: list[str]) -> tuple[dict | None, int]:
    """("honey basket 2" / "2 dewberry" / "dewberry x3") -> (the item row, how many); (None, 0) when it isn't one."""
    count, rest = 1, []
    for one in words:
        bare = one.lower().lstrip("x")
        if bare.isdigit() and (one.isdigit() or one.lower().startswith("x")):
            count = int(bare)
        else:
            rest.append(one)
    row = _items().find(" ".join(rest)) if rest else None
    return (row, max(1, min(GIVE_MOST, count))) if row else (None, 0)


def caught_one(key: str) -> bool:
    """They have caught a critter beyond their starter (a fresh or alt account has only the starter)."""
    try:
        from sprigcast import partners

        row = partners.PARTNERS.viewers.get(key) or {}
        return len(row.get("own") or {}) >= 2
    except Exception:  # noqa: BLE001 (no partner data: no catches)
        return False


def in_battle(*keys: str) -> bool:
    """One of them is in the team battle on now (critter_battles): items don't change hands mid-fight."""
    try:
        from sprigcast import team_battle

        battle = team_battle.BATTLES.battle
        return battle is not None and bool({battle.a, battle.b} & set(keys))
    except Exception:  # noqa: BLE001
        return False


def _today() -> str:
    import datetime

    return datetime.date.today().isoformat()


def given_today(key: str) -> int:
    day, n = TABLE.given.get(key, ("", 0))
    return n if day == _today() else 0


def _offer(game: str, args: list[str], key: str, name: str, platform: str, now: float, answer, hint, find,
           games: dict[str, Any]) -> str:
    word = games["words"][game]
    usage = (f"!{word} @name <item> [how many]" if game == "give"
             else f"!{word} @name <your item> for <their item>")
    target = next((a for a in args if a.startswith("@")), args[0] if args else "")
    args = [a for a in args if a != target]
    other_key, other_name = find(target) if target else ("", "")
    if not other_key or other_key == key:
        return hint(f"Use {usage}.")
    if other_key in TABLE.offers or any(o.a == key for o in TABLE.offers.values()):
        return hint(f"{name}, one of you already has an offer waiting.")
    lower = [a.lower() for a in args]
    mine, theirs = (args[:lower.index("for")], args[lower.index("for") + 1:]) if "for" in lower else (args, [])
    give, n = _item_and_count(mine)
    want, m = _item_and_count(theirs) if game == "trade" else (None, 0)
    if give is None or (game == "trade" and want is None):
        return hint(f"Use {usage}.")
    if not caught_one(key):
        return hint(f"{name}, catch a critter first, then you can hand items on.")
    if in_battle(key, other_key):
        return hint(f"{name}, wait until the battle is over.")
    if game == "trade" and not caught_one(other_key):
        return hint(f"{other_name} needs to catch a critter before trading.")
    if given_today(key) + n > GIVE_DAY_MOST:
        return hint(f"{name}, you can hand on {max(0, GIVE_DAY_MOST - given_today(key))} more items today.")
    have = _items().inventory(key)
    if have.get(give["id"], 0) < n:
        return hint(f"{name}, you have {have.get(give['id'], 0)} {give['name']}.")
    if want is not None and _items().inventory(other_key).get(want["id"], 0) < m:
        return hint(f"{other_name} doesn't have {m} {want['name']}.")
    TABLE.played[key] = now
    TABLE.offers[other_key] = Offer(key, name, other_key, other_name, (give["id"], n),
                                    (want["id"], m) if want else None, platform, now + DUEL_ASK_S)
    what = f"{n} {give['name']}"
    if want is None:
        return answer(f"🎁 {name} wants to give {other_name} {what}. {other_name}, type !accept within "
                      f"{int(DUEL_ASK_S)} seconds.")
    return answer(f"🔁 {name} offers {other_name} {what} for {m} {want['name']}. {other_name}, type !accept within "
                  f"{int(DUEL_ASK_S)} seconds.")


def _hand_over(offer: Offer) -> str:
    """The !accept of a gift or trade: everything moves, or (someone no longer has it) nothing does."""
    from sprigcast import acorn_extras

    items = _items()
    del TABLE.offers[offer.b]
    sides = [(offer.a, offer.b, offer.give)] + ([(offer.b, offer.a, offer.want)] if offer.want else [])
    if in_battle(offer.a, offer.b):
        return "Items can't change hands during a battle, so nothing moved."
    for giver, getter, (item_id, n) in sides:
        row = items.item(item_id)
        if given_today(giver) + n > GIVE_DAY_MOST:
            who = offer.a_name if giver == offer.a else offer.b_name
            return f"{who} has handed on all they can today, so nothing changed hands."
        if items.inventory(giver).get(item_id, 0) < n:
            who = offer.a_name if giver == offer.a else offer.b_name
            return f"{who} no longer has {n} {row['name']}, so nothing changed hands."
        if items.inventory(getter).get(item_id, 0) + n > acorn_extras.POUCH_MOST:
            who = offer.b_name if getter == offer.b else offer.a_name
            return f"{who}'s Pouch has no room for {n} more {row['name']}, so nothing changed hands."
    for giver, getter, (item_id, n) in sides:
        TABLE.given[giver] = (_today(), given_today(giver) + n)
        for _ in range(n):
            items.take(giver, item_id)
        items.add(getter, item_id, n, offer.b_name if getter == offer.b else offer.a_name)
    log.info("chat games: a %s went through", "trade" if offer.want else "gift")
    give = f"{offer.give[1]} {items.item(offer.give[0])['name']}"
    if offer.want is None:
        return f"🎁 {offer.b_name} got {give} from {offer.a_name}!"[:200]
    want = f"{offer.want[1]} {items.item(offer.want[0])['name']}"
    return f"🔁 Trade done: {offer.b_name} got {give} and {offer.a_name} got {want}!"[:200]


# Heist --------------------------------------------------------------------------------------------------------------


def heist_chance(games: dict[str, Any], crew: int, partner: bool) -> int:
    """One crew member's chance (%) to make it out."""
    return min(95, games["heist_chance"] + min(CREW_MOST, CREW_BONUS * (crew - 1)) + (PARTNER_BONUS if partner else 0))


def _heist(place: str, crew: Pot, games: dict[str, Any] | None, bank: Bank, now: float, say, rnd) -> None:
    put = {k: _take(bank, k, v) for k, v in crew.shares.items()}  # at most what each still has
    put = {k: v for k, v in put.items() if v}
    if not put:
        return
    chance = games or DEFAULTS
    out, caught, cheers = [], [], []
    for k, v in put.items():
        pal = bank.partner(k, True)
        made = rnd.random() * 100 < heist_chance(chance, len(put), pal is not None)
        back = int(v * HEIST_PAYS) if made else 0
        if back:
            bank.add(k, back, crew.names[k])
            out.append(f"{crew.names[k][:20]} (+{back - v:,})")
            if pal:
                cheers.append(pal)
        else:
            caught.append(crew.names[k][:20])
        _settle(bank, k, back - v, crew.names[k])
    bank.save()
    log.info("chat games: a heist ended (%d in the crew, %d out)", len(put), len(out))
    unit = bank.unit
    if not out:
        text = f"🚨 The whole crew of {len(put)} was caught in the Honey Vault! {sum(put.values()):,} {unit} lost."
    elif not caught:
        text = f"🍯 Clean getaway! The whole crew made it out: {', '.join(out)} {unit}."
    else:
        text = f"🍯 Out of the Honey Vault: {', '.join(out)} {unit}. Caught: {', '.join(caught)}."
    say((text + cheer_words(*cheers[:2]))[:200], place)
    show("heist_win" if out else "heist_lost", f"{len(out)} of {len(put)} made it out!",
         f"Heist · {sum(put.values()):,} {unit} at stake", now, partners=tuple(cheers[:2]))


def tick(now: float, bank: Bank | None, say: Callable[[str, str], None], rnd=random,
         games: dict[str, Any] | None = None) -> None:
    """Once a second: duels and offers nobody accepted end, pots and heists whose time is up pay out, and an Emote
    Bingo nobody found shows its emote. say(text, place)."""
    for other, duel in list(TABLE.duels.items()):
        if now > duel.ends:
            del TABLE.duels[other]
            say(f"{duel.b_name} didn't answer {duel.a_name}'s duel.", duel.platform)
    for other, offer in list(TABLE.offers.items()):
        if now > offer.ends:
            del TABLE.offers[other]
            say(f"{offer.b_name} didn't answer {offer.a_name}'s {'trade' if offer.want else 'gift'}. Nothing moved.",
                offer.platform)
    for place, bingo in list(TABLE.bingos.items()):
        if now > bingo.ends:
            del TABLE.bingos[place]
            if SHOWN["pot"] is bingo:
                show("", "")
            say(f"🎲 Nobody found it! The secret emote was {bingo.emote}.", place)
    for place, crew in list(TABLE.heists.items()):
        if now < crew.ends:
            continue
        del TABLE.heists[place]
        if SHOWN["pot"] is crew:
            show("", "")
        if bank is not None:
            _heist(place, crew, games, bank, now, say, rnd)
    for place, pot in list(TABLE.pots.items()):
        if now < pot.ends:
            continue
        del TABLE.pots[place]
        if SHOWN["pot"] is pot:
            show("", "")  # the card's pot timer goes (a payout below shows its winner instead)
        if bank is None:
            continue
        if len(pot.shares) < 2:
            say(f"💰 Nobody else joined {next(iter(pot.names.values()), 'the')}'s pot. Nothing was lost.", place)
            continue
        put = {k: _take(bank, k, v) for k, v in pot.shares.items()}  # at most what each still has
        put = {k: v for k, v in put.items() if v}
        total = sum(put.values())
        if not total:
            continue
        pick = rnd.random() * total
        winner = next(iter(put))
        for k, v in put.items():
            pick -= v
            if pick < 0:
                winner = k
                break
        left = bank.add(winner, total, pot.names[winner])
        for k, v in put.items():
            _settle(bank, k, total - v if k == winner else -v, pot.names[k])
        bank.save()
        log.info("chat games: a pot paid out (%d players)", len(put))
        chance = put[winner] * 100 // total
        pal = bank.partner(winner, True)
        say(f"💰 {pot.names[winner]} wins the pot of {total:,} {bank.unit} with a {chance}% chance (now {left:,})!"
            + cheer_words(pal), place)
        show("pot_win", f"{pot.names[winner]} wins the pot!", f"{total:,} {bank.unit} from {len(put)} players", now,
             partners=(pal,))
