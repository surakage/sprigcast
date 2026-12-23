"""Ad Break Countdown: when a Twitch ad break is coming, and how long it has left, in a small card on stream.

Add Ad Break Countdown (+ → Plugins → Ad Break Countdown): it gets a sprig of its own with the card at the top
right of your bloom. It shows only around an ad break:
    before    "Ads in 0:45" with "Quick break coming", from Lead seconds (60) before Twitch runs them
    during    "Back in 0:30" with "Ads are playing" ("Ending in 0:30" while your stream ends: Break & End Guard's
              ending, or the Ending bloom on air)
The last 10 seconds turn the Last seconds color. The rest of the time it's hidden.

Where the times come from: Twitch's ad schedule (Get Ad Schedule), read by SprigCast with the Twitch sign-in it
already has, about every 30 seconds while you're live and a countdown is in your garden (every 10 seconds close
to an ad, every 2 minutes when the next one is more than 10 minutes away). When SprigCast's Twitch events are on
(for Alerts and the like), Twitch's own "ad break began" shows "Back in" at once. It needs Twitch's channel:read:ads permission: if you connected Twitch before SprigCast asked for it,
connect Twitch once more in Settings → Stream (the card says so in its status). Nothing new to approve elsewhere.

Snooze Next Ad (right-click the card, a hotkey in Tools → Hotkeys → Plugins, or {"do": "adbreak.snooze"}) pushes
Twitch's next ad break back 5 minutes, while you have snoozes left (Twitch gives them back over time). Pause Ads
(same places, {"do": "adbreak.pause"}) keeps doing that by itself as each ad comes near, until you pick Resume Ads,
the stream ends, or Twitch has no snoozes left; Twitch has no real pause, so that is as long as it can hold them. It needs
Twitch's channel:manage:ads permission: connect Twitch once more in Settings → Stream if SprigCast asks.

Settings: Lead, Before and During words, Last seconds color, and the Style tab's colors, font, text size and
corners. Apps can read it with {"do": "adbreak.get"}: {"nextAdIn", "adLeft", "duration", "snoozesLeft"}
(seconds, a count, or null).

It's SprigCast's clock card with an hourglass, drawn once a second only while it shows.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, family, moments, painted
from sprigcast.core.scene import CARD_START
from sprigcast.core.cards import clock_text
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import output_since, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "ad_break", "name": "Ad Break Countdown", "version": 70, "adds": "Source",
          "platforms": ("twitch",),
          "works_with": "Twitch ad breaks",
          "about": "When a Twitch ad break is coming and how long it has left, in a small card on stream.",
          "new": "Snooze Next Ad and Pause Ads: right-click the card or use a hotkey. Connect Twitch once more to allow "
                 "them."}

KIND = "ad_break"
H = cards.H
W = 560
LOOK_EVERY_MS = 5000
READ_EVERY_S = 30.0
READ_FAR_S = 120.0  # (Thyme, 2026-12-22) the next ad more than 10 minutes away: Twitch's own "ad began" event
FAR_S = 600.0  # and the 30 s reads once it's near catch any change, so far off it's read every 2 minutes
READ_CLOSE_S = 10.0  # close to an ad, or during one
FAILED_AGAIN_S = 120.0
LAST_S = 10.0


class Schedule:
    """Twitch's ad schedule as last read, in wall-clock seconds (time.time()). Swapped whole: safe to read."""

    def __init__(self):
        self.lock = threading.Lock()
        self.next_ad = 0.0  # 0: none scheduled
        self.last_ad = 0.0
        self.duration = 0.0
        self.read_at = -1e9  # time.monotonic() of the last read (or failed read)
        self.snoozes = -1  # snoozes Twitch says are left (-1: not read yet)
        self.snooze_back = 0.0  # when Twitch gives one more back (0: all there, or not read)
        self.busy = False
        self.problem = ""

    def take(self, data: dict[str, Any], now_mono: float) -> None:
        def num(key):
            try:
                value = float(data.get(key) or 0)
            except (TypeError, ValueError):
                return 0.0
            return value if math.isfinite(value) and value > 0 else 0.0

        with self.lock:
            self.next_ad, self.last_ad, self.duration = num("next_ad_at"), num("last_ad_at"), num("duration")
            self.read_at, self.problem = now_mono, ""
            if "snooze_count" in data:
                self.snoozes, self.snooze_back = int(num("snooze_count")), num("snooze_refresh_at")

    def snoozed(self, data: dict[str, Any]) -> None:
        """Twitch's answer to a snooze: the new time of the next ad and the snoozes left."""
        next_ad, left, back = _when(data.get("next_ad_at")), data.get("snooze_count"), _when(data.get("snooze_refresh_at"))
        with self.lock:
            if next_ad:
                self.next_ad = next_ad
            try:
                self.snoozes = max(0, int(left))
            except (TypeError, ValueError):
                pass
            self.snooze_back = back

    def clear(self) -> None:
        with self.lock:
            self.next_ad = self.last_ad = self.duration = 0.0
            self.read_at = -1e9

    def state(self, now: float, lead: float) -> tuple[str, float, float] | None:
        """("during", seconds left, length) while ads play, ("soon", seconds to go, lead) within lead of the next,
        else None. now is time.time()."""
        with self.lock:
            if self.last_ad and self.duration and self.last_ad <= now < self.last_ad + self.duration:
                return "during", self.last_ad + self.duration - now, self.duration
            if self.next_ad and 0 < self.next_ad - now <= lead:
                return "soon", self.next_ad - now, lead
            if self.next_ad and self.duration and self.next_ad <= now < self.next_ad + self.duration:
                return "during", self.next_ad + self.duration - now, self.duration  # began, not read yet
            return None

    def began(self, duration: float, now: float, now_mono: float) -> None:
        """Twitch said an ad break began (its EventSub event): "Back in" shows at once, not at the next read. The
        schedule is read again as it ends, for the next one."""
        if not (math.isfinite(duration) and duration > 0):
            return
        with self.lock:
            self.last_ad, self.duration, self.problem = now, duration, ""
            if self.next_ad and self.next_ad <= now + 5:
                self.next_ad = 0.0  # this one: the read after it brings the next
            self.read_at = now_mono + duration - READ_CLOSE_S

    def due(self, now_mono: float, now: float) -> bool:
        with self.lock:
            if self.busy:
                return False
            close = (self.next_ad and -self.duration - 5 < self.next_ad - now < 90) or (
                self.last_ad and now < self.last_ad + self.duration + 5)
            far = self.next_ad and self.next_ad - now > FAR_S and not close
            every = READ_CLOSE_S if close else READ_FAR_S if far else READ_EVERY_S
            return now_mono - self.read_at >= every


