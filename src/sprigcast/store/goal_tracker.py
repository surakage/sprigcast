"""Goal Tracker: up to three goals in one small card, each a line with its count and a bar.

Add Goal Tracker (+ → Plugins → Goal Tracker): it gets a sprig of its own in the top right corner of your bloom,
in every shape. Move or resize it like anything else.

Each goal (Goal 1, 2 and 3; leave one at Off and its line goes) tracks:
    Follows     new follows (Twitch, Kick) and subscribers (YouTube)
    Subs        new subs and resubs (Twitch, Kick) and members (YouTube); five gifted subs count five
    Bits        Twitch bits cheered
    TikTok Coins  coins from TikTok gifts, through the TikFinity app (Windows; Tools → TikFinity): a Rose ×10 adds 10
    My own      what you count yourself: hotkeys, a right-click, or an app (below)
from All your places together, or from one of Twitch, YouTube or Kick. Count is where it is now (set it to start
from where you are), Target where it's going, Name the words on its line (20 letters at
most, so it fits beside the count; empty: the kind, "Follows"). Raise Target By (user 2026-12-26: a goal that
raises itself once it's met): 0 keeps the target; 5 shows 10 / 10 met, then with the next one 11 / 15, and so on.
The Target you set stays the starting point, so setting the count back puts the target back too.

Start From My Real Count (Follows and Subs, user 2026-12-08: "I have 11 subs and I want 20 ... shows 11 of 20"):
the count is your channel's own total, read when you switch it on, when SprigCast opens and every 10 minutes
while the card is on screen, with new follows and subs heard in chat added on top in between. All places adds
the places together. What each place can tell:
    Twitch    followers and subscribers (your own sub to your channel isn't counted)
    YouTube   subscribers (YouTube rounds big counts, and none at all when the channel hides it); members can't
              be read
    Kick      subscribers; Kick doesn't share a follower count
A place it can't read, or that isn't signed in, adds nothing and is named in goal.get's "unread".

It counts while SprigCast reads your chats (your own channels, the ones in Settings › Going Live › Destinations), so a Goal Tracker in
your garden keeps them read, like the Chat panel does. Nothing is asked of the platforms on a timer for it: it
hears the same subs, follows and cheers the Activity tab lists. The count is kept with your blooms.

Hotkeys (Tools → Hotkeys → Plugins): Goal 1, 2 or 3 add one / take one. Right-click the card for the same, and
Reset. Apps:
    {"do": "goal.add", "goal": 1, "amount": 5}      ("amount" below 0 takes off)
    {"do": "goal.set", "goal": 2, "count": 40}      (and/or "target": 100)
    {"do": "goal.get"}                              every goal's name, count and target

The Style tab dresses it like the other cards (colors, font, corners, Looks and Brand kit). Every look draws the
same card (user 2026-12-09: "i like how the original goal style was"): a line per goal, its name left, count / target
right, its bar under it. A seasonal or holiday look adds its topper, corner piece and particles; Corners (Round, Leaf,
Square) shapes it in every look. It's light: the card is painted on the pictures lane only when a number changes,
and off screen it does nothing.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import sys
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, commit_settings, register_action, send_event
from sprigcast import community
from sprigcast.core import cards, painted, style
from sprigcast.core.scene import CARD_START
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import register_event_watcher, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "goal_tracker", "name": "Goal Tracker", "version": 78, "adds": "Source",
          "works_with": "Twitch, YouTube and Kick, TikTok through TikFinity (Windows), or your own count",
          "about": "Up to three goals (follows, subs, bits, TikTok coins or your own) in one small card, each with a bar.",
          "new": "Its lists show only the platforms you're signed in to. Before: A goal can count TikTok gift coins, through the TikFinity app on Windows. Before: Simpler settings: each goal is one line with + Add a Goal, the rest in Goal Details."}

KIND = "goal_tracker"
GOALS = (1, 2, 3)
MOST = 99_999_999
W = 560  # the card's width (box units); its height grows with the number of goals
PAD = 30  # the card's edge to the first and after the last line
ROW = 66  # one goal's line to the next
LINE = 56  # one goal's words and bar
BAR = 12
SPLIT = 30  # room under a goal's bar for each place's own count (Start From My Real Count, All places)
SPLIT_PX = 20
START_H = 2 * PAD + ROW + LINE + 2 * cards.EDGE  # a new card: two goals (the defaults)
NAME_PX, COUNT_PX = 30, 34
NAME_MOST = 20  # (user 2026-12-11 "limit title characters so that it does not get clipped") letters in a goal's Name
LEAST_PX = 15  # a long goal name (or place counts line) gets this small before it is ever cut

# (user 2026-12-30 "make all things that might benefit from gifts be integrated with tiktok", optional) TikTok gift
# coins, heard through TikFinity: its app runs on Windows only, so elsewhere the choice isn't offered (a saved one
# still shows and keeps its count)
GIFTS_ON = sys.platform == "win32"
_ALL_TRACKS = [("", "Off"), ("follows", "Follows"), ("subs", "Subs"), ("bits", "Bits"), ("gifts", "TikTok Coins"),
               ("own", "My own")]
TRACKS = [t for t in _ALL_TRACKS if t[0] != "gifts" or GIFTS_ON]
NAMES = {key: label for key, label in _ALL_TRACKS if key}
FROM = [("all", "All Places"), ("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"), ("tiktok", "TikTok")]
KINDS_OF = {  # what each goal hears: the chat event kinds (chat.ChatMessage.kind)
    "follows": {"Follow"},
    "subs": {"Sub", "Gift Subs", "Member", "Gift Memberships"},
    "bits": {"Cheer"},
    "gifts": {"Gift"},  # (a TikTok gift's chat notice: its count is the coins)
}


REAL_TRACKS = ("follows", "subs")  # what a place can tell a total of
READ_EVERY_S = 600.0  # a real count is read again every 10 minutes while the card is on screen
PLACES = ("twitch", "youtube", "kick")
NAMES_OF = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}
CANT = {("kick", "follows"): "Kick doesn't share a follower count",
        ("youtube", "subs"): "YouTube doesn't share a member count"}


def from_choices(tracks: Any) -> list[tuple[str, str]]:
    """The places a goal of this kind can come from: only those that can give its number (user 2026-12-10, "let
    goals from only show what can actually be pulled"). Follows: Twitch and YouTube (Kick shares no follower
    count); Subs: Twitch and Kick (YouTube's members can't be read); Bits: Twitch only; My own: every place."""
    if tracks == "bits":
        return [("twitch", "Twitch")]
    if tracks == "gifts":
        return [("tiktok", "TikTok")]
    places = [p for p in PLACES if (p, tracks) not in CANT]
    from sprigcast.core.lang import tr  # (Poppy) a follows list isn't translated by the form, so it's done here

    return ([("all", tr("All Places"))] if len(places) > 1 else []) + [(p, NAMES_OF[p]) for p in places]


def _key(n: int, part: str) -> str:
    return f"goal_{n}" if not part else f"goal_{n}_{part}"


def _int(value: Any, default: int = 0) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return int(max(0, min(MOST, number))) if math.isfinite(number) else default


def goals(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The goals switched on, in order: n, tracks, from, name, count, target, share (0..1) and done."""
    out = []
    for n in GOALS:
        tracks = str(settings.get(_key(n, ""), "") or "")
        if tracks not in NAMES:
            continue
        count = _int(settings.get(_key(n, "count")))
        target = max(1, _int(settings.get(_key(n, "target")), 1))
        name = str(settings.get(_key(n, "name"), "") or "").strip()[:NAME_MOST].strip() or NAMES[tracks]
        where = str(settings.get(_key(n, "from"), "all") or "all")
        real = bool(settings.get(_key(n, "real"), False)) and tracks in REAL_TRACKS
        parts, unread = {}, []
        if real:
            reading = READINGS.get((tracks, where))
            if reading is not None:
                count = min(MOST, reading["total"] + reading["heard"])
                parts, unread = dict(reading["parts"]), list(reading["unread"])
        target = raised(target, count, _int(settings.get(_key(n, "raise"))))
        out.append({"n": n, "tracks": tracks, "from": where, "name": name, "count": count, "target": target,
                    "share": min(1.0, count / target), "done": count >= target, "real": real, "parts": parts,
                    "unread": unread})
    return out


