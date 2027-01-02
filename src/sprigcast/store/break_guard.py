"""Break & End Guard: breaks while you're live, and a heads-up before your stream limit.

Add Break & End Guard (+ → Plugins → Break & End Guard): it gets a sprig of its own with a card in the top left
corner of your bloom. Put it in your Break bloom too: while a break runs it shows "Back in 4:32" with a vine that
shrinks as the break runs out, and "Break in 2:10" in the minutes before one (Show "Break in").

How it goes, from when you go live (SprigCast knows that itself: no Streamer.bot, so it can't get stuck after a
stream):
    Every Every minutes (60) a break comes. With Start by itself on, a note in SprigCast says it starts in Warning
    minutes (5) and then it does: SprigCast puts your Break bloom on air for Break minutes (5) and then puts back
    what was on before (or the bloom in Back to). Off, the note asks: Take a break, or it asks again in 30 minutes.
    Halfway on: one break at the halfway point of your stream limit instead.
    Ads on breaks on: a Twitch ad (Ad length, 180 s) runs as the break starts, so viewers get the ad while you rest.
    Stream limit minutes (240) after going live: End warning minutes (15) before it, a note offers One more hour
    and the card says "Stream ends in 1:00". Goodbye minutes (3) before the limit, your Goodbye bloom goes on air (empty
    finds one with "just chatting", "chatting" or "goodbye" in its name; none found or 0: nothing changes), so you
    can say your goodbyes. At the limit, with Switch to ending on, your Ending bloom goes on air (put
    the Random Clip Player there and your clips play). Then, with Go offline on:
        an ad at the end    a Twitch ad of Ad length; while it runs your Ending bloom stays on, and the raid
                            happens within it
                            (Twitch won't run one: not Affiliate yet, or ads cooling down: No-ad wait, 90 s, instead)
        a raid              SprigCast looks for someone live: your Raid box (Twitch names, commas between) first,
                            then channels you follow (Raid followed), then your own category (Raid category).
                            The first list with anyone live wins, and from it the channel with the fewest viewers
                            (a random one if tied). The raid starts inside the ad (or No-ad wait), 100 s before
                            it runs out, so the stream ends as the ad does once Twitch's 90 s raid countdown is
                            through (a shorter one: the stream ends 95 s after the raid starts). The card shows
                            the name with its game, "Raid in 1:25" and Next Stop on top. Nobody live anywhere: no
                            raid, and the stream ends as the ad does
                            Viewer raid picks on: viewers add channels to the Raid box for the night with a
                            "Suggest a raid" channel point reward SprigCast makes (Raid pick cost, 500)
        offline             every place ends at the same moment (Stop recording too, off: a recording stops
                            with it; left off, a recording keeps going)
    Raid clip on: while Twitch counts the raid down, one of the raided channel's most-watched clips plays on your
    Ending bloom in a browser leaf called Raid clip (made the first time, fitted where your Random Clip Player
    sits on that bloom, else in the middle; move and size it as you like after), with
    Twitch's own clip player. Your Random Clip Player stops for it and goes on after.
    TikTok: the guard never stops or starts TikTok (user, 2026-12-11); TikTok stays on whatever
    bloom shows, like every other place. Older TikTok settings are kept but do nothing.
    The note at the limit has Stay Live: SprigCast stays live and nothing more happens.
    A break that would run into the end warning is skipped. Going off air ends everything (a break too).
    Ads, raids and raid picks need Twitch's channel:edit:commercial, channel:manage:raids, user:read:follows and
    channel:manage:redemptions permissions: if you connected Twitch before SprigCast asked for them, connect Twitch
    once more in Settings › Going Live › Destinations.

Break bloom and Ending bloom: a bloom's name; empty finds one with "break", "brb" or
"be right back" (or "end") in its name.
Every 0 turns breaks off, Stream limit 0 the limit.

From a hotkey (Tools → Hotkeys → Plugins), a right-click on it, the Stream Deck or an app:
    {"do": "break.start"}                     a break now ("minutes": 10 for a longer one)
    {"do": "break.end"}                       back now
    {"do": "break.later", "minutes": 30}      the next break later
    {"do": "end.later", "minutes": 60}        the limit later
    {"do": "end.in", "minutes": 10}           the limit 10 minutes from now (sooner or later)
    {"do": "break.get"}                       {"onBreak", "breakLeft", "nextBreakIn", "endIn"} (seconds or null)
    {"do": "end.stop"}                        stop the ending: stay live
    {"do": "break.pause"}                     Pause or Resume: every clock (next break, break left, stream
                                              limit) holds still until you resume ("on": true or false)
Apps hear "break.started", "break.ended", "stream.limit", "ad.started" and "ad.ended" ({"seconds", "during": "break"
or "end"}) and "end.changed" ({"step": "ad", "wait", "raid" or "offline", "seconds"}; a raid adds "raid", "raidLogin" and
"from": "raid box", "followed" or "category"). StreamBridge follows these (TikTok
pauses on a break and ends at the Ending bloom) instead of keeping a clock of its own.

The notes are only in SprigCast, never on stream. The card is SprigCast's clock card with a cup.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import replace
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, register_action, send_event
from sprigcast.core import cards, family, moments, painted
from sprigcast.core.scene import CARD_START
from sprigcast.core.cards import clock_text
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import live_for_viewers, output_since, register_hotkeys, register_item_menu
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

# User 2026-12-11 (decision card): "Turn all TikTok actions off". The guard never
# stops or starts TikTok, even where an older setting asked it to.
TIKTOK_ACTIONS = False

PLUGIN = {"id": "break_guard", "name": "Break & End Guard", "version": 78, "adds": "Source",
          "works_with": "Any place you go live",
          "about": "Breaks while you're live (your Break bloom, then back), and a heads-up before your stream limit.",
          "new": "The Ads step has a row that opens Ad Break Countdown. "
                 "Before: A phone linked from anywhere buzzes when the stream is about to end by itself. Before: only the PC showed it."}

KIND = "break_guard"
H = cards.H
W = 560
ASK_AGAIN_S = 30 * 60.0  # a break not taken is asked about again this much later
RAID_WAIT_S = 95.0  # Twitch's raid countdown is 90 s: the stream ends just after the raid goes through
# (user 2026-12-20 "the raiding should be timed with the ads, so the stream ends when the break timer ends") the raid
# starts inside the ending's ad (or No-ad wait), early enough that every place ends as that timer runs out:
# RAID_LEAD_S before it, the extra seconds for asking Twitch who's live
RAID_LEAD_S = RAID_WAIT_S + 5.0
# The "break soon" and "ending" cards show for FLASH_S at a few moments, not the whole warning (user 2026-12-08:
# "it should show for a few seconds ... so it does not just stay on screen all the time").
FLASH_S = 10.0
CARD_TIMES = (("quarters", "Every Quarter"), ("always", "The Whole Time"))


def card_moments(warn: float) -> list[float]:
    """Seconds left when the card shows, each for FLASH_S (user 2026-12-08 picked exact quarters): 15 min warning
    -> 15:00, 11:15, 7:30 and 3:45."""
    return [warn, warn * 0.75, warn * 0.5, warn * 0.25]


# (user 2026-12-20 "show the timer fully when 30 seconds remain so i can know when it is about to end, right now i
# am talking and it switch on me without warning") the card stays up for the last LAST_S before every switch
LAST_S = 30.0


def flashing(s: dict[str, Any], left: float, warn: float, since: float | None, now: float,
             switches: tuple[float, ...] = (0.0,)) -> bool:
    """Is the card on now? left: seconds to the break or the end; since: when the warning came (a late one, after
    the limit moved, still shows first); switches: how many seconds before the end a bloom changes (0, and the
    Goodbye bloom's minutes before the limit): the card shows the whole last LAST_S before each."""
    if s.get("card_times") == "always":
        return True
    if since is not None and now - since < FLASH_S:
        return True
    if any(0.0 <= left - switch <= LAST_S for switch in switches):
        return True
    return any(mark - FLASH_S < left <= mark for mark in card_moments(warn))


END_MESSAGE = "That's the stream for today! Thank you all for hanging out. A quick break, then we're off on a raid!"
RAID_MESSAGE = "Next stop: {name} playing {game}! Come with us: https://twitch.tv/{login}"
AD_LENGTHS = ((30, "30 seconds"), (60, "1 minute"), (90, "90 seconds"), (120, "2 minutes"), (150, "150 seconds"),
              (180, "3 minutes"))
LOOK_EVERY_MS = 1000


def _minutes(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        return default * 60.0
    return (max(low, min(high, value)) if math.isfinite(value) else default) * 60.0


def every_s(s):
    if s.get("halfway", False):
        return 0.0  # one break, at the halfway point (first_break_s)
    return _minutes(s, "every", 60, 0, 360) if float(s.get("every", 60) or 0) > 0 else 0.0


def first_break_s(s):
    """From going live to the first break: halfway through the stream limit, or Every minutes."""
    if s.get("halfway", False):
        return limit_s(s) / 2
    return every_s(s)


def ad_s(s) -> int:
    try:
        value = int(float(s.get("ad_seconds", 180)))
    except (TypeError, ValueError):
        return 180
    return max(30, min(180, value))


def no_ad_wait_s(s) -> float:
    try:
        value = float(s.get("no_ad_wait", 90))
    except (TypeError, ValueError):
        return 90.0
    return max(0.0, min(600.0, value)) if math.isfinite(value) else 90.0


def warn_s(s):
    return _minutes(s, "warn", 5, 1, 15)


def break_s(s):
    return _minutes(s, "break_minutes", 5, 1, 60)


def limit_s(s):
    # From 1 minute, as the field takes: a 10-minute limit quietly became 30 with no word of it (Dew, build 19)
    return _minutes(s, "limit", 240, 1, 1440) if float(s.get("limit", 240) or 0) > 0 else 0.0


def end_warn_s(s):
    return _minutes(s, "end_warn", 15, 1, 60)


def goodbye_s(s):
    """How long before the limit the Goodbye bloom goes on (user 2026-12-17: "when 3 mins left it switch to just
    chatting and then after it ends switch to ending sequence"); 0 turns it off."""
    try:
        value = float(s.get("goodbye_minutes", 3) or 0)
    except (TypeError, ValueError):
        value = 3.0
    return max(0.0, min(60.0, value)) * 60.0 if math.isfinite(value) else 0.0


GOODBYE_WORDS = ("just chatting", "chatting", "goodbye")


# The guard: what's due, as events the window acts on (plain logic, so it's tested without a window) -------


class Guard:
    """Times are time.monotonic(). tick() returns events: ("break_soon", secs), ("ask_break",), ("break_start",),
    ("break_end",), ("end_soon", secs), ("goodbye",), ("end",), ("finish_next", step). The card reads break_until, break_len,
    next_break and warned. The ending after the limit goes step by step (finish): "starting" (asking Twitch for
    the ad), "ad" or "wait", "raid", then "offline"."""

    def __init__(self):
        self.lock = threading.Lock()
        self.stream: float | None = None
        self.next_break: float | None = None
        self.warned = False
        self.warned_at: float | None = None
        self.end_warned_at: float | None = None
        self.break_until: float | None = None
        self.break_len = 0.0
        self.end_at: float | None = None
        self.end_warned = False
        self.goodbye_said = False
        self.ended = False
        self.finish_step: str | None = None
        self.finish_at: float | None = None
        self.finish_by: float | None = None  # when the ending's ad (or No-ad wait) runs out: offline then
        self.raiding = ""  # who the raid goes to, for the card ("Next stop: …")
        self.raiding_game = ""
        self.picks: list[str] = []  # tonight's raid suggestions from viewers (channel point reward)
        self.pickers: set[str] = set()  # viewers (Twitch ids) who suggested one this stream
        # (user 2026-12-23 "pause the break and end guard ... incase i am doing something") while paused every
        # clock holds still (next break, break left, stream limit); Resume moves them all on by the time paused
        self.paused_at: float | None = None

    def tick(self, s: dict[str, Any], live_since: float | None, now: float) -> list[tuple]:
        out: list[tuple] = []
        with self.lock:
            if live_since != self.stream:
                if self.break_until is not None and live_since is None:
                    out.append(("break_over",))  # off air mid-break: nothing to put back on air
                self.stream = live_since
                self.break_until, self.warned, self.end_warned, self.ended = None, False, False, False
                self.goodbye_said = False
                self.finish_step = self.finish_at = self.finish_by = None
                self.raiding = self.raiding_game = ""
                self.picks, self.pickers = [], set()
                self.paused_at = None  # a pause ends with the stream
                first, limit = first_break_s(s), limit_s(s)
                self.next_break = live_since + first if live_since is not None and first else None
                self.end_at = live_since + limit if live_since is not None and limit else None
            if live_since is None or self.paused_at is not None:
                return out
            if self.break_until is not None and now >= self.break_until:
                self.break_until = None
                out.append(("break_end",))
            if self.next_break is not None and self.end_at is not None and (
                    self.next_break + break_s(s) > self.end_at - end_warn_s(s)):
                self.next_break = None  # it would run into the end: skipped
            if self.next_break is not None and self.break_until is None:
                if s.get("auto_break", True):
                    if not self.warned and now >= self.next_break - warn_s(s):
                        self.warned, self.warned_at = True, now
                        out.append(("break_soon", max(0.0, self.next_break - now)))
                    if now >= self.next_break:
                        out.append(("break_start",))
                        self._start(s, now, break_s(s))
                elif now >= self.next_break:
                    self.next_break = now + ASK_AGAIN_S
                    out.append(("ask_break",))
            if self.end_at is not None:
                if not self.end_warned and now >= self.end_at - end_warn_s(s):
                    self.end_warned, self.end_warned_at = True, now
                    out.append(("end_soon", max(0.0, self.end_at - now)))
                goodbye = goodbye_s(s)
                if (goodbye and not self.goodbye_said and not self.ended and self.break_until is None
                        and self.finish_step in (None, "stopped") and self.end_at - goodbye <= now < self.end_at):
                    self.goodbye_said = True  # (a break running waits: the switch comes when it's over)
                    out.append(("goodbye",))
                if not self.ended and now >= self.end_at:
                    self.ended = True
                    out.append(("end",))
            if self.finish_step is not None and self.finish_at is not None and now >= self.finish_at:
                step, self.finish_at = self.finish_step, None  # the window says what comes next
                out.append(("finish_next", step))
        return out

    def pause(self, now: float) -> bool:
        """Hold every clock; False when not live, already paused, or the ending (ad, raid, offline) is running."""
        with self.lock:
            if self.stream is None or self.paused_at is not None or self.finish_step not in (None, "stopped"):
                return False
            self.paused_at = now
            return True

    def resume(self, now: float) -> bool:
        with self.lock:
            if self.paused_at is None:
                return False
            held, self.paused_at = max(0.0, now - self.paused_at), None
            for key in ("next_break", "break_until", "end_at", "warned_at", "end_warned_at"):
                if getattr(self, key) is not None:
                    setattr(self, key, getattr(self, key) + held)
            return True

    def finish(self, step: str, seconds: float | None, now: float) -> None:
        """The ending's next step, done in `seconds` (None: waiting on Twitch)."""
        with self.lock:
            if self.finish_step == "stopped":
                return  # Stop was pressed meanwhile
            self.finish_step = step
            self.finish_at = None if seconds is None else now + seconds

    def finish_within(self, step: str, seconds: float, now: float) -> None:
        """The ending's ad (or No-ad wait) of `seconds`: the raid starts RAID_LEAD_S before it runs out, so the
        stream ends with it (a short one: the raid starts now and the stream ends once it goes through)."""
        with self.lock:
            if self.finish_step == "stopped":
                return
            self.finish_step, self.finish_by = step, now + seconds
            self.finish_at = now + max(0.0, seconds - RAID_LEAD_S)

    def ending_left(self, now: float) -> float:
        """Seconds until the ending's ad (or No-ad wait) runs out (0 once it has): with no raid, offline then."""
        with self.lock:
            return 0.0 if self.finish_by is None else max(0.0, self.finish_by - now)

    def raid_wait(self, now: float) -> float:
        """Seconds from a raid starting now until every place ends: the ad's end, never before Twitch's countdown."""
        return max(RAID_WAIT_S, self.ending_left(now))

    def stop_finish(self) -> bool:
        with self.lock:
            going = self.finish_step not in (None, "stopped")
            self.finish_step, self.finish_at = "stopped", None
            return going

    def _start(self, s, now: float, length: float) -> None:
        self.break_until, self.break_len, self.warned = now + length, length, False
        every = every_s(s)  # 0 with Halfway: that was the one break
        self.next_break = now + length + every if every else None

    def start(self, s, now: float, length: float | None = None) -> None:
        with self.lock:
            self._start(s, now, break_s(s) if length is None else length)

    def stop(self, now: float) -> bool:
        with self.lock:
            on = self.break_until is not None
            self.break_until = None
            return on

    def later(self, seconds: float, now: float, end: bool = False) -> None:
        with self.lock:
            if end:
                if self.end_at is not None:
                    self.end_at = max(self.end_at, now) + seconds
                    self.end_warned = self.ended = self.goodbye_said = False
                    if self.finish_step != "stopped":
                        self.finish_step = self.finish_at = self.finish_by = None
            elif self.next_break is not None:
                self.next_break, self.warned = max(self.next_break, now) + seconds, False

    def end_by_hand(self, now: float) -> bool:
        """The Ending bloom went on air by hand before the limit: the ending starts now (the next tick says "end").
        False when not live, or the ending already started."""
        with self.lock:
            if self.stream is None or self.ended or self.finish_step not in (None, "stopped"):
                return False
            self.end_at, self.end_warned, self.ended, self.goodbye_said = now, True, False, True
            self.finish_step = self.finish_at = self.finish_by = None
            self.break_until = None  # a break running is over: the ending wins
            return True

    def end_in(self, seconds: float, now: float) -> bool:
        """The stream limit moves to `seconds` from now (sooner or later); False while not live."""
        with self.lock:
            if self.end_at is None:
                return False
            self.end_at = now + seconds
            self.end_warned = self.ended = self.goodbye_said = False
            if self.finish_step != "stopped":
                self.finish_step = self.finish_at = self.finish_by = None
            return True

    def card(self, s: dict[str, Any], now: float) -> tuple[str, float | None] | None:
        """What the card shows: ("break", seconds left) during a break, ("soon", …) before one, ("end", …) before the
    limit, ("raid", …) while the raid counts down, or None. Paused, it holds still where the pause began."""
        with self.lock:
            now = self.paused_at if self.paused_at is not None else now
            if self.break_until is not None:
                return "break", max(0.0, self.break_until - now)
            if self.finish_step == "raid" and self.raiding and self.finish_at is not None:
                return "raid", max(0.0, self.finish_at - now)
            if (self.warned and s.get("show_break_in", True) and self.next_break is not None
                    and s.get("auto_break", True)):
                left = max(0.0, self.next_break - now)
                return ("soon", left) if flashing(s, left, warn_s(s), self.warned_at, now) else None
            if self.end_warned and not self.ended and self.end_at is not None and s.get("show_end_in", True):
                left = max(0.0, self.end_at - now)
                switches = (0.0, goodbye_s(s)) if goodbye_s(s) and not self.goodbye_said else (0.0,)
                return ("end", left) if flashing(s, left, end_warn_s(s), self.end_warned_at, now, switches) else None
            return None

    def answer(self, now: float) -> dict[str, Any]:
        with self.lock:
            paused = self.paused_at is not None
            now = self.paused_at if paused else now
            def left(t):
                return None if t is None else max(0, round(t - now))
            return {"onBreak": self.break_until is not None, "breakLeft": left(self.break_until),
                    "nextBreakIn": left(self.next_break), "endIn": left(self.end_at),
                    "ending": self.finish_step if self.finish_step not in (None, "stopped") else None,
                    "paused": paused}


GUARD = Guard()


def card_words(s: dict[str, Any], what: str, left: float, length: float) -> cards.Words:
    shown = clock_text(math.ceil(left - 1e-6))
    if what == "break":
        big = f"{str(s.get('text', '') or 'Back in').strip()} {shown}"
        share = left / length if length > 0 else 0.0
        return cards.Words(big, str(s.get("label", "") or "").strip(), badge="cup", vine=max(0.0, min(1.0, share)),
                           eyebrow="Break", chip="On Break")  # (user 2026-12-06, plugin looks redesign) top line
    if what == "end":
        return cards.Words(f"Stream ends in {shown}", "Thanks for hanging out", badge="cup", eyebrow="Stream Ending",
                           chip="Last Minute" if left <= 60 else "Soon",
                           share=max(0.0, min(1.0, left / (60.0 if left <= 60 else 300.0))))
    if what == "raid":  # (user 2026-12-20, a cut-off raid card) the countdown on the top line, the game on its own
        return cards.Words(GUARD.raiding, GUARD.raiding_game or "Thanks for hanging out", badge="cup",
                           eyebrow=f"Raid in {shown}", chip="Next Stop", mark=GUARD.raiding or "",
                           tight=True)
    return cards.Words(f"Break in {shown}", "Quick break coming", badge="cup", eyebrow="Break", chip="Soon",
                       share=max(0.0, min(1.0, left / 300.0)))


def paint_fitted(words: cards.Words, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    raid = words.eyebrow.startswith("Raid")
    if raid and not cards._eyebrow_shown(words, look):  # a look without the top line: the countdown under the name
        words = replace(words, small=f"{words.small} · {words.eyebrow.lower()}")
    if family.wanted(look):  # (173) the mockup's card: a ring timer, the time, the line, a bar
        soon = family.AMBER if words.chip == "Soon" else family.LEAF
        accent = family.TWITCH if raid else family.RED if words.eyebrow == "Stream Ending" else soon
        share = words.vine if words.vine is not None else words.share if words.share is not None else 1.0
        head, _, clock = words.big.rpartition(" ")
        timed = ":" in clock and not raid
        small = words.small if words.eyebrow != "Break" or words.chip == "Soon" else (words.small or "Be right back")
        if timed and words.chip == "Soon":
            small = f"{head} · {words.small}" if words.small else head
        card = family.Card(540, 220, accent, words.eyebrow, ((words.chip, ""),) if words.chip else (),
                           ("ring", share, "hour"), clock if timed else words.big, timed, small, ("bar", share))
        return family.paint(card, look, H, detail)
    # (user 2026-12-08) one box for Break soon, Break, Ending (a raid's name is drawn smaller to fit): it never jumps
    states = [card_words(settings, what, 1.0, 1.0) for what in ("soon", "break", "end")]
    shows = [settings.get(k, BreakGuardSource.defaults[k]) for k in ("warn", "end_warn", "break_minutes")]
    hours = max(float(v or 0) for v in shows) >= 60  # a clock that can read 1:00:00
    width = cards.card_width(cards.steady(words, states, own=not raid,
                                          widest="0:00:00" if hours else "00:00"), look)
    return cards.paint(width, words, detail=detail, look=look)


@register(KIND)
class BreakGuardSource(Source):
    label = "Break & End Guard"
    defaults = {"every": 60, "warn": 5, "break_minutes": 5, "auto_break": True, "break_bloom": "", "back_to": "",
                "limit": 240, "end_warn": 15, "goodbye_minutes": 3, "goodbye_bloom": "", "end_bloom": "", "auto_end": True, "show_break_in": True,
                "show_end_in": True, "card_times": "quarters",
                "halfway": False, "break_ads": True, "ad_seconds": 180, "end_ad": True, "no_ad_wait": 90,
                "raid_to": "", "end_chat": True, "end_message": END_MESSAGE, "raid_message": RAID_MESSAGE,
                "raid_followed": True, "raid_category": True, "viewer_raid_picks": False,
                "raid_pick_cost": 500, "raid_clip": True, "go_offline": True, "stop_recording": False,
                "start_bloom": "", "tiktok_after_starting": False, "tiktok_breaks": False, "tiktok_off_at_ending": True,
                "text": "Back in", "label": "Be right back",
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "",
                "text_scale": 100, "corners": "leaf", "custom_look": ""}
    choices = {"ad_seconds": AD_LENGTHS, "card_times": CARD_TIMES}
    ranges = {"no_ad_wait": (0, 600, 5, " s"), "raid_pick_cost": (1, 100000, 50, " points")}
    # (user 2026-12-05 "one long list") V1's pop-up: titled cards, bloom pickers, minutes outside the boxes
    cards = (("Breaks", ("every", "warn", "break_minutes", "break_bloom", "back_to", "auto_break", "halfway",
                         "show_break_in")),
             ("Stream Limit", ("limit", "end_warn", "goodbye_minutes", "goodbye_bloom", "end_bloom", "auto_end",
                               "show_end_in", "go_offline",
                               "stop_recording")),
             ("Twitch Ads", ("ad_seconds", "break_ads", "end_ad", "no_ad_wait")),
             ("Raid", ("raid_to", "raid_followed", "raid_category", "raid_clip", "viewer_raid_picks",
                       "raid_pick_cost")),
             ("Chat Messages", ("end_chat", "end_message", "raid_message")),
             ("Card Words", ("label", "text", "card_times")))
    # (user 2026-12-22, Petal's step pages) the same settings as the cards, as numbered steps
    # (user 2026-12-27 "Looks good" on Petal's plugins12) Quick Start holds what you set first; the rest is under More
    short_text = ("text",)  # (Petal 12-31) two words don't need a tall box
    labels = {"every": "Break Every", "limit": "Stream Length", "text": "Words Before the Time",
              "label": "Small Words Under It"}
    off_at_zero = {"every": ("Break Reminders", 60), "limit": ("Stream Limit", 240)}
    steps = (("Quick Start", ("every", "limit")),
             ("Breaks", ("warn", "break_minutes", "break_bloom", "back_to", "auto_break", "halfway", "show_break_in")),
             ("Ending", ("end_warn", "goodbye_minutes", "goodbye_bloom", "end_bloom", "auto_end", "show_end_in",
                         "go_offline", "stop_recording", "end_chat", "end_message")),
             ("Ads", ("ad_seconds", "break_ads", "end_ad", "no_ad_wait")),
             ("Raid", ("raid_to", "raid_followed", "raid_category", "raid_clip", "raid_message", "viewer_raid_picks",
                       "raid_pick_cost")),
             ("The Card", ("card_times", "text", "label")))
    step_platforms = {"Raid": "twitch", "Ads": "twitch"}  # greyed with Sign In until Twitch is signed in
    see_also = {"Ads": ("Show a Countdown on Stream", "ad_break", "Ad Break Countdown")}  # this one starts the ads
    long_text = ("end_message", "raid_message")  # whole chat messages show (Petal)
    # (user 2026-12-10 "remove tiktok from the list") no TikTok tab; its settings keep what was saved
    unshown = ("start_bloom", "tiktok_after_starting", "tiktok_breaks", "tiktok_off_at_ending")
    shows_when = {"raid_pick_cost": ("viewer_raid_picks", (True,)), "no_ad_wait": ("end_ad", (True,)),
                  "end_message": ("end_chat", (True,)), "raid_message": ("end_chat", (True,))}
    units = {"every": "min", "warn": "min", "break_minutes": "min", "limit": "min", "end_warn": "min",
             "goodbye_minutes": "min"}
    bloom_keys = ("break_bloom", "back_to", "goodbye_bloom", "end_bloom", "start_bloom")
    placeholders = {"break_bloom": "Finds a Break or BRB Bloom", "back_to": "What Was On Before",
                    "goodbye_bloom": "Finds a Just Chatting Bloom", "end_bloom": "Finds an Ending Bloom", "start_bloom": "Finds a Starting Soon Bloom",
                    "raid_to": "Twitch Names, Commas Between"}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (round(H * 540 / 220), H)  # the family card's own shape (540 x 220), drawn H tall
    own_sprig_corner = "top_left"
    own_sprig_height = CARD_START  # (user 2026-12-08) starts 480 wide on 1080p, height by its shape
    channel_order = painted.Frame.channel_order

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        self._w = W
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        shown = GUARD.card(settings, time.monotonic())
        if shown is None:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        words = card_words(settings, shown[0], shown[1], GUARD.break_len)
        key = (words.big, words.small, round(words.vine or 0, 3), cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, words, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame


# The window's side: a look every second, while a guard is in the garden --------------------------------


def _window_api():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else []:
        if isinstance(getattr(type(widget), "api", None), property) and getattr(widget, "control", None) is not None:
            try:
                return widget.api
            except Exception:
                return None
    return None


def _settings(api) -> dict[str, Any] | None:
    found = [s for s in api.col.sources if s.kind == KIND]
    return {**BreakGuardSource.defaults, **found[0].settings} if found else None


def find_bloom(api, name: str, words: tuple[str, ...]):
    """The bloom called name, or (name empty) the first whose name has one of words in it; None if none."""
    name = str(name or "").strip()
    if name:
        try:
            return api._bloom({"bloom": name})
        except ApiError:
            return None
    for bloom in api._blooms():
        if any(w in bloom.name.lower() for w in words):
            return bloom
    return None


# "be right back": SprigCast's own starter bloom, and "NC Be Right Back" on the PC, which "brb" missed (Dew, build 48)
BREAK_WORDS = ("break", "brb", "be right back")
_back: dict[str, str] = {}  # canvas -> bloom on air before the break
_end_back: dict[str, str] = {}  # canvas -> bloom on air before the Ending went on (Stop puts it back)


def _remember(api, keep: dict[str, str], bloom) -> None:
    """What was on air on each shape before `bloom` goes on: never `bloom` itself, so a second start keeps the first
    answer (user 2026-12-07)."""
    keep.update({canvas: scene_id for canvas, scene_id in api.col.active_scenes.items() if scene_id != bloom.id})
    for canvas in [c for c in keep if c not in api.col.active_scenes]:
        del keep[canvas]


def _put_back(api, keep: dict[str, str]) -> None:
    known = {s.id for s in api.col.scenes}
    for canvas, scene_id in keep.items():
        if scene_id in known:
            api.col.active_scenes[canvas] = scene_id
    keep.clear()
    api.host.commit("program")


_last_note = {"title": ""}


def _note(api, title: str, detail: str = "", link: str = "", on_click=None, ms: int = 15000) -> None:
    """A note over the window. It always says who it's from (user's live 2026-12-31: the stream limit's notice was
    taken for Streamer Punishments')."""
    say = getattr(api.host, "_saved_note", None)
    if say is None:
        return
    who = tr("Break & End Guard")
    _last_note["title"] = title
    try:
        say(title, None, detail=tr("{name}: {value}", name=who, value=tr(detail)) if detail else who,
            link=tt(link) if link else "", on_click=on_click, ms=ms, kind="warn")
    except Exception:  # noqa: BLE001
        log.debug("break guard: couldn't show the note", exc_info=True)


def _let_go_note(api) -> None:
    """Fade our last note out, if it's still up: what it said is over."""
    note = getattr(api.host, "saved_note", None)
    if note is not None and _last_note["title"]:
        note.let_go(_last_note["title"])
    _last_note["title"] = ""


def clock_at(seconds: float) -> str:
    """The time of day `seconds` from now, as this computer writes it ("10:31 PM", "22:31")."""
    from PySide6.QtCore import QLocale, QTime

    then = time.localtime(time.time() + max(0.0, seconds))
    return QLocale().toString(QTime(then.tm_hour, then.tm_min), QLocale.FormatType.ShortFormat)


def one_more_hour(api) -> None:
    GUARD.later(3600, time.monotonic(), end=True)
    left = GUARD.answer(time.monotonic())["endIn"]
    log.info("break guard: One More Hour pressed on the note; the stream limit is now in %s s", left)


def not_now(api) -> None:
    GUARD.later(ASK_AGAIN_S, time.monotonic())
    log.info("break guard: Not Now pressed on the note; the break waits %d min", ASK_AGAIN_S // 60)


def end_break_now(api, settings: dict[str, Any]) -> None:
    if GUARD.stop(time.monotonic()):
        log.info("break guard: End the Break pressed on the note")
        finish_break(api, settings)


def ending_s(api, settings: dict[str, Any]) -> float:
    """How long the ending takes: its ad, or the No-ad wait (the raid runs inside it)."""
    ad = settings.get("end_ad", True) and _twitch_live(api)
    return float(ad_s(settings)) if ad else no_ad_wait_s(settings)


def _event(api, name: str, data: dict) -> None:
    if name == "end.changed":  # the window's ending card (Bramble) hears it too, without polling
        from sprigcast import community

        community.ending_changed(data)
    try:
        send_event(api, name, data)
    except Exception:  # noqa: BLE001
        log.debug("break guard: couldn't tell apps %s", name, exc_info=True)


def _off_thread(job, name: str) -> None:
    threading.Thread(target=job, name=f"break-guard-{name}", daemon=True).start()


def _twitch_live(api) -> bool:
    """Live, with Twitch connected (ads and raids are Twitch's; Twitch answers "not live" itself when it isn't one
    of the places going out). Never for a Test Only stream: viewers would get an ad for a stream they can't see."""
    if live_for_viewers() is None:
        return False
    try:
        from sprigcast.output import twitch_auth

        return bool(twitch_auth.connected_account())
    except Exception:  # noqa: BLE001
        return False


_said_missing: set[str] = set()


def _twitch_reason(exc: Exception) -> str:
    return str(exc) or type(exc).__name__


def run_ad(api, settings: dict[str, Any], on: str, then=None) -> None:
    """A Twitch ad of Ad length, off the window's thread. then(seconds or None) once Twitch answered."""
    seconds = ad_s(settings)

    def job() -> None:
        from sprigcast.output import twitch_auth

        ran = None
        try:
            ran = twitch_auth.start_ad(seconds)
            log.info("break guard: a %d s Twitch ad started (%s)", ran, on)
            _event(api, "ad.started", {"seconds": ran, "during": on})
            ended = threading.Timer(float(ran), _event, (api, "ad.ended", {"seconds": ran, "during": on}))
            ended.daemon = True
            ended.start()
        except twitch_auth.MissingScope:
            if "ads" not in _said_missing:
                _said_missing.add("ads")
                _note_later(api, tr("Twitch ads need one more permission"),
                            "Connect Twitch again once in Settings › Going Live › Destinations, then it can run ads.")
            log.info("break guard: no ad: Twitch was connected before SprigCast asked to run ads")
        except Exception as exc:  # noqa: BLE001 (not Affiliate, cooling down, offline)
            log.info("break guard: Twitch didn't run the ad: %s", _twitch_reason(exc))
            if on == "end":
                _note_later(api, tr("Twitch didn't run the ad"), _twitch_reason(exc))
        if then is not None:
            then(ran)

    _off_thread(job, "ad")


_notes_due: list[tuple] = []  # notes from a worker, shown by the next look on the window's thread
_notes_lock = threading.Lock()


def _note_later(api, title: str, detail: str = "") -> None:
    with _notes_lock:
        _notes_due.append((title, detail))


def _chat(settings: dict[str, Any], key: str, **fill) -> None:
    """A line in your Twitch chat (as the chat bot when one is signed in), as StreamBridge's raid does."""
    from sprigcast import community

    text = str(settings.get(key, "") or "").strip()
    if settings.get("end_chat", True) and text and _twitch_live(None):  # never for a Test Only stream
        community.say(community.words(text, **fill).replace(" playing !", "!"))


def begin_ending(api, settings: dict[str, Any]) -> None:
    """At the limit with Go offline on: an ad (or the No-ad wait), a raid, then every place ends."""
    now = time.monotonic()
    _chat(settings, "end_message")
    _event(api, "end.changed", {"step": "start", "seconds": 0})
    if not settings.get("end_ad", True) or not _twitch_live(api):
        GUARD.finish_within("wait", no_ad_wait_s(settings), now)
        _event(api, "end.changed", {"step": "wait", "seconds": round(no_ad_wait_s(settings))})
        return
    GUARD.finish("starting", None, now)

    def after(ran) -> None:
        if ran:
            GUARD.finish_within("ad", float(ran), time.monotonic())
            _event(api, "end.changed", {"step": "ad", "seconds": ran})
        else:
            GUARD.finish_within("wait", no_ad_wait_s(settings), time.monotonic())
            _event(api, "end.changed", {"step": "wait", "seconds": round(no_ad_wait_s(settings))})

    run_ad(api, settings, "end", after)


def raid_names(settings: dict[str, Any]) -> list[str]:
    return [n for n in (p.strip() for p in str(settings.get("raid_to", "") or "").replace(";", ",").split(","))
            if n]


def begin_raid(api, settings: dict[str, Any]) -> None:
    """Find someone to raid (Raid box, then live channels you follow, then your category: the fewest viewers on
    the first list with anyone live), raid them, and put their name on the card while Twitch counts down."""
    if not _twitch_live(api):
        GUARD.finish("offline", GUARD.ending_left(time.monotonic()), time.monotonic())
        return
    names = list(dict.fromkeys(raid_names(settings) + list(GUARD.picks)))
    followed, category = bool(settings.get("raid_followed", True)), bool(settings.get("raid_category", True))
    if not (names or followed or category):
        GUARD.finish("offline", GUARD.ending_left(time.monotonic()), time.monotonic())
        return
    GUARD.finish("raiding", None, time.monotonic())

    def job() -> None:
        from sprigcast.output import twitch_auth

        went, target, missing = "", None, []
        try:
            target = twitch_auth.find_raid(names, followed=followed, category=category, missing=missing)
            if target:
                went = twitch_auth.start_raid(target)
        except twitch_auth.MissingScope:
            _note_later(api, tr("Twitch raids need one more permission"),
                        "Connect Twitch again once in Settings › Going Live › Destinations, then it can raid.")
        except Exception as exc:  # noqa: BLE001
            log.info("break guard: the raid didn't start: %s", _twitch_reason(exc))
            _note_later(api, tr("The raid didn't start"), _twitch_reason(exc))
        if missing and not went:
            _note_later(api, tr("Raids from your follows need one more permission"),
                        "Connect Twitch again once in Settings › Going Live › Destinations so the raid can look at channels you follow.")
        if went:
            wait = GUARD.raid_wait(time.monotonic())
            log.info("break guard: raiding a channel from the %s list; offline in %d s", target.get("list"), wait)
            with GUARD.lock:
                GUARD.raiding, GUARD.raiding_game = went, str(target.get("game") or "")
            _chat(settings, "raid_message", name=went, login=str(target.get("login") or went).lower(),
                  game=str(target.get("game") or ""), viewers=int(target.get("viewers") or 0))
            _note_later(api, tr("Raiding {value}", value=went), "Every place ends once the raid goes through.")
            GUARD.finish("raid", wait, time.monotonic())
            if settings.get("raid_clip", True) and target.get("id"):
                try:
                    clip = twitch_auth.raid_clip(str(target["id"]))
                except Exception as exc:  # noqa: BLE001
                    clip = None
                    log.info("break guard: no raid clip: %s", _twitch_reason(exc))
                if clip:
                    _on_window(lambda: show_raid_clip(api, settings, clip))
            picture = ""
            try:
                picture = str((twitch_auth.twitch_channel(str(target.get("login") or "")) or {})
                              .get("profile_image_url") or "")
            except Exception as exc:  # noqa: BLE001 (the card shows without it)
                log.info("break guard: no picture of the raided channel: %s", _twitch_reason(exc))
            _event(api, "end.changed", {"step": "raid", "seconds": round(wait), "raid": went,
                                        "raidLogin": str(target.get("login") or ""),
                                        "list": str(target.get("list") or ""), "game": str(target.get("game") or ""),
                                        "viewers": int(target.get("viewers") or 0), "picture": picture})
        else:
            log.info("break guard: no raid (nobody live on the raid lists, or Twitch said no)")
            GUARD.finish("offline", GUARD.ending_left(time.monotonic()), time.monotonic())

    _off_thread(job, "raid")


# TikTok by stream key: off air through Starting soon, breaks and the Ending ----------------------------------
# (user 2026-12-05: TikTok strikes static screens; streaming TikTok by key, a break stops TikTok and starts it again)

_tiktok_off: dict[str, str] = {}  # TikTok place id -> why Break & End took it off air ("start", "break", "end")


def _places(api) -> list[dict]:
    try:
        return api._places_now()
    except Exception:  # noqa: BLE001
        return []


def tiktok_off(api, why: str) -> bool:
    """Stop sending to every TikTok place (the others go on). Never the last place: that would end the stream."""
    places = _places(api)
    tiktok = [p["id"] for p in places if p.get("on") and p.get("service") == "tiktok"]
    others = [p for p in places if p.get("on") and p.get("service") != "tiktok"]
    if not tiktok or not others:
        return False
    for place in tiktok:
        problem = api.host.stop_place(place)
        if problem:
            log.info("break guard: TikTok didn't stop (%s): %s", why, problem)
        else:
            _tiktok_off[place] = why
    log.info("break guard: TikTok off air (%s)", why)
    return True


def tiktok_back(api, why: str) -> None:
    """Start sending to TikTok again, for the places taken off for this reason."""
    places = [p for p, reason in _tiktok_off.items() if reason == why]
    for place in places:
        _tiktok_off.pop(place, None)
        if output_since("stream") is None:
            continue
        problem = api.host.start_place(place)
        if problem:
            log.info("break guard: TikTok didn't start again (%s): %s", why, problem)
            _note(api, tr("TikTok didn't start again"), problem)
    if places:
        log.info("break guard: TikTok back on air (after %s)", why)


def starting_on(api, settings: dict[str, Any]) -> bool:
    """Is a Starting soon bloom on air? (Start bloom, or a bloom with "starting" or "soon" in its name.)"""
    named = str(settings.get("start_bloom", "") or "").strip().lower()
    names = {s.id: s.name.lower() for s in api.col.scenes}
    for scene_id in api.col.active_scenes.values():
        name = names.get(scene_id, "")
        if (named and name == named) or (not named and ("starting" in name or "soon" in name)):
            return True
    return False


# The raid clip: one of the raided channel's clips, on the Ending bloom, during Twitch's raid countdown ------------

RAID_CLIP_NAME = "Raid clip"
_raid_clip: dict[str, Any] = {}  # {"source", "bloom", "until"} while one shows
_ui_later: list = []  # jobs for the window's thread (look_now), from worker threads


def _on_window(job) -> None:
    with _notes_lock:
        _ui_later.append(job)


def _hold_own_clips(on: bool) -> None:
    """Tell the Random Clip Player (a plugin of its own, when added) to stop and wait, or go on."""
    import sys

    for name in ("sprigcast_plugin_clip_player", "sprigcast.store.clip_player"):
        player = sys.modules.get(name)
        if player is not None and hasattr(player, "hold"):
            player.hold(on)


def show_raid_clip(api, settings: dict[str, Any], clip: dict) -> None:
    """Put the clip on the Ending bloom in a browser leaf called Raid clip (made the first time, so you can move
    and size it), and stop your own Random Clip Player while it plays."""
    from sprigcast.output import clip_page

    bloom = find_bloom(api, settings.get("end_bloom", ""), ("end", "outro"))
    if bloom is None or output_since("stream") is None:
        return
    address = clip_page.url(clip["id"])
    source = next((s for s in api.col.sources if s.name == RAID_CLIP_NAME and s.kind == "browser"), None)
    try:
        if source is None:
            made = api.source_new({"name": RAID_CLIP_NAME, "kind": "browser",
                                   "settings": {"url": address, "width": 1280, "height": 720,
                                                "audio_to_mixer": True}})
            source_id = str(made.get("id") or made.get("source") or "")
        else:
            source_id = source.id
            api.source_set({"source": source_id, "settings": {"url": address}})
        try:
            api.item_show({"item": source_id, "bloom": bloom.id})
        except ApiError:
            api.item_add({"source": source_id, "bloom": bloom.id})
            size_raid_clip(api, bloom, source_id)
    except ApiError as exc:
        log.info("break guard: the raid clip didn't show: %s", exc.message)
        return
    _hold_own_clips(True)
    _raid_clip.update({"source": source_id, "bloom": bloom.id,
                       "until": time.monotonic() + float(clip.get("seconds") or 30) + 3})
    log.info("break guard: playing a clip of the raided channel")


def size_raid_clip(api, bloom, source_id: str) -> None:
    """Fit the new Raid clip leaf where the Random Clip Player sits on that bloom (its clip window), on each shape;
    with no clip player there, a 16:9 box 60% of the canvas wide in the middle."""
    try:
        shapes = api.layout_get({"bloom": bloom.id, "flat": True}).get("shapes") or {}
    except ApiError:
        return
    for shape, info in shapes.items():
        canvas = info.get("canvas") or {}
        player = next((row["box"] for row in info.get("items") or []
                       if row.get("kind") == "clip_player" and row.get("box")), None)
        if player is not None:
            x, y, w, h = player["x"], player["y"], player["width"], player["height"]
        elif canvas.get("width") and canvas.get("height"):
            w = canvas["width"] * 0.6
            h = min(w * 9 / 16, canvas["height"] * 0.8)
            w = h * 16 / 9
            x, y = (canvas["width"] - w) / 2, (canvas["height"] - h) / 2
        else:
            continue
        try:
            api.item_place({"item": source_id, "bloom": bloom.id, "shape": shape, "x": x, "y": y, "scale": 1.0,
                            "bounds": "fit", "bounds_width": max(1.0, w), "bounds_height": max(1.0, h),
                            "bounds_align": "center"})
        except ApiError as exc:
            log.info("break guard: couldn't size the raid clip: %s", exc.message)


def hide_raid_clip(api) -> None:
    from sprigcast.output import clip_page

    if not _raid_clip:
        return
    shown = dict(_raid_clip)
    _raid_clip.clear()
    _hold_own_clips(False)
    try:
        api.item_hide({"item": shown["source"], "bloom": shown["bloom"]})
        api.source_set({"source": shown["source"], "settings": {"url": "about:blank"}})
    except ApiError as exc:
        log.info("break guard: the raid clip didn't hide: %s", exc.message)
    clip_page.stop()


def go_offline(api, settings: dict[str, Any] | None = None) -> None:
    _event(api, "end.changed", {"step": "offline", "seconds": 0})
    if output_since("stream") is None:
        return
    log.info("break guard: the stream ends now (every place)")
    _let_go_note(api)  # its Stay Live would do nothing any more
    try:
        api.host.stop_stream()
    except Exception:  # noqa: BLE001
        log.warning("break guard: couldn't end the stream", exc_info=True)
    if (settings or {}).get("stop_recording", False):  # (user 2026-12-05) Stop recording too
        try:
            if api.host.record_status() is not None:
                log.info("break guard: the recording stops too")
                api.host.stop_record()
        except Exception:  # noqa: BLE001
            log.warning("break guard: couldn't stop the recording", exc_info=True)


def stop_ending(api) -> None:
    hide_raid_clip(api)
    if _end_back:  # staying live: back to the bloom that was on before the Ending (the Back To setting is the break's)
        _put_back(api, _end_back)
    if GUARD.stop_finish():
        log.info("break guard: the ending was stopped by hand; staying live")
        _note(api, tr("Staying live"), "The ending stopped. End the stream yourself when you're ready.")
        _event(api, "end.changed", {"step": "stopped", "seconds": 0})


def begin_break(api, settings: dict[str, Any], minutes: float | None = None, by_itself: bool = False) -> None:
    now = time.monotonic()
    GUARD.start(settings, now, None if minutes is None else minutes * 60.0)
    bloom = find_bloom(api, settings.get("break_bloom", ""), BREAK_WORDS)
    ad = bool(settings.get("break_ads", True)) and _twitch_live(api)
    length = break_s(settings) if minutes is None else minutes * 60.0
    log.info("break guard: a break started (%s), %d s, %s, %s", "its time came" if by_itself else "by hand",
             round(length), "no Break bloom found" if bloom is None else "the Break bloom goes on air",
             "with a Twitch ad" if ad else "no ad")
    if bloom is None:
        _note(api, tr("Break started"), "Pick your Break bloom in its settings to switch to it.")
    else:
        # What to go back to: never the Break bloom itself. A shape already on it keeps what it had before (user
        # 2026-12-07: "did not go back to the scene it switched from it just switched back to the be right back",
        # a second start while on the break remembered the break).
        _remember(api, _back, bloom)
        api.bloom_show({"bloom": bloom.id})
    if by_itself and bloom is not None:  # the picture changed with nobody pressing anything: say why
        words = {"name": bloom.name, "time": clock_at(length)}
        _note(api, tr("Your break started"),
              tr("{name} is on until {time}, and Twitch is asked for an ad.", **words) if ad
              else tr("{name} is on until {time}.", **words),
              "End the break", lambda: end_break_now(api, _settings(api) or settings), ms=round(length * 1000))
    if TIKTOK_ACTIONS and settings.get("tiktok_breaks", False):
        tiktok_off(api, "break")
    _event(api, "break.started", GUARD.answer(now))
    if ad:
        run_ad(api, settings, "break")


def finish_break(api, settings: dict[str, Any], put_back: bool = True) -> None:
    if put_back:
        back = find_bloom(api, settings.get("back_to", ""), ()) if str(settings.get("back_to", "")).strip() else None
        log.info("break guard: the break is over; %s", "the Back To bloom goes on air" if back is not None
                 else "what was on before goes back on air" if _back else "no bloom to go back to")
        if back is not None:
            api.bloom_show({"bloom": back.id})
        elif _back:
            _put_back(api, _back)
    _back.clear()
    if _last_note["title"] == tr("Your break started"):
        _let_go_note(api)
    tiktok_back(api, "break")
    log.info("break guard: the break ended")
    _event(api, "break.ended", GUARD.answer(time.monotonic()))


PICK_TITLE = "Suggest a raid"
PICK_PROMPT = "Type a Twitch channel name. If they're live at the end of the stream, we might raid them!"
MAX_PICKS = 20


class RaidPicks:
    """Viewers add channels to tonight's Raid box with a channel point reward SprigCast makes ("Suggest a raid",
    asks for text, one per viewer per stream). While live with Viewer raid picks on, SprigCast reads your chat
    (Twitch hands it the text with the reward's id) and opens the reward; off air it pauses it. A real channel,
    not you, not already listed, and the box not full: it's added, the points are kept and chat says thanks.
    Anything else: the points go back and chat says why. The picks clear when the stream ends."""

    def __init__(self):
        self.reader = None
        self.reward = ""  # the reward's id, once Twitch has said it
        self.login = ""
        self.cost = 0
        self.asking = False

    def look(self, api, settings: dict[str, Any]) -> None:
        login = ""
        if settings.get("viewer_raid_picks", False) and live_for_viewers() is not None:
            try:
                from sprigcast.output import twitch_auth

                login = str(twitch_auth.remembered_login() or "")
            except Exception:  # noqa: BLE001
                login = ""
        cost = int(settings.get("raid_pick_cost", 500) or 500)
        if login and (login != self.login or (cost != self.cost and self.reward)):
            self.start(api, login, cost)
        elif not login and self.login:
            self.stop()

    def start(self, api, login: str, cost: int) -> None:
        from sprigcast.chat import twitch

        twitch.unlisten(self.reader)  # (one shared link per channel: twitch.listen)
        self.reader = twitch.listen(login, lambda m: self.heard(api, m))
        if login != self.login:
            self.reward = None  # another Twitch account's reward isn't used (rewards are per account, 2026-12-16)
        self.login, self.cost = login, cost
        if self.asking:
            return
        self.asking = True

        def job() -> None:
            from sprigcast.output import twitch_auth

            try:
                reward = self.reward or twitch_auth.own_reward(PICK_TITLE, cost, PICK_PROMPT)
                try:
                    twitch_auth.pause_reward(reward, False, cost)
                except twitch_auth.NotFound:  # deleted on Twitch since: made again once
                    log.info("break guard: the raid suggestion reward was gone on Twitch; making it again")
                    reward = twitch_auth.own_reward(PICK_TITLE, cost, PICK_PROMPT)
                    twitch_auth.pause_reward(reward, False, cost)
                self.reward = reward
                log.info("break guard: viewer raid picks open")
            except twitch_auth.MissingScope:
                _note_later(api, tr("Raid suggestions need one more permission"),
                            "Connect Twitch again once in Settings › Going Live › Destinations so SprigCast can make the reward.")
            except Exception as exc:  # noqa: BLE001
                log.info("break guard: the raid suggestion reward isn't open: %s", _twitch_reason(exc))
                _note_later(api, tr("Raid suggestions aren't open"), _twitch_reason(exc))
            finally:
                self.asking = False

        _off_thread(job, "picks")

    def stop(self) -> None:
        from sprigcast.chat import twitch

        twitch.unlisten(self.reader)
        self.reader = None
        self.login = ""
        reward = self.reward
        if reward:
            def job() -> None:
                from sprigcast.output import twitch_auth

                try:
                    twitch_auth.pause_reward(reward, True)
                except twitch_auth.NotFound:
                    self.reward = None  # deleted on Twitch: nothing to pause (made again next time)
                except Exception as exc:  # noqa: BLE001
                    log.info("break guard: couldn't pause the raid suggestion reward: %s", _twitch_reason(exc))

            _off_thread(job, "picks-pause")

    def heard(self, api, message) -> None:
        if not self.reward or getattr(message, "reward", "") != self.reward:
            return
        _off_thread(lambda: self.settle(message), "pick")

    def settle(self, message) -> None:
        from sprigcast.chat.twitch import channel_from_text
        from sprigcast.output import twitch_auth

        viewer, who = str(message.user_id or ""), str(message.user or "")
        name = channel_from_text(str(message.text or "").split()[0] if str(message.text or "").split() else "")
        found = None
        try:
            found = twitch_auth.twitch_channel(name) if name else None
        except Exception as exc:  # noqa: BLE001
            log.info("break guard: couldn't look up a raid suggestion: %s", _twitch_reason(exc))
        with GUARD.lock:
            login = str((found or {}).get("login") or "").lower()
            if viewer and viewer in GUARD.pickers:
                why = f"{who}, you already suggested a raid this stream."
            elif not found:
                why = f"{who}, I couldn't find that Twitch channel. Your points are back."
            elif login == self.login.lower():
                why = f"{who}, that's this channel! Your points are back."
            elif login in GUARD.picks:
                why = f"{who}, {found.get('display_name') or login} is already on tonight's raid list."
            elif len(GUARD.picks) >= MAX_PICKS:
                why = f"{who}, tonight's raid list is full. Try again next stream!"
            else:
                why = ""
                GUARD.picks.append(login)
                if viewer:
                    GUARD.pickers.add(viewer)
        try:
            twitch_auth.settle_redemption(self.reward, viewer, keep=not why)
        except Exception as exc:  # noqa: BLE001
            log.info("break guard: couldn't settle a raid suggestion: %s", _twitch_reason(exc))
        try:
            twitch_auth.send_chat(self.login, why or f"{who}, added {found.get('display_name') or login} to "
                                                     "tonight's raid list.")
        except Exception as exc:  # noqa: BLE001
            log.info("break guard: couldn't answer a raid suggestion in chat: %s", _twitch_reason(exc))
        log.info("break guard: a viewer raid suggestion was %s", "turned down" if why else "added")


PICKS = RaidPicks()
_stream_seen: list = [None]  # the stream start look_tiktok_and_clip last saw


def look_tiktok_and_clip(api, settings: dict[str, Any]) -> None:
    """Each second: TikTok waits through Starting soon (stopped as the stream starts, started once another bloom
    shows); the raid clip goes when its time is up or the stream ends."""
    live = output_since("stream")
    if live != _stream_seen[0]:
        _stream_seen[0] = live
        if live is None:
            _tiktok_off.clear()
            hide_raid_clip(api)
        elif TIKTOK_ACTIONS and settings.get("tiktok_after_starting", False) and starting_on(api, settings):
            tiktok_off(api, "start")
    elif "start" in _tiktok_off.values() and not starting_on(api, settings):
        tiktok_back(api, "start")
    if _raid_clip and time.monotonic() >= float(_raid_clip.get("until", 0)):
        hide_raid_clip(api)


_before_ending: dict[str, str] = {}  # what was on air at the last look, while the Ending bloom wasn't


def ending_by_hand(api, settings: dict[str, Any], live: bool, now: float) -> bool:
    """Switching to the Ending bloom yourself, live, starts the ending right away: the ad, the raid, then offline
    (user 2026-12-08 "if i decide to end the stream before the timer finishes"; StreamBridge's guard: "Opening your
    ending scene yourself also hands off to the ending sequence"). Only the moment it goes on counts."""
    bloom = find_bloom(api, settings.get("end_bloom", ""), ("end", "outro")) if live else None
    on_air = dict(api.col.active_scenes)
    if bloom is None or bloom.id not in on_air.values():
        _before_ending.clear()
        if bloom is not None:
            _before_ending.update(on_air)
        return False
    if not _before_ending:  # it was on at the last look too (or SprigCast put it there)
        return False
    before = dict(_before_ending)
    _before_ending.clear()
    if not GUARD.end_by_hand(now):
        return False
    _back.clear()
    _end_back.clear()
    _end_back.update({canvas: scene_id for canvas, scene_id in before.items() if scene_id != bloom.id})
    log.info("break guard: the Ending bloom went on by hand; the ending starts now")
    return True


def say_goodbye(api, settings: dict[str, Any]) -> bool:
    """The Goodbye bloom (Just Chatting) goes on air a few minutes before the limit; the Ending bloom follows at the
    limit as before. Not when nothing is found, or it's on already."""
    bloom = find_bloom(api, settings.get("goodbye_bloom", ""), GOODBYE_WORDS)
    if bloom is None:
        log.info("break guard: no Goodbye bloom (Just Chatting) found; staying on what's on air until the limit")
        return False
    if bloom.id in api.col.active_scenes.values():
        return False
    log.info("break guard: %d min to the limit: the Goodbye bloom goes on air", round(goodbye_s(settings) / 60))
    api.bloom_show({"bloom": bloom.id})
    left = GUARD.answer(time.monotonic())["endIn"]
    left = goodbye_s(settings) if left is None else left
    _note(api, tr("Time for goodbyes"),
          tr("{name} is on. Your stream limit is at {time}.", name=bloom.name, time=clock_at(left)),
          "One more hour", lambda: one_more_hour(api), ms=max(30000, round(left * 1000)))
    return True


def look_now(api) -> None:
    if api is None:
        return
    settings = _settings(api)
    if settings is None:
        if PICKS.login:
            PICKS.stop()
        return
    PICKS.look(api, settings)
    with _notes_lock:
        due, jobs = list(_notes_due), list(_ui_later)
        _notes_due.clear()
        _ui_later.clear()
    for title, detail in due:
        _note(api, title, detail)
    for job in jobs:
        try:
            job()
        except Exception:  # noqa: BLE001
            log.warning("break guard: a job failed", exc_info=True)
    look_tiktok_and_clip(api, settings)
    ending_by_hand(api, settings, output_since("stream") is not None, time.monotonic())
    for event in GUARD.tick(settings, output_since("stream"), time.monotonic()):
        what = event[0]
        try:
            if what == "break_soon":
                _note(api, tr("A break starts in {value} minutes", value=round(event[1] / 60)),
                      "Your Break bloom goes on air, then SprigCast puts things back.", "Not now",
                      lambda: not_now(api))
            elif what == "ask_break":
                _note(api, tr("Time for a break?"), tr("{value} minutes on your Break bloom.", value=round(break_s(settings) / 60)),
                      "Take a break", lambda: begin_break(api, _settings(api) or settings))
            elif what == "break_start":
                begin_break(api, settings, break_s(settings) / 60, by_itself=True)
            elif what == "break_end":
                finish_break(api, settings)
            elif what == "break_over":
                finish_break(api, settings, put_back=False)
            elif what == "end_soon":
                ends = bool(settings.get("go_offline", True))
                log.info("break guard: the stream limit is in %d s (then %s); a note offers One More Hour",
                         round(event[1]), "the stream ends by itself" if ends else "a note asks")
                _note(api, tr("Your stream limit is at {time}", time=clock_at(event[1])),
                      "Your stream then ends by itself, everywhere." if ends else "Nothing ends by itself.",
                      "One more hour", lambda: one_more_hour(api), ms=60000)
            elif what == "goodbye":
                say_goodbye(api, settings)
            elif what == "end":
                log.info("break guard: the stream limit is here (%s)",
                         "the ending starts" if settings.get("go_offline", True) else "a note asks")
                _event(api, "stream.limit", {})
                bloom = find_bloom(api, settings.get("end_bloom", ""), ("end", "outro")) \
                    if settings.get("auto_end", False) else None
                if bloom is not None and bloom.id not in api.col.active_scenes.values():
                    log.info("break guard: the Ending bloom goes on air")
                    _end_back.clear()
                    _remember(api, _end_back, bloom)
                    api.bloom_show({"bloom": bloom.id})
                if TIKTOK_ACTIONS and settings.get("tiktok_off_at_ending", True):
                    tiktok_off(api, "end")
                if settings.get("go_offline", True):
                    length = ending_s(api, settings)
                    _note(api, tr("Your stream is ending"),
                          tr("Every place goes offline at about {time}.", time=clock_at(length)), "Stay Live",
                          lambda: stop_ending(api), ms=max(30000, round(length * 1000)))
                    begin_ending(api, settings)
                else:
                    _note(api, tr("Time to end the stream"), "You reached your stream limit.", "One more hour",
                          lambda: one_more_hour(api), ms=60000)
            elif what == "finish_next":
                if event[1] in ("ad", "wait"):
                    begin_raid(api, settings)
                elif event[1] in ("raid", "offline"):
                    go_offline(api, settings)
        except ApiError as exc:
            log.info("break guard: %s", exc.message)


def _make_timer():
    from PySide6.QtCore import QTimer

    timer = QTimer()
    timer.setInterval(LOOK_EVERY_MS)
    timer.timeout.connect(lambda: look_now(_window_api()))
    timer.start()
    return timer


_TIMER = None
try:  # made now, on the UI thread (plugins load there)
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _TIMER = _make_timer()
except Exception:  # pragma: no cover
    log.debug("break guard: no timer", exc_info=True)


# Apps, hotkeys and right-click ----------------------------------------------------------------------


def _need(api) -> dict[str, Any]:
    settings = _settings(api)
    if settings is None:
        raise ApiError("not_found", "Add Break & End Guard first (+ → Plugins → Break & End Guard).")
    return settings


def _number(data, key: str, default: float) -> float:
    value = data.get(key, default)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ApiError("bad_request", f"{key} must be a number.") from None
    if not (math.isfinite(value) and 0 < value <= 1440):
        raise ApiError("bad_request", f"{key} must be above 0 and at most 1440.")
    return value


def _start(api, data):
    settings = _need(api)
    minutes = _number(data, "minutes", break_s(settings) / 60)
    if GUARD.break_until is None:
        begin_break(api, settings, minutes)
    return GUARD.answer(time.monotonic())


def _end(api, data):
    settings = _need(api)
    if GUARD.stop(time.monotonic()):
        finish_break(api, settings)
    return GUARD.answer(time.monotonic())


def _toggle(api, data):
    return _end(api, data) if GUARD.break_until is not None else _start(api, {})


def _later(api, data):
    _need(api)
    GUARD.later(_number(data, "minutes", 30) * 60, time.monotonic())
    return GUARD.answer(time.monotonic())


def _end_later(api, data):
    _need(api)
    GUARD.later(_number(data, "minutes", 60) * 60, time.monotonic(), end=True)
    return GUARD.answer(time.monotonic())


def _end_in(api, data):
    _need(api)
    if not GUARD.end_in(_number(data, "minutes", 15) * 60, time.monotonic()):
        raise ApiError("not_allowed", "There's no stream limit running: go live with a Stream limit set.")
    return GUARD.answer(time.monotonic())


def _get(api, data):
    _need(api)
    return GUARD.answer(time.monotonic())


register_action("break.start", "Start a break now: your Break bloom goes on air.",
                {"minutes": "?how long (default: Break minutes)"}, _start)
register_action("break.end", "End the break now and put back what was on air.", {}, _end)
register_action("break.later", "Put the next break off.", {"minutes": "?how many minutes (default 30)"}, _later)
register_action("end.later", "Move the stream limit later.", {"minutes": "?how many minutes (default 60)"}, _end_later)
register_action("end.in", "The stream limit comes this many minutes from now (sooner or later).",
                {"minutes": "?how many minutes from now (default 15; 0.5 is 30 seconds)"}, _end_in)
def _end_stop(api, data):
    _need(api)
    stop_ending(api)
    return GUARD.answer(time.monotonic())


register_action("end.stop", "Stop the ending (ad, raid, offline): stay live.", {}, _end_stop)


def pause_words(paused: bool) -> str:
    return ("Break & End Guard paused: no break or stream limit comes until you resume." if paused
            else "Break & End Guard resumed: breaks and the stream limit pick up where they left off.")


def _pause(api, data):
    """{"on": true} pauses, false resumes, nothing switches. While paused every clock holds still."""
    _need(api)
    now, on = time.monotonic(), data.get("on")
    want = GUARD.paused_at is None if on is None else bool(on)
    if want and not GUARD.pause(now):
        if GUARD.stream is None:
            raise ApiError("not_allowed", "Break & End Guard only runs while you're live: nothing to pause.")
        if GUARD.paused_at is None:
            raise ApiError("not_allowed", "Your stream is already ending: use Stop to stay live.")
    if not want:
        GUARD.resume(now)
    words = pause_words(GUARD.paused_at is not None)
    log.info("break guard: %s", words)
    return {**GUARD.answer(now), "said": words}


register_action("break.pause", "Pause Break & End Guard (breaks and the stream limit hold still) or resume it.",
                {"on": "?true pauses, false resumes (default: switch)"}, _pause)
register_action("break.get", "Whether you're on a break, and when the next break and the limit come (seconds).",
                {}, _get)

HOTKEYS = {"break:toggle": ("Break: start or end", _toggle), "break:later": ("Break: 30 minutes later", _later),
           "break:end_later": ("Stream limit: one more hour", _end_later),
           "break:pause": ("Break & End Guard: Pause or Resume", _pause)}


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [(hid, label) for hid, (label, _fn) in HOTKEYS.items()]


def _run_hotkey(api, hid):
    entry = HOTKEYS.get(hid)
    if entry is None:
        return None
    try:
        done = entry[1](api, {})
    except ApiError as exc:
        return exc.message
    return done.get("said") if isinstance(done, dict) else None  # the status bar says what happened


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    if source is None or source.kind != KIND:
        return
    if GUARD.break_until is None:
        add("Start a break", lambda: _start(api, {}))
    else:
        add("End the break", lambda: _end(api, {}))
    if GUARD.stream is not None:  # only live: there's nothing to hold off air
        add("Resume Guard" if GUARD.paused_at is not None else "Pause Guard",
            lambda: _run_hotkey(api, "break:pause"))


register_item_menu(_menu)


# (user 2026-12-05 "a preview feature to see the plugin while editing and also ... in the canvas") Source.sample
def _sample(cls, settings: dict[str, Any]):
    """A break under way, 3/5 left: its Preview and its look in Build until one is due."""
    length = max(60.0, float(settings.get("break_minutes", 5) or 5) * 60)
    return paint_fitted(card_words(settings, "break", length * 0.6, length), settings)


BreakGuardSource.sample = classmethod(_sample)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------

PREVIEWS = (("soon", "Break Coming Up"), ("break", "On Break"), ("end", "Stream Ending"), ("raid", "Raid Out"))


def _moment(settings, moment, gone, detail, _size):
    if moment == "raid":  # a made-up streamer: GUARD (the real raid) isn't read or touched
        words = cards.Words("Moplet", "Cozy Grove", badge="cup", eyebrow=f"Raid in {clock_text(30 - gone)}",
                            chip="Next Stop", mark="Moplet", tight=True)
        return paint_fitted(words, settings, detail)
    if moment == "break":
        length = max(60.0, float(settings.get("break_minutes", 5) or 5) * 60)
        return paint_fitted(card_words(settings, "break", length * 0.6 - gone, length), settings, detail)
    return paint_fitted(card_words(settings, moment, 60.0 - gone, 60.0), settings, detail)


moments.add(BreakGuardSource, PREVIEWS, _moment)