def _when(value: Any) -> float:
    """A Twitch time as Unix seconds: a number, digits, or an RFC 3339 string; 0.0 when there's none."""
    if value in (None, "", 0):
        return 0.0
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else 0.0
    except (TypeError, ValueError):
        pass
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


SCHEDULE = Schedule()


def _read() -> None:
    from sprigcast.output import twitch_auth

    try:
        data = twitch_auth.helix_get(lambda uid: f"/channels/ads?broadcaster_id={uid}", twitch_auth.ADS_SCOPE)
        rows = data.get("data") or []
        SCHEDULE.take(rows[0] if rows and isinstance(rows[0], dict) else {}, time.monotonic())
    except Exception as exc:  # noqa: BLE001 (signed out, offline: tried again later)
        log.info("ad break: couldn't read the ad schedule: %s", exc)
        with SCHEDULE.lock:
            SCHEDULE.read_at = time.monotonic() + FAILED_AGAIN_S - READ_EVERY_S
            SCHEDULE.problem = str(exc) if isinstance(exc, twitch_auth.TwitchAuthError) else "Couldn't reach Twitch."
    finally:
        with SCHEDULE.lock:
            SCHEDULE.busy = False


# (user 2026-12-13 "when on the ending scene need to change the ad break from back in to Ending in") an ad that
# plays while the stream ends isn't followed by "back": Break & End Guard's ending says so at once (on_ending), and
# the Ending bloom on air says so too (ended by hand, or no guard)
ENDING_STEPS = ("start", "ad", "wait", "raid", "offline")
_ending = {"guard": False, "bloom": False}


def _heard_ending(data: dict) -> None:
    _ending["guard"] = str(data.get("step", "")) in ENDING_STEPS


def ending() -> bool:
    return _ending["guard"] or _ending["bloom"]


def _ending_on_air(api) -> bool:
    """Is the Ending bloom on air: Break & End Guard's pick (its End Bloom), else a bloom named with "end" or "outro"
    (the guard's own rule; read here, as a store plugin can't import another)."""
    try:
        guard = next((s for s in api.col.sources if s.kind == "break_guard"), None)
        name = str((guard.settings if guard is not None else {}).get("end_bloom") or "").strip()
        blooms = api._blooms()
        if name:
            bloom = next((b for b in blooms if b.name == name or b.id == name), None)
        else:
            bloom = next((b for b in blooms if any(w in b.name.lower() for w in ("end", "outro"))), None)
    except Exception:  # noqa: BLE001 (a garden mid-change: not the ending)
        return False
    return bloom is not None and bloom.id in dict(api.col.active_scenes).values()