def raised(target: int, count: int, step: int) -> int:
    """The target shown: once the count has passed it, up by `step` as often as it takes (step 0: it stays). A met
    goal shows met (10 / 10) until the next one counts."""
    if step <= 0 or count <= target:
        return target
    return min(MOST, target + step * math.ceil((count - target) / step))


def unread_words(settings: dict[str, Any], n: int) -> str:
    """The pop-up's line under Start From My Real Count: why the last reading left a place out ("" when none)."""
    goal = next((g for g in goals(settings) if g["n"] == n), None)
    if goal is None or not goal["real"]:
        return ""
    return " · ".join(dict.fromkeys(goal["unread"]))


def heard(settings: dict[str, Any], kind: str, platform: str, amount: int) -> dict[str, Any] | None:
    """The settings after one chat event (None: no goal counts it)."""
    if amount <= 0:
        return None
    changed = None
    for n in GOALS:
        tracks = settings.get(_key(n, ""), "")
        if kind not in KINDS_OF.get(tracks, ()):
            continue
        where = settings.get(_key(n, "from"), "all") or "all"
        if where not in ("all", platform) or tracks == "gifts" and platform != "tiktok":
            continue
        changed = changed or dict(settings)
        changed[_key(n, "count")] = min(MOST, _int(changed.get(_key(n, "count"))) + amount)
    return changed


# Real counts (Start From My Real Count) ------------------------------------------------------------------
# READINGS[(tracks, from)] = {"total", "parts" {place: n}, "unread" [why], "heard": follows/subs heard since, "at"}

READINGS: dict[tuple[str, str], dict[str, Any]] = {}
_ASKED: dict[tuple[str, str], float] = {}  # when each was last asked for (monotonic), so it's asked once at a time


def _twitch_total(tracks: str) -> int:
    from sprigcast.output import twitch_auth

    if tracks == "follows":
        data = twitch_auth.helix_get(lambda uid: f"/channels/followers?broadcaster_id={uid}&first=1",
                                     twitch_auth.FOLLOWERS_SCOPE)
        return int(data.get("total") or 0)
    data = twitch_auth.helix_get(lambda uid: f"/subscriptions?broadcaster_id={uid}&first=1",
                                 "channel:read:subscriptions")
    total = int(data.get("total") or 0)
    # Twitch counts the streamer's own sub to their channel; the dashboard and viewers don't
    try:
        own = twitch_auth.helix_get(lambda uid: f"/subscriptions?broadcaster_id={uid}&user_id={uid}",
                                    "channel:read:subscriptions").get("data")
    except Exception:  # noqa: BLE001  (Twitch says 404 when you aren't subscribed to yourself)
        own = None
    return max(0, total - (1 if own else 0))


def _youtube_total(tracks: str) -> int:
    from sprigcast.output import stream_details as sd

    def call(token: str) -> dict:
        return sd._yt(token, "GET", "channels?part=statistics&mine=true")

    items = sd._with_token("youtube", call).get("items") or [{}]
    stats = items[0].get("statistics") or {}
    if stats.get("hiddenSubscriberCount"):
        raise ValueError("your channel hides its subscriber count")
    return int(stats.get("subscriberCount") or 0)


def _kick_total(tracks: str) -> int:
    from sprigcast.output import stream_details as sd

    def call(token: str) -> dict:
        return sd._kick_channel(token)

    return int(sd._with_token("kick", call).get("active_subscribers_count") or 0)


def _worded(exc: Exception) -> bool:
    """An error already worded for the streamer (ours), not a raw one."""
    from sprigcast.output import stream_details, twitch_auth

    return isinstance(exc, (ValueError, twitch_auth.TwitchAuthError, stream_details.DetailsError))


TOTALS = {"twitch": _twitch_total, "youtube": _youtube_total, "kick": _kick_total}


def _signed_in(place: str) -> bool:
    if place == "twitch":
        from sprigcast.output import twitch_auth

        return bool(twitch_auth.connected_account())
    from sprigcast.output import stream_details

    return bool(stream_details.account(place))


def read_real(tracks: str, where: str) -> dict[str, Any]:
    """Each place's own total for a follows or subs goal, added together (worker thread: it asks the platforms).
    A place that can't tell, or isn't signed in, adds nothing and says why in "unread"."""
    parts: dict[str, int] = {}
    unread: list[str] = []
    for place in (PLACES if where == "all" else (where,)):
        label = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}.get(place, place)
        if (place, tracks) in CANT:
            unread.append(CANT[(place, tracks)])
            continue
        if not _signed_in(place):
            if where != "all":
                unread.append(f"Sign in to {label} in Settings › Going Live › Destinations to read it")
            continue
        try:
            parts[place] = TOTALS[place](tracks)
        except Exception as exc:  # noqa: BLE001  worded below; the goal keeps counting chat
            log.info("goal tracker: %s %s total not read (%s)", place, tracks, type(exc).__name__)
            unread.append(f"{label}: {str(exc).rstrip('.')}" if _worded(exc) else f"{label} didn't say")
    return {"total": min(MOST, sum(parts.values())), "parts": parts, "unread": unread, "heard": 0}


def _store_reading(key: tuple[str, str], reading: dict[str, Any]) -> None:
    import time

    if reading["parts"] or key not in READINGS:  # nothing read this time: keep the last good one
        READINGS[key] = {**reading, "at": time.monotonic()}