def _heard(event) -> None:
    """Twitch's "ad break began" (EventSub, when SprigCast's Twitch events link is already on for Alerts and the
    rest: this plugin never opens it alone, its reads are enough). Test and made-up events don't count."""
    if event.kind == "ad" and event.platform == "twitch" and not event.test:
        SCHEDULE.began(float(event.amount or 0), time.time(), time.monotonic())


try:
    from sprigcast import community
    from sprigcast.events import EVENTS

    community.on_ending(_heard_ending)
    EVENTS.listen(_heard)
except Exception:  # pragma: no cover
    log.debug("ad break: can't hear the ending", exc_info=True)


def look_now(api) -> None:
    """Read the schedule on a worker when it's due, while live with a countdown in the garden."""
    if api is None or not any(s.kind == KIND for s in api.col.sources):
        return
    if output_since("stream") is None:
        SCHEDULE.clear()
        _ending.update(guard=False, bloom=False)
        PAUSE.update(on=False, tried=-1e9, out_said=False)  # a pause ends with the stream
        return
    _ending["bloom"] = _ending_on_air(api)
    _hold_off(api)
    if SCHEDULE.due(time.monotonic(), time.time()):
        with SCHEDULE.lock:
            SCHEDULE.busy = True
        threading.Thread(target=_read, name="ad-schedule", daemon=True).start()


# Pause Ads (user 2026-12-23 "pause breaks and resume it back"): Twitch has no pause, so while paused SprigCast
# snoozes each ad as it comes near, for as long as Twitch gives snoozes; Resume lets them run as scheduled.
PAUSE: dict[str, Any] = {"on": False, "tried": -1e9, "out_said": False}
PAUSE_TRY_S = 20.0  # one snooze try at a time, and not again within this long


def _lead(api) -> float:
    found = next((s for s in api.col.sources if s.kind == KIND), None)
    return lead_s(found.settings) if found is not None else 60.0


def _hold_off(api) -> None:
    """While paused: an ad within the Lead (plus 15 s) is snoozed on a worker, while snoozes are left."""
    if not PAUSE["on"]:
        return
    now, mono = time.time(), time.monotonic()
    with SCHEDULE.lock:
        next_ad, left = SCHEDULE.next_ad, SCHEDULE.snoozes
    if not next_ad or next_ad - now > _lead(api) + 15 or mono - PAUSE["tried"] < PAUSE_TRY_S:
        return
    if left == 0:
        if not PAUSE["out_said"]:
            PAUSE["out_said"] = True
            log.info("ad break: paused, but Twitch has no snoozes left: the ad runs")
        return
    PAUSE["tried"] = mono

    def job():
        try:
            _snooze(None, {})
        except ApiError as exc:
            log.info("ad break: paused, couldn't snooze: %s", exc.message)

    threading.Thread(target=job, name="ad-snooze", daemon=True).start()


def pause_words(on: bool) -> str:
    if not on:
        return "Ads resumed: they run when Twitch schedules them."
    with SCHEDULE.lock:
        left = SCHEDULE.snoozes
    if left == 0:
        return "Ads paused, but Twitch has no snoozes left right now, so the next ad still runs."
    more = f" ({left} snooze{'s' if left != 1 else ''} left, 5 minutes each)" if left > 0 else ""
    return "Ads paused: SprigCast snoozes each ad as it comes near, while Twitch has snoozes" + more + "."


def _pause(api, data):
    if api is not None and not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Ad Break Countdown first (+ → Plugins → Ad Break Countdown).")
    on = data.get("on")
    PAUSE.update(on=(not PAUSE["on"]) if on is None else bool(on), tried=-1e9, out_said=False)
    words = pause_words(PAUSE["on"])
    log.info("ad break: %s", words)
    return {"paused": PAUSE["on"], "said": words}


register_action("adbreak.pause", "Pause ads (SprigCast snoozes each one as it comes, while Twitch has snoozes) or "
                "resume them.", {"on": "?true pauses, false resumes (default: switch)"}, _pause)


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


def _make_timer():
    from PySide6.QtCore import QTimer

    timer = QTimer()
    timer.setInterval(LOOK_EVERY_MS)
    timer.timeout.connect(lambda: look_now(_window_api()))
    timer.start()
    return timer


_TIMER = None
try:
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _TIMER = _make_timer()
except Exception:  # pragma: no cover
    log.debug("ad break: no timer", exc_info=True)


# The card ----------------------------------------------------------------------------------------------