def ask_real(settings: dict[str, Any], now: float | None = None, force: bool = False) -> None:
    """Read the real counts these settings want, at most every READ_EVERY_S each, on a worker."""
    import time

    from sprigcast.core import workers

    now = time.monotonic() if now is None else now
    for goal in goals(settings):
        if not goal["real"]:
            continue
        key = (goal["tracks"], goal["from"])
        if not force and now - _ASKED.get(key, -1e9) < READ_EVERY_S:
            continue
        _ASKED[key] = now
        workers.run(lambda k=key: _store_reading(k, read_real(*k)), name="goal-real-count")


def _heard_real(kind: str, platform: str, amount: int) -> bool:
    """A follow or sub heard in chat moves a real count until the next reading. True when one moved."""
    moved = False
    for (tracks, where), reading in READINGS.items():
        if kind in KINDS_OF.get(tracks, ()) and where in ("all", platform):
            reading["heard"] += amount
            moved = True
    return moved


def number_text(n: int) -> str:
    return f"{n:,}"


def line_text(goal: dict[str, Any]) -> str:
    """count / target; past the target (Dew 12-08 sweep #31, "6 / 5" looked wrong) the target reached and the extra
    on top: "5 / 5 +1"."""
    count, target = goal["count"], goal["target"]
    if count > target:
        return f"{number_text(target)} / {number_text(target)} +{number_text(count - target)}"
    return f"{number_text(count)} / {number_text(target)}"


def card_height(rows, look=None) -> int:
    """The card's height: rows is how many goals, or a list of True/False (a goal shows each place's count under its
    bar). Every look draws the same card, so the look doesn't change it."""
    splits = [False] * max(1, rows) if isinstance(rows, int) else (list(rows) or [False])
    return 2 * PAD + (len(splits) - 1) * ROW + LINE + SPLIT * sum(map(bool, splits)) + 2 * cards.EDGE


def split_places(goal: dict[str, Any]) -> list[tuple[str, str]]:
    """A real count from all places: each place's own total under the bar (user 2026-12-08, "Please do").
    Which places show comes from the settings alone, so the card never changes size; one not read yet (or not
    signed in) shows a dash."""
    if not goal.get("real") or goal.get("from") != "all":
        return []
    parts = goal.get("parts") or {}
    return [(place, number_text(parts[place]) if place in parts else "—") for place in PLACES
            if (place, goal.get("tracks")) not in CANT]


# Simulate: a made-up event's kind (events.SIMULATED) and which goal kind it counts toward, and by how much
SIM_COUNTS = {"follow": ("follows", 1), "sub": ("subs", 1), "cheer": ("bits", 500)}
SIMULATE_S = 6.0  # a Simulate moment stays on the leaf this long


def _sim_kind(simulation: str) -> str:
    from sprigcast.events import SIMULATED

    return SIMULATED[simulation][1]


def _sim_tracks(simulation: str) -> str:
    """The goal kind a made-up event counts toward: a TikTok gift's coins are TikTok Coins, not bits."""
    tracks = SIM_COUNTS.get(_sim_kind(simulation), ("", 0))[0]
    return "gifts" if tracks == "bits" and simulation.startswith("tiktok:") else tracks


def simulated_rows(settings: dict[str, Any], simulation: str) -> list[dict[str, Any]]:
    """The goals with that made-up event counted (nothing saved): the matching goal one step on."""
    from sprigcast.events import SIMULATED

    rows = goals(settings)
    found = SIMULATED.get(str(simulation or ""))
    if found is None:
        return rows
    platform, kind = simulation.split(":")[0], found[1]
    tracks, amount = _sim_tracks(simulation), SIM_COUNTS.get(kind, ("", 0))[1]
    if kind == "cheer":
        amount = int(found[2].get("amount") or amount)
    for goal in rows:
        if goal["tracks"] == tracks and goal["from"] in ("all", platform):
            goal["count"] = min(MOST, goal["count"] + amount)
            goal["share"] = min(1.0, goal["count"] / goal["target"])
            goal["done"] = goal["count"] >= goal["target"]
            if goal["parts"] and platform in goal["parts"]:
                goal["parts"] = {**goal["parts"], platform: goal["parts"][platform] + amount}
    return rows


# The card -----------------------------------------------------------------------------------------


def _fit_count_font(font, look) -> None:
    """A tall number font (Night Canopy Pixel's Press Start 2P) is made smaller so its numbers stay off the bar
    above them; letters as tall as Nunito's keep their size."""
    from PySide6.QtGui import QFontMetricsF

    most = look.px(COUNT_PX) * 0.74  # Nunito's capitals are about this tall
    cap = QFontMetricsF(font).capHeight()
    if cap > most:
        font.setPixelSize(max(8, int(font.pixelSize() * most / cap) // 4 * 4))  # pixel letters stay crisp on 4s


def paint(settings: dict[str, Any], rows: list[dict[str, Any]], detail: float = 1.0):
    """The card: each goal a line (its name left, count / target right) with its bar under it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF

    look = cards.look_of(settings)
    # (user 2026-12-09) every look draws this card, the overlay family's ones (Night Canopy, Village Post, Pixel)
    # and the seasonal and holiday ones too: they were all one big-number layout before
    splits = [bool(split_places(g)) for g in rows]
    height = card_height(splits)
    image, p = painted.canvas(W, height, detail)
    x, y, w, h, _card, ink, look = cards.body(p, W, height, look, detail)
    # (a seasonal look's topper, corner piece and particles: cards.body draws them, clipped to the card's shape)
    name_font, count_font = QFont(), QFont()
    name_font.setFamilies(look.families(look.small_font))
    name_font.setWeight(QFont.Weight(look.small_weight) if look.small_weight else QFont.Weight.Bold)
    name_font.setPixelSize(look.px(NAME_PX))
    count_font.setFamilies(look.families(look.big_font))
    count_font.setWeight(QFont.Weight(look.big_weight) if look.big_weight else QFont.Weight.ExtraBold)
    count_font.setPixelSize(look.px(COUNT_PX))
    _fit_count_font(count_font, look)
    soft = QColor(ink)
    soft.setAlphaF(0.82 * ink.alphaF())
    if look.label:
        soft = style.qcolor(look.label)
    left, right = x + 30, x + w - 30
    shown = rows or [{"name": "Pick a goal in Settings", "count": 0, "target": 1, "share": 0.0, "done": False,
                      "empty": True}]
    place_font = QFont(name_font)
    place_font.setPixelSize(look.px(SPLIT_PX))
    count_m = QFontMetricsF(count_font)
    line = count_m.capHeight() + 18 + BAR  # one goal: its words, then its bar
    extra = SPLIT * sum(splits)
    top = y + (h - (len(shown) - 1) * ROW - line - extra) / 2
    for goal in shown:
        base = top + count_m.capHeight()
        number = "" if goal.get("empty") else cards.cased(line_text(goal), look.big_case)
        number_w = count_m.horizontalAdvance(number)
        p.setPen(soft)
        room = max(10.0, right - left - number_w - 16)
        # a long name gets smaller to fit before it's ever cut (user 2026-12-11: all words shown)
        name, fitted, _ = cards.fit_small(cards.cased(goal["name"], look.small_case), name_font, room, LEAST_PX)
        p.setFont(fitted)
        p.drawText(QPointF(left, base), name)
        if number:
            p.setFont(count_font)
            p.setPen(style.qcolor(look.accent) if goal["done"] else ink)
            p.drawText(QPointF(right - number_w, base), number)
        if look.shows("vine"):
            # full width, so a met goal's bar reaches its number's right end (24/7 stream, 12-26: it stopped 16 short);
            # a vine's leaf, which reaches past the bar's tip, keeps its room
            leaf = BAR * 1.1 if look.bar == "vine" and "leaf" not in look.hidden else 0.0
            cards._vine(p, QRectF(left, base + 18, right - left - leaf, BAR), goal["share"], ink, look.accent, look)
        places = [] if goal.get("empty") else split_places(goal)
        if places:  # each place's own count under the bar (user 2026-12-08, "Please do")
            p.setPen(soft)
            words = "   ".join(f"{NAMES_OF.get(place, place)} {count}" for place, count in places)
            words, fitted, _ = cards.fit_small(words, place_font, right - left, LEAST_PX)
            p.setFont(fitted)
            p.drawText(QPointF(left, base + 18 + BAR + SPLIT - 4), words)
            top += SPLIT
        top += ROW
    p.end()
    return image


@register(KIND)
class GoalTrackerSource(Source):
    label = "Goal Tracker"
    defaults = {
        "goal_1": "follows", "goal_1_from": "all", "goal_1_name": "", "goal_1_real": False, "goal_1_count": 0, "goal_1_raise": 0, "goal_1_target": 50,
        "goal_2": "subs", "goal_2_from": "all", "goal_2_name": "", "goal_2_real": False, "goal_2_count": 0, "goal_2_raise": 0, "goal_2_target": 10,
        "goal_3": "", "goal_3_from": "all", "goal_3_name": "", "goal_3_real": False, "goal_3_count": 0, "goal_3_raise": 0, "goal_3_target": 100,
        "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "",
        "text_scale": 100, "corners": "leaf", "custom_look": "",
    }
    choices = {**{_key(n, ""): TRACKS for n in GOALS}, **{_key(n, "from"): FROM for n in GOALS}}
    place_choices = {"bits": "twitch", "gifts": "tiktok"}  # (app/shown_places) offered while signed in there
    # (a coins goal on Mac or Linux, saved on Windows: shown by its name there, never offered)
    kept_choices = {_key(n, ""): NAMES for n in GOALS}
    # (Petal 2026-12-30: a 1,000,000 coins goal) typed numbers up to MOST, the box wide enough for seven digits
    typed = {_key(n, part): (least, MOST, 1, "1000000") for n in GOALS for part, least in
             (("count", 0), ("target", 1), ("raise", 0))}
    follows = {_key(n, "from"): (_key(n, ""), from_choices) for n in GOALS}  # the places that kind can come from
    longest = {_key(n, "name"): NAME_MOST for n in GOALS}  # fits the card beside its count, never cut
    # (Root, user's build 9 report) Count is read from the places while Start From My Real Count is on: greyed
    greys_when = {_key(n, "count"): ((_key(n, ""), _key(n, "real")),
                                     lambda v, n=n: v.get(_key(n, "")) in REAL_TRACKS and bool(v.get(_key(n, "real"))))
                  for n in GOALS}
    # (Root) why a real count is short: "Kick doesn't share a follower count", "Sign in to YouTube…", a Twitch error
    notes = {_key(n, "real"): ((_key(n, ""), _key(n, "from"), _key(n, "real")), lambda v, n=n: unread_words(v, n))
             for n in GOALS}
    labels = {**{_key(n, "real"): "Start From My Real Count" for n in GOALS},
              # (Petal's step pages) the step says which goal: the rows needn't say it again
              **{_key(n, part): words for n in GOALS for part, words in
                 (("", "What It Counts"), ("from", "From"), ("name", "Name on the Card"), ("count", "Count Now"),
                  ("target", "Target"), ("raise", "Raise Target By"))}}
    # (user 2026-12-27 "it ask for numbers so having off makes no sense") a switch, the number under it while it's on
    off_at_zero = {_key(n, "raise"): ("Raise the Target Once It's Met", 5) for n in GOALS}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Goal 1", ("goal_1", "goal_1_from", "goal_1_name", "goal_1_real", "goal_1_count",
                    "goal_1_target", "goal_1_raise")),
        ("Goal 2", ("goal_2", "goal_2_from", "goal_2_name", "goal_2_real", "goal_2_count",
                    "goal_2_target", "goal_2_raise")),
        ("Goal 3", ("goal_3", "goal_3_from", "goal_3_name", "goal_3_real", "goal_3_count",
                    "goal_3_target", "goal_3_raise")),
    )
    # (Petal plugins10, user OK 2026-12-27 "Looks good") each goal one line in Quick Start (what it counts, its
    # target, a bin; "+ Add a Goal"), the rest of each goal in Goal Details
    steps = (("Quick Start", tuple(k for n in GOALS for k in (_key(n, ""), _key(n, "target")))),
             ("Goal Details", tuple(k for n in GOALS for k in (_key(n, "from"), _key(n, "name"), _key(n, "real"),
                                                               _key(n, "count"), _key(n, "raise")))))
    panel_titles = {"Quick Start": "Goals"}
    row_list = {"step": "Quick Start", "details": "Goal Details", "rows": tuple((_key(n, ""), _key(n, "target")) for n in GOALS),
                "detail_rows": tuple(tuple(_key(n, p) for p in ("from", "name", "real", "count", "raise")) for n in GOALS),
                "named": tuple(_key(n, "name") for n in GOALS), "joiner": "to", "add": "+ Add a Goal", "remove": "Remove This Goal", "off": ""}
    shows_when = {"goal_1_from": ("goal_1", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_1_name": ("goal_1", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_1_real": ("goal_1", REAL_TRACKS),
                  "goal_1_count": ("goal_1", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_1_target": ("goal_1", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_1_raise": ("goal_1", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_2_from": ("goal_2", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_2_name": ("goal_2", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_2_real": ("goal_2", REAL_TRACKS),
                  "goal_2_count": ("goal_2", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_2_target": ("goal_2", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_2_raise": ("goal_2", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_3_from": ("goal_3", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_3_name": ("goal_3", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_3_real": ("goal_3", REAL_TRACKS),
                  "goal_3_count": ("goal_3", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_3_target": ("goal_3", ("follows", "subs", "bits", "gifts", "own")),
                  "goal_3_raise": ("goal_3", ("follows", "subs", "bits", "gifts", "own"))}
    sleeps = True  # off screen it does nothing
    keeps_picture = True  # back on screen, drawn again only if a number changed meanwhile
    sharp = True  # drawn at the size it's shown
    own_sprig = (W, START_H)  # the card with its two goals (the defaults)
    own_sprig_corner = "top_right"
    own_sprig_height = CARD_START  # (user 2026-12-08) starts 480 wide on 1080p, height by its shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """Its goals part way there (the pop-up's Preview, and its sprig in Build): no counts change."""
        s = {**cls.defaults, **settings}
        if simulation:  # Simulate (sweep #31): the sample's counts, then that event counted on its goal
            base = cls._sample_settings(s)
            return paint(s, simulated_rows(base, simulation), detail)
        ask_real(s)  # (user, build 9: Follows showed "1 / 1") a real count is read for the Preview too
        rows = goals(s)
        for n, goal in enumerate(rows):
            if goal["real"] and (goal["tracks"], goal["from"]) in READINGS:
                continue  # the real count as read, not a made-up one
            goal["count"] = max(goal["count"], round(goal["target"] * (0.64 - 0.2 * n)))
            goal["share"] = min(1.0, goal["count"] / max(1, goal["target"]))
            places = [place for place, _shown in split_places(goal)]
            if places and not goal["parts"]:  # a made-up split of the sample count, the first place the most
                first = round(goal["count"] * 0.7)
                goal["parts"] = {places[0]: first, **{p: (goal["count"] - first) // (len(places) - 1)
                                                      for p in places[1:]}}
        return paint(s, rows, detail)

    @classmethod
    def _sample_settings(cls, s: dict[str, Any]) -> dict[str, Any]:
        """The settings with each goal's count part way there, as the sample shows it."""
        out = dict(s)
        for n, goal in enumerate(goals(s)):
            out[_key(goal["n"], "count")] = max(goal["count"], round(goal["target"] * (0.64 - 0.2 * n)))
            out[_key(goal["n"], "real")] = False
        return out

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        """A made-up follow, sub or bits for each goal kind switched on, on the places that goal counts from."""
        from sprigcast.events import simulations_for

        s = {**cls.defaults, **settings}
        want = {(g["tracks"], g["from"]) for g in goals(s)}
        out = []
        for sid, label, place in simulations_for(SIM_COUNTS, ("twitch", "youtube", "kick", "tiktok")):
            tracks = _sim_tracks(sid)
            if place == "tiktok" and tracks != "gifts":
                continue  # (TikTok's own made-up event here is a gift, for a TikTok Coins goal)
            if tracks == "bits" and place != "twitch":  # Super Chats and Kicks are money, not bits
                continue
            if (tracks, "all") in want or (tracks, place) in want:
                out.append((sid, label, place))
        return out

    def simulate(self, simulation: str) -> bool:
        """The card with that event counted, on this leaf for a few seconds: no count saved."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        self._trial.show(simulated_rows(self.settings, simulation), SIMULATE_S)
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._trial = community.Trial()  # a Simulate moment (simulate)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)  # painted on the pictures lane, not the render thread
        self._h = card_height([bool(split_places(g)) for g in goals(self.settings)])
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, self._h

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()
        ask_real(self.settings, force=True)  # switched on, or a goal changed: read its real count now

    def wake(self) -> None:
        ask_real(self.settings)

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        rows = goals(settings)
        if any(g["real"] for g in rows):
            ask_real(settings)  # every READ_EVERY_S at most: a clock check otherwise
        trial = self._trial.now()
        if trial is not None:
            rows = trial
        key = (tuple((g["name"], g["count"], g["target"], tuple(sorted(g["parts"].items())), bool(split_places(g)))
                     for g in rows), cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint, dict(settings), rows, self.detail)
        if frame is not None and self._card.landed:
            self._h = card_height([row[4] for row in self._card.landed[0]])  # the card that landed
        return frame


# Counting: chat events, hotkeys, right-click and apps (all on the UI thread) ----------------------


def _trackers(api) -> list:
    return [s for s in api.col.sources if s.kind == KIND]


def _save(api, changed: list) -> None:
    if not changed:
        return
    commit_settings(api.host, changed, "goal tracker")
    try:
        send_event(api, "goal.changed", _get(api, {}))
    except Exception:  # noqa: BLE001
        log.debug("couldn't tell apps about the goals", exc_info=True)


def _on_event(api, message) -> None:
    if api is None:
        return
    amount = int(getattr(message, "count", 0) or 0)
    if amount > 0:
        _heard_real(message.kind, message.platform, amount)
    changed = []
    for source in _trackers(api):
        settings = heard(dict(source.settings), message.kind, message.platform, amount)
        if settings is not None:
            source.settings = settings
            changed.append(source)
    _save(api, changed)


def _wants(collection) -> bool:
    """Chats are read for a Goal Tracker only while one counts something chats tell (not only My own)."""
    for source in collection.sources:
        if source.kind == KIND and any(g["tracks"] in KINDS_OF for g in goals(source.settings)):
            return True
    return False


register_event_watcher(_on_event, wants=_wants)


def _change(api, sources, n: int, how) -> None:
    for source in sources:
        settings = dict(source.settings)
        key = _key(n, "count")
        settings[key] = max(0, min(MOST, how(_int(settings.get(key)))))
        source.settings = settings
    _save(api, list(sources))


def _which(data: dict) -> int:
    n = data.get("goal", 1)
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    if n not in GOALS:
        raise ApiError("bad_request", "goal must be 1, 2 or 3.")
    return n


def _number(data: dict, key: str) -> int:
    value = data.get(key)
    if isinstance(value, str):
        try:
            value = float(value.strip())  # web links send text
        except ValueError:
            pass
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ApiError("bad_request", f"{key} must be a number.")
    return int(value)


def _all(api) -> list:
    found = _trackers(api)
    if not found:
        raise ApiError("not_found", "Add a Goal Tracker first (+ → Plugins → Goal Tracker).")
    return found


def _add(api, data):
    amount = _number(data, "amount") if data.get("amount") is not None else 1
    _change(api, _all(api), _which(data), lambda c: c + amount)
    return _get(api, {})


def _set(api, data):
    n, sources = _which(data), _all(api)
    if data.get("count") is None and data.get("target") is None and data.get("raiseBy") is None:
        raise ApiError("bad_request", "Send count, target, raiseBy or more than one.")
    count = _number(data, "count") if data.get("count") is not None else None
    target = _number(data, "target") if data.get("target") is not None else None
    step = _number(data, "raiseBy") if data.get("raiseBy") is not None else None
    for source in sources:
        settings = dict(source.settings)
        if count is not None:
            settings[_key(n, "count")] = max(0, min(MOST, count))
        if target is not None:
            settings[_key(n, "target")] = max(1, min(MOST, target))
        if step is not None:  # Raise Target By (0: the target stays)
            settings[_key(n, "raise")] = max(0, min(MOST, step))
        source.settings = settings
    _save(api, sources)
    return _get(api, {})


def _get(api, data):
    found = _trackers(api)
    rows = goals(found[0].settings) if found else []
    return {"goals": [{"goal": g["n"], "name": g["name"], "tracks": g["tracks"], "from": g["from"],
                       "count": g["count"], "target": g["target"], "done": g["done"], "real": g["real"],
                       "parts": g["parts"], "unread": g["unread"],
                       "raiseBy": _int(found[0].settings.get(_key(g["n"], "raise")))} for g in rows]}


register_action("goal.add", "Add to a goal (amount, default 1; below 0 takes off).",
                {"goal": "1, 2 or 3", "amount": "?how much (default 1)"}, _add)
register_action("goal.set", "Set a goal's count, target and Raise Target By (a met goal moves on by this much; 0: "
                "it stays).", {"goal": "1, 2 or 3", "count": "?the count", "target": "?the target",
                               "raiseBy": "?how much the target goes up when met, 0 for never"}, _set)
register_action("goal.get", "Every goal's name, count and target.", {}, _get)


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    out = []
    for n in GOALS:
        out += [(f"goal:{n}:add", f"Goal {n}: add one"), (f"goal:{n}:take", f"Goal {n}: take one")]
    return out


def _run_hotkey(api, hid):
    parts = hid.split(":")
    if len(parts) != 3 or parts[0] != "goal" or not parts[1].isdigit() or int(parts[1]) not in GOALS:
        return None
    sources = _trackers(api)
    if not sources:
        return "Add a Goal Tracker first."
    _change(api, sources, int(parts[1]), (lambda c: c + 1) if parts[2] == "add" else (lambda c: c - 1))
    return None


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    if source is None or source.kind != KIND:
        return
    for goal in goals(source.settings):
        n = goal["n"]
        add(f"{goal['name']}: add one", lambda n=n: _change(api, [source], n, lambda c: c + 1))
        add(f"{goal['name']}: take one", lambda n=n: _change(api, [source], n, lambda c: c - 1))
        add(f"{goal['name']}: reset", lambda n=n: _change(api, [source], n, lambda c: 0))


register_item_menu(_menu)