def lead_s(settings: dict[str, Any]) -> float:
    try:
        value = float(settings.get("lead", 60))
    except (TypeError, ValueError):
        return 60.0
    return max(15.0, min(300.0, value)) if math.isfinite(value) else 60.0


def card_words(settings: dict[str, Any], what: str, left: float, length: float, ends: bool = False) -> cards.Words:
    shown = clock_text(math.ceil(left - 1e-6))
    share = max(0.0, min(1.0, left / length)) if length > 0 else 0.0
    if what == "during":
        return cards.Words(f"{'Ending' if ends else 'Back'} in {shown}", str(settings.get("during_text", "") or "").strip(), badge="hourglass",
                           vine=share, eyebrow="Ad Break", chip="Twitch", chip_colour="#a970ff")
    return cards.Words(f"Ads in {shown}", str(settings.get("before_text", "") or "").strip(), badge="hourglass",
                       vine=share, eyebrow="Ad Break", chip="Twitch", chip_colour="#a970ff")  # (user 2026-12-06, looks redesign) top line


def paint_fitted(words: cards.Words, settings: dict[str, Any], last: bool, detail: float = 1.0):
    if last:
        settings = {**settings, "accent_color": settings.get("last_color") or "#f2b84b"}
    look = cards.look_of(settings)
    if family.wanted(look):  # (173) the mockup's card: the time and a bar
        head, _, clock = words.big.rpartition(" ")
        accent = str(settings.get("last_color") or family.AMBER) if last else family.AMBER
        top = "Ads Soon" if head.startswith("Ads") else "Ending In" if head.startswith("Ending") else "Ad Break"
        card = family.Card(440, 170, accent, top,
                           (("Twitch", family.TWITCH),), (), clock, True,
                           foot=("bar", words.vine if words.vine is not None else 1.0))
        return family.paint(card, look, H, detail)
    # (user 2026-12-08) "Ads in", "Back in" and "Ending in" share one box, so the card never changes size between them
    states = [card_words(settings, what, 1.0, 1.0, ends) for what, ends in
              (("before", False), ("during", False), ("during", True))]
    return cards.paint(cards.card_width(cards.steady(words, states), look), words, detail=detail, look=look)


@register(KIND)
class AdBreakSource(Source):
    label = "Ad Break Countdown"
    defaults = {"lead": 60, "before_text": "Quick break coming", "during_text": "Ads are playing",
                "last_color": "#f2b84b", "text_color": "#f2f7f3", "card_color": "#151c19e0",
                "accent_color": "#a970ff", "font": "", "text_scale": 100, "corners": "leaf",
                "custom_look": ""}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (("Countdown", ("lead",)), ("Card Words", ("before_text", "during_text", "last_color")))
    # (user 2026-12-22, Petal's 3-step plugin pages) Bramble's page frame reads these; the look keys go to step 3
    steps = (("Put It On Screen", ()), ("What It Shows", ("lead", "before_text", "during_text")),
             ("Pick a Look", ("last_color",)))
    units = {"lead": "s"}
    ranges = {"lead": (15, 300, 15, "s")}  # (user 2026-12-22 "can this be improved") a slider, the number beside it
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (round(H * 440 / 170), H)  # the family card's own shape (440 x 170), drawn H tall
    own_sprig_corner = "top_right"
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
        self.status = SCHEDULE.problem or "ok"
        shown = SCHEDULE.state(time.time(), lead_s(settings))
        if shown is None:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        words = card_words(settings, *shown, ending())
        last = shown[1] <= LAST_S
        key = (words.big, words.small, round(words.vine or 0, 3), last, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, words, dict(settings), last, self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame


def _get(api, data):
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Ad Break Countdown first (+ → Plugins → Ad Break Countdown).")
    now = time.time()
    with SCHEDULE.lock:
        next_in = round(SCHEDULE.next_ad - now) if SCHEDULE.next_ad > now else None
        playing = SCHEDULE.last_ad and SCHEDULE.duration and now < SCHEDULE.last_ad + SCHEDULE.duration
        left = round(SCHEDULE.last_ad + SCHEDULE.duration - now) if playing else None
        return {"nextAdIn": next_in, "adLeft": left, "duration": round(SCHEDULE.duration) or None,
                "snoozesLeft": SCHEDULE.snoozes if SCHEDULE.snoozes >= 0 else None}


register_action("adbreak.get", "When the next Twitch ad break comes, how long one playing has left (seconds) and "
                "the snoozes left.", {}, _get)


# Snooze Next Ad (user 2026-12-23 "yes on snooze") ----------------------------------------------------------------

def _clock(when: float) -> str:
    return time.strftime("%I:%M %p", time.localtime(when)).lstrip("0")


def snooze_words(answer: dict[str, Any], now: float | None = None) -> str:
    """What the streamer is told after a snooze: the ad's new time and the snoozes left."""
    now = time.time() if now is None else now
    words = "Next ad pushed back 5 minutes"
    next_ad = _when(answer.get("next_ad_at"))
    if next_ad > now:
        words += f": in {clock_text(next_ad - now)}"
    try:
        left = int(answer.get("snooze_count"))
    except (TypeError, ValueError):
        return words + "."
    return words + (". No snoozes left." if left <= 0 else f". {left} snooze{'s' if left != 1 else ''} left.")


def _no_snooze_words(exc: Exception) -> str:
    """Twitch's no, in plain words: no snoozes left (and when one comes back), no ad to snooze, or a sign-in."""
    from sprigcast.output import twitch_auth

    if isinstance(exc, twitch_auth.MissingScope):
        return "Connect Twitch again once to allow snoozing ads (Settings → Stream)."
    said = str(exc).lower()
    if "429" in said or "snooze" in said or "no more" in said:
        with SCHEDULE.lock:
            back = SCHEDULE.snooze_back
        return "No snoozes left right now" + (f": one more at {_clock(back)}." if back > time.time() else ".")
    if "live" in said or "400" in said or "no ad" in said:
        return "There's no ad to snooze: Twitch only snoozes while you're live with an ad coming."
    return f"Couldn't snooze the ad: {exc}"


def _snooze(api, data):
    from sprigcast.output import twitch_auth

    if api is not None and not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Ad Break Countdown first (+ → Plugins → Ad Break Countdown).")
    try:
        reply = twitch_auth.helix_send("POST", lambda uid: f"/channels/ads/schedule/snooze?broadcaster_id={uid}",
                                       None, scope=twitch_auth.SNOOZE_SCOPE)
    except twitch_auth.TwitchAuthError as exc:
        log.info("ad break: snooze refused: %s", exc)
        raise ApiError("refused", _no_snooze_words(exc)) from exc
    rows = reply.get("data") or []
    answer = rows[0] if rows and isinstance(rows[0], dict) else {}
    SCHEDULE.snoozed(answer)
    words = snooze_words(answer)
    log.info("ad break: snoozed: %s", words)
    return {"said": words, "snoozesLeft": SCHEDULE.snoozes if SCHEDULE.snoozes >= 0 else None}


register_action("adbreak.snooze", "Push Twitch's next ad break back 5 minutes (while you have snoozes left).",
                {}, _snooze)

SNOOZE_HOTKEY = "adbreak:snooze"


PAUSE_HOTKEY = "adbreak:pause"


def _hotkeys(collection):
    return [(SNOOZE_HOTKEY, "Ad Break Countdown: Snooze Next Ad"),
            (PAUSE_HOTKEY, "Ad Break Countdown: Pause or Resume Ads")] if any(
        s.kind == KIND for s in collection.sources) else []


def _run_hotkey(api, hid):
    run = {SNOOZE_HOTKEY: _snooze, PAUSE_HOTKEY: _pause}.get(hid)
    if run is None:
        return None
    try:
        return run(api, {})["said"]  # the status bar says what happened
    except ApiError as exc:
        return exc.message


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    if source is not None and source.kind == KIND:
        add("Snooze Next Ad", lambda: _run_hotkey(api, SNOOZE_HOTKEY))
        add("Resume Ads" if PAUSE["on"] else "Pause Ads", lambda: _run_hotkey(api, PAUSE_HOTKEY))


register_item_menu(_menu)


# (user 2026-12-05 "a preview feature to see the plugin while editing and also ... in the canvas") Source.sample
def _sample(cls, settings: dict[str, Any]):
    """Ads coming in 0:45: its Preview and its look in Build until an ad break is near."""
    return paint_fitted(card_words(settings, "before", 45.0, 60.0), settings, False)


AdBreakSource.sample = classmethod(_sample)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------

PREVIEWS = (("soon", "Ads Coming Soon"), ("playing", "Ads Playing"), ("last", "Last Seconds"))


def _moment(settings, moment, gone, detail, _size):
    if moment == "last":
        left = max(0, LAST_S - gone)
        return paint_fitted(card_words(settings, "during", left, 60.0), settings, True, detail)
    if moment == "playing":
        return paint_fitted(card_words(settings, "during", 60.0 - gone, 60.0), settings, False, detail)
    lead = max(LAST_S + 15.0, float(lead_s(settings)))
    return paint_fitted(card_words(settings, "before", lead - gone, lead), settings, False, detail)


moments.add(AdBreakSource, PREVIEWS, _moment)
