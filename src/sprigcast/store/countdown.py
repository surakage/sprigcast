"""Countdown: a countdown on stream, for a "Starting soon" bloom or a break, on SprigCast's clock card.

Add Countdown (+ → Plugins → Countdown): it gets a sprig of its own with the card in the top left corner of
your bloom, in every shape. Move or resize it like anything else.

It counts down a Time (hours, minutes and seconds: 5 minutes is 00:05:00). With Restart when shown on (the
default) it starts over each time it comes on screen, so a "Starting soon" bloom always shows the whole
countdown. A vine along the bottom of the card shrinks as the time runs out.

Start, pause, reset and add time with hotkeys (Tools → Hotkeys → Plugins), a right-click on it, the Stream Deck
(Run action) or from an app:
    {"do": "countdown.start"}                 start or carry on ("minutes": 10 starts a fresh 10-minute one)
    {"do": "countdown.pause"}
    {"do": "countdown.toggle"}                start or pause, for one button
    {"do": "countdown.reset"}                 back to the start, stopped
    {"do": "countdown.add", "seconds": 60}    more time; negative takes some off
    {"do": "countdown.get"}                   where it is: {"seconds", "running", "done", "text"}
With more than one Countdown, those (and the hotkeys) are for the ones on air now, or every one when none is on
air; "source": "name" picks one. Each answer says which: "source" (the one the numbers are about) and "sources".
Apps hear "countdown.changed" after each of those, and "countdown.done" when it reaches 0 on screen.

Only Counts While Live (on, user 2026-12-06): offline it never runs; it waits at its whole Time and starts over
from it when you go live (and goes back to it when the stream ends). Off, it runs whenever it's shown.

Settings: Time (kept as "seconds"), Label (small words above the time), Done text (shown when it ends), Restart when shown,
Vine, Hide when stopped, Text colour and Card colour (a colour ending in 00 is see-through).

At zero, go to: a bloom to switch to when it reaches 0 on screen (a "Starting soon" countdown that goes to Just
Chatting by itself), after Wait before switching (0 s), and Only while live (on) so a test run off stream stays put.

It's light: off screen it does nothing at all, and on screen the card is drawn again only when the time on it
changes, once a second, on the pictures lane (not the render thread). Its box is the card, as wide as the
whole countdown needs, so it stays put while it counts and a selection hugs it. Where it is is kept with your
blooms, so it carries on after a restart.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import time
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, commit_settings, register_action, send_event
from sprigcast.core import cards, family, moments, painted
from sprigcast.core.scene import CARD_START
from sprigcast.core.cards import clock_text
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import output_since, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "countdown", "name": "Countdown", "version": 70, "adds": "Source",
          "works_with": "Works on its own",
          "about": "A countdown on a SprigCast card, for a Starting soon bloom or a break.",
          "new": "A simpler settings page in steps: how long, what it says, what happens at zero, then Pick a Look."}

# "countdown" was the plugins-folder example's kind: owning it, a countdown made from the example becomes this card
# (its minutes carry on). The example is "example_countdown" now (plugins.py). Version 1 called it countdown_timer.
KIND = "countdown"
OLD_KIND = "countdown_timer"
KINDS = (KIND, OLD_KIND)
H = cards.H
W = 569  # how wide the card starts (the overlay family card, 440 x 170 drawn 220 tall): it never changes size
MOST_MINUTES = 24 * 60
MOST_SECONDS = MOST_MINUTES * 60
RESTART_WAIT = 0.5  # seconds a countdown coming on screen waits to be started over before it draws anyway


# What it reads -------------------------------------------------------------------------------------


def _float(settings: dict[str, Any], key: str, default: float = 0.0) -> float:
    try:
        value = float(settings.get(key, default) or 0.0)
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


def seconds_of(settings: dict[str, Any]) -> float:
    """The countdown's Time in seconds (user 2026-12-02: one H:M:S time, 5 minutes is 00:05:00). A countdown saved
    before kept "minutes": that, in seconds, until the pop-up saves "seconds"."""
    if settings.get("seconds") is not None:
        value = _float(settings, "seconds", 300.0)
    else:
        value = _float(settings, "minutes", 5.0) * 60
    return max(0.0, min(MOST_SECONDS, value))


def minutes_of(settings: dict[str, Any]) -> float:
    return seconds_of(settings) / 60


def running(settings: dict[str, Any]) -> bool:
    return _float(settings, "run_since") > 0


def counted(settings: dict[str, Any], now: float) -> float:
    """Seconds it has run (now is time.time())."""
    since = _float(settings, "run_since")
    return _float(settings, "banked") + (max(0.0, now - since) if since > 0 else 0.0)


def length(settings: dict[str, Any]) -> float:
    """The whole countdown in seconds (its Time, and time added or taken off)."""
    return max(0.0, seconds_of(settings) - min(0.0, _float(settings, "banked")))


def reading(settings: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """Where it is: seconds (shown), counting (moving now), done (at 0), text, vine (share left) and problem."""
    now = time.time() if now is None else now
    out = {"seconds": 0.0, "counting": False, "done": False, "problem": "", "vine": None}
    left = seconds_of(settings) - counted(settings, now)
    out["done"] = left <= 0 and (running(settings) or _float(settings, "banked") > 0)
    out["counting"] = running(settings) and left > 0
    whole = length(settings)
    out["vine"] = max(0.0, min(1.0, math.ceil(left - 1e-6) / whole)) if whole > 0 else 0.0
    out["seconds"] = max(0.0, float(math.ceil(left - 1e-6)))  # 0:01 stays up until it's really 0
    done_text = str(settings.get("done_text", "") or "").strip()
    out["text"] = done_text if out["done"] and done_text else clock_text(out["seconds"])
    return out


def hidden(settings: dict[str, Any], read: dict[str, Any]) -> bool:
    """Hide when stopped: not started yet, or done with no Done text."""
    if not settings.get("hide_when_stopped", False):
        return False
    if read["done"]:
        return not str(settings.get("done_text", "") or "").strip()
    if read["counting"]:
        return False
    return read["seconds"] == 0 or (not running(settings) and _float(settings, "banked") == 0)


# Start, pause, reset: each gives the settings to keep ---------------------------------------------


def started(settings: dict[str, Any], now: float) -> dict[str, Any]:
    if seconds_of(settings) - counted(settings, now) <= 0:
        return {**settings, "banked": 0.0, "run_since": now}  # a finished countdown starts over
    if running(settings):
        return dict(settings)
    return {**settings, "run_since": now}


def paused(settings: dict[str, Any], now: float) -> dict[str, Any]:
    if not running(settings):
        return dict(settings)
    return {**settings, "banked": counted(settings, now), "run_since": 0.0}


def toggled(settings: dict[str, Any], now: float) -> dict[str, Any]:
    if running(settings) and not reading(settings, now)["done"]:
        return paused(settings, now)
    return started(settings, now)


def reset(settings: dict[str, Any], now: float = 0.0) -> dict[str, Any]:
    return {**settings, "banked": 0.0, "run_since": 0.0}


def restarted(settings: dict[str, Any], now: float) -> dict[str, Any]:
    return {**settings, "banked": 0.0, "run_since": now}


def added(settings: dict[str, Any], seconds: float, now: float) -> dict[str, Any]:
    """seconds more left (negative: less)."""
    return {**settings, "banked": _float(settings, "banked") - seconds}


# Drawing ------------------------------------------------------------------------------------------


def longest(settings: dict[str, Any]) -> str:
    """The longest time the card shows, digits as 0: its box is this wide, so it stays put as it counts."""
    return cards.even(clock_text(length(settings)))


def card_words(text: str, label: str, counting: bool, vine: float | None) -> cards.Words:
    return cards.Words(text, label, small_on_top=True, badge="sprig" if counting else "sprig_quiet", vine=vine)


DONE_SHRINK = 0.6  # a Done text may be drawn this much smaller than the time, to fit the same box


def card_width(longest_text: str, text: str, label: str, vine: bool, look=None, done_text: str = "") -> int:
    """The box: wide enough for the longest time it shows and its Done text (smaller), from the start, so the card
    never changes size when it reaches 0 (user 2026-12-06: it grew from 285 to 576 at "Starting now", and its sprig
    jumped in size when moved)."""
    v = 1.0 if vine else None
    shown = [cards.Words(longest_text, label, vine=v)]
    if any(c.isdigit() for c in text):
        shown.append(cards.Words(cards.even(text), label, vine=v))
    elif text:
        done_text = done_text or text
    if done_text:
        shown.append(cards.Words(done_text, label, shrink=DONE_SHRINK))  # drawn without the vine
    return cards.card_width(shown, look)


def paint(text: str, label: str, settings: dict[str, Any], counting: bool, vine: float | None,
          detail: float = 1.0, width: int = W):
    """The card as a QImage (premultiplied), width x H: the label above the time, the vine under it."""
    return cards.paint(width, card_words(text, label, counting, vine), detail=detail, look=cards.look_of(settings))


def paint_fitted(text: str, label: str, settings: dict[str, Any], counting: bool, vine: float | None,
                 has_vine: bool, detail: float = 1.0):
    """paint, at the width the words need (card_width): measured on the pictures lane with the painting, not on
    the render thread (the first measure with the card's font cost the stream timer's wake 35 ms on the PC)."""
    look = cards.look_of(settings)
    if family.wanted(look):  # (Dew, 0.6 test build 2) the overlay family's card, like the others (mockup 173)
        timed = any(c.isdigit() for c in text)
        card = family.Card(440, 170, family.LEAF if counting else family.AMBER, label or "Countdown", (), (),
                           text, timed, foot=("bar", vine) if has_vine and vine is not None else ())
        return family.paint(card, look, H, detail)
    done_text = str(settings.get("done_text", "") or "").strip()
    width = card_width(longest(settings), cards.even(text), label, has_vine, look, done_text)
    # (2026-12-09, every look the glass card) at least the family card's width, so a placed countdown keeps its size
    return paint(text, label, settings, counting, vine, detail, max(width, round(H * 440 / 170)))


# Telling the app (the source runs on the render thread; these run on the UI thread) ---------------


def _window_api():
    """The SprigCast API of the main window, or None (tests, or while it's starting)."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else []:
        if isinstance(getattr(type(widget), "api", None), property) and getattr(widget, "control", None) is not None:
            try:
                return widget.api
            except Exception:
                return None
    return None


def _make_ui():
    from PySide6.QtCore import QObject, Signal, Slot

    class Ui(QObject):
        """Lives on the UI thread; the render thread asks through its signals, which Qt queues over."""

        restart = Signal(str)
        finished = Signal(str)
        stop = Signal(str)

        def __init__(self):
            super().__init__()
            self.restart.connect(self.on_restart)
            self.finished.connect(self.on_finished)
            self.stop.connect(self.on_stop)

        @Slot(str)
        def on_stop(self, source_id: str) -> None:
            """Offline (Only While Live): back to its whole Time, waiting for the stream."""
            api = _window_api()
            source = next((s for s in api.col.sources if s.id == source_id), None) if api is not None else None
            if source is not None and source.kind in KINDS and (running(source.settings) or
                                                                _float(source.settings, "banked")):
                change(api, [source], reset)

        @Slot(str)
        def on_restart(self, source_id: str) -> None:
            api = _window_api()
            source = next((s for s in api.col.sources if s.id == source_id), None) if api is not None else None
            if source is not None and source.kind in KINDS:
                change(api, [source], restarted)

        @Slot(str)
        def on_finished(self, source_id: str) -> None:
            api = _window_api()
            source = next((s for s in api.col.sources if s.id == source_id), None) if api is not None else None
            if source is None:
                return
            log.info("countdown %s reached 0", source.name)
            try:
                send_event(api, "countdown.done", {"source": source.name})
            except Exception:
                log.debug("couldn't tell apps the countdown ended", exc_info=True)
            at_zero(api, {**CountdownSource.defaults, **source.settings})

    return Ui()


_UI = None


def at_zero(api, settings: dict[str, Any], later=None) -> bool:
    """It reached 0: switch to the At zero bloom (after the wait), if there is one and (Only while live) you're live.
    True when a switch is on its way. later(ms, fn) waits (QTimer.singleShot in the app)."""
    bloom = str(settings.get("at_zero_bloom", "") or "").strip()
    if not bloom or (settings.get("at_zero_live_only", True) and output_since("stream") is None):
        return False
    wait = max(0.0, min(600.0, _float(settings, "at_zero_wait")))

    def go() -> None:
        try:
            api.run("bloom.show", {"bloom": bloom})
        except ApiError as exc:
            log.info("countdown: couldn't go to the At zero bloom (%s)", exc.message)

    if later is None:
        from PySide6.QtCore import QTimer

        later = QTimer.singleShot
    if wait > 0:
        later(round(wait * 1000), go)
    else:
        go()
    return True


def _ui():
    global _UI
    if _UI is None:
        _UI = _make_ui()
    return _UI


try:  # made now, on the UI thread (plugins load there), so it belongs to it
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _ui()
except Exception:  # pragma: no cover - no Qt: it still draws, it just can't restart itself
    log.debug("countdown: no UI thread helper", exc_info=True)


LIVE_DELAY = 2.0  # (user 2026-12-08) Only Counts While Live starts this long after the stream goes live


def live_now(now: float | None = None) -> bool:
    """Live for at least LIVE_DELAY seconds: when Only Counts While Live lets it count."""
    since = output_since("stream")
    return since is not None and (time.monotonic() if now is None else now) - since >= LIVE_DELAY


@register(KIND)
class CountdownSource(Source):
    label = "Countdown"
    defaults = {"seconds": 300.0, "label": "", "done_text": "Starting Now",
                "restart_on_show": True, "live_only": True, "vine": True, "hide_when_stopped": False,
                "at_zero_bloom": "", "at_zero_wait": 0, "at_zero_live_only": True,
                "text_color": "#f2f7f3", "card_color": "#151c19e8", "accent_color": "#4fd88f", "font": "", "text_scale": 100,
                "corners": "leaf", "custom_look": ""}
    ranges = {"at_zero_wait": (0, 600, 1, " s")}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Timer", ("seconds", "label", "done_text")),
        ("At Zero", ("at_zero_bloom", "at_zero_wait", "at_zero_live_only")),
        ("Options", ("live_only", "restart_on_show", "vine", "hide_when_stopped")),
    )
    labels = {"seconds": "Time", "live_only": "Only Counts While Live", "label": "Words Above the Time",
              "done_text": "Words at Zero", "at_zero_bloom": "Then Go To"}
    placeholders = {"label": "Starting In", "at_zero_bloom": "Stay on This Bloom"}
    hints = {"label": "Leave Empty to Show Only the Time"}
    # (user 2026-12-22, Petal's step pages) numbered steps; the look keys go to Pick a Look by themselves
    steps = (("How Long", ("seconds", "live_only", "restart_on_show", "hide_when_stopped")),
             ("What It Says", ("label", "done_text")),
             ("At Zero", ("at_zero_bloom", "at_zero_wait", "at_zero_live_only")),
             ("Pick a Look", ("vine",)))
    bloom_keys = ("at_zero_bloom",)
    shows_when = {"at_zero_wait": ("at_zero_bloom", None), "at_zero_live_only": ("at_zero_bloom", None)}
    sleeps = True  # off screen it does nothing; back on screen it draws the time as it is then
    keeps_picture = True  # (only if the time changed meanwhile: its texture stays while it sleeps)
    sharp = True  # drawn at the size it's shown
    own_sprig = (round(H * 440 / 170), H)  # the family card's own shape (440 x 170), drawn H tall
    own_sprig_corner = "top_left"
    card_box = (W, "left")  # main_window keeps the card where it was when its box grows or shrinks
    own_sprig_height = CARD_START  # (user 2026-12-08) starts 480 wide on 1080p, height by its shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """The card at its full time, a third of the vine gone (the pop-up's Preview): nothing starts counting."""
        s = {**cls.defaults, **settings}
        text = clock_text(seconds_of(s))
        label = str(s.get("label", "") or "").strip()
        vine = 0.66 if s.get("vine", True) else None
        return paint_fitted(text, label, s, True, vine, vine is not None, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._shown: tuple | None = None  # the clear card's key while it's hidden
        self._card = painted.Aside(self._frame)  # painted on the pictures lane, not the render thread
        self._was_done: bool | None = None  # last frame's state, to hear it reach 0
        self._asked_at = 0.0  # when it asked the UI thread to start it over (drawn once that's done)
        self._w = W  # the card on screen (a new width counts once its picture lands)
        self._live: bool | None = None  # live when last drawn (Only Counts While Live)
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def start(self) -> None:
        self._came_on()

    def wake(self) -> None:
        self._came_on()  # the card is drawn again only if what it shows changed (keeps_picture)

    def _came_on(self) -> None:
        self._was_done = None
        self._live = None
        if self._waits_for_live():
            return  # offline: video_frame holds it at its whole Time
        if self.settings.get("restart_on_show", True) and _UI is not None:
            self._live = live_now() if self.settings.get("live_only", True) else None
            self._asked_at = time.monotonic()
            _UI.restart.emit(self.id)  # the UI thread starts it over and saves that

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._shown = None  # draw it again with the new look
        self._card.forget()
        self._asked_at = 0.0

    def sleep(self) -> None:
        self._frame.release()  # the texture has the picture

    def _waits_for_live(self) -> bool:
        return bool(self.settings.get("live_only", True)) and not live_now()

    def _follow_live(self) -> None:
        """Only Counts While Live (user 2026-12-06 "it should never start when i am offline only when i am live"):
        offline it stays at its whole Time; going live starts it over from there, LIVE_DELAY seconds after."""
        if not self.settings.get("live_only", True) or _UI is None:
            return
        live = live_now()
        if live == self._live:
            return
        was, self._live = self._live, live
        if not live:
            _UI.stop.emit(self.id)  # nothing to wait for: a stopped countdown shows its whole Time
        elif was is False or self.settings.get("restart_on_show", True):  # just went live, or came on while live
            _UI.restart.emit(self.id)
            self._asked_at = time.monotonic()

    def video_frame(self) -> np.ndarray | None:
        self._follow_live()
        if self._asked_at and time.monotonic() - self._asked_at < RESTART_WAIT:
            return None  # starting over: wait a moment for it rather than flash the old time
        self._asked_at = 0.0
        settings = self.settings
        read = reading(settings)
        self.status = read["problem"] or "ok"
        if self._was_done is False and read["done"] and _UI is not None:
            _UI.finished.emit(self.id)
        self._was_done = read["done"]
        label = str(settings.get("label", "") or "").strip()
        if read["done"] and read["text"] != clock_text(0):
            label = ""  # the Done text says it all ("Starting in" over "Starting now" read twice)
        vine = read["vine"] if settings.get("vine", True) and not read["done"] else None
        gone = hidden(settings, read)
        has_vine = read["vine"] is not None and bool(settings.get("vine", True))
        key = (longest(settings), has_vine, gone, read["text"], label, read["counting"], vine,
               cards.look_of(settings).key, self.detail)
        if gone:
            if key == self._shown:
                return None  # nothing changed: nothing drawn, nothing uploaded
            self._shown = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._shown = None
        frame = self._card.picture(key, paint_fitted, read["text"], label, dict(settings), read["counting"], vine,
                                   has_vine, self.detail)
        if frame is not None:
            self._w = self._card.width(frame)  # the card's width as the lane painted it
        return frame


@register(OLD_KIND)
class CountdownTimerSource(CountdownSource):
    """A countdown made with version 1 (kind countdown_timer): the same card, left out of the + menu."""

    label = ""  # its steps, cards and rules come from Countdown's


# The API, hotkeys and right-click ----------------------------------------------------------------


def on_air_ids(col) -> set[str]:
    """Ids of the sources showing now: in the bloom on air on each switched-on canvas, through its sprigs, eye on."""
    configs = {s.id: s for s in col.sources}
    scenes = {s.id: s for s in col.scenes}
    found: set[str] = set()

    def walk(scene, canvas_id: str, depth: int = 0) -> None:
        for item in scene.items:
            config = configs.get(item.source)
            if config is None or not item.visible or depth > 16:
                continue
            found.add(config.id)
            part = col.part_of(config)
            if part is not None:
                walk(col.shape_for(part, canvas_id), canvas_id, depth + 1)

    for canvas in col.canvases:
        scene = scenes.get(col.active_scenes.get(canvas.id))
        if scene is not None and getattr(canvas, "enabled", True):
            walk(scene, canvas.id)
    return found


def _countdowns(api, data: dict | None = None, *, control: bool = True) -> list:
    """The countdowns this is for: the one named (source); else the ones on air now; else, with none on air, every
    one. The ones on air come first, so the answer (the first)
    is about the card viewers see: with one off air and one on air, the answers were all about the one off air
    (PC check 2026-11-19)."""
    if data and data.get("source") is not None:
        source = api._source(data, "source")
        if source.kind not in KINDS:
            raise ApiError("bad_request", f"{source.name} isn't a countdown.")
        return [source]
    found = [s for s in api.col.sources if s.kind in KINDS]
    if not found:
        raise ApiError("not_found", "Add a Countdown first (+ → Plugins → Countdown).")
    try:
        showing = on_air_ids(api.col)
    except Exception:  # noqa: BLE001 (an odd garden: every countdown, as before)
        log.debug("countdown: couldn't tell what's on air", exc_info=True)
        showing = set()
    on_air = [s for s in found if s.id in showing]
    found = on_air or found
    return found


def _answer(source) -> dict[str, Any]:
    read = reading(source.settings)
    return {"source": source.name, "seconds": round(read["seconds"], 1), "running": read["counting"],
            "done": read["done"], "text": read["text"]}


def _answers(sources) -> dict[str, Any]:
    """The answer: about the first (source names it), with sources naming every countdown it was for."""
    return {**_answer(sources[0]), "sources": [s.name for s in sources]}


def change(api, sources, how) -> dict:
    """Give each countdown how(settings, now), save it (it's kept with your blooms) and redraw. Answers the first."""
    now = time.time()
    for source in sources:
        source.settings = how(dict(source.settings), now)
    commit_settings(api.host, sources, "countdown")
    for source in sources:  # one event for each countdown it changed
        try:
            send_event(api, "countdown.changed", _answer(source))
        except Exception:
            log.debug("couldn't tell apps about the countdown", exc_info=True)
    return _answers(sources)


def _seconds(data, key: str) -> float:
    value = data.get(key)
    if isinstance(value, str):
        try:
            value = float(value.strip())  # web links send text
        except ValueError:
            pass
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ApiError("bad_request", f"{key} must be a number.")
    return float(value)


def _start(api, data):
    found = _countdowns(api, data)
    if data.get("seconds") is not None:
        seconds = _seconds(data, "seconds")
        if not 0 < seconds <= MOST_SECONDS:
            raise ApiError("bad_request", f"seconds must be above 0 and at most {MOST_SECONDS}.")
        return change(api, found, lambda s, now: {**restarted(s, now), "seconds": seconds})
    if data.get("minutes") is not None:
        minutes = _seconds(data, "minutes")
        if not 0 < minutes <= MOST_MINUTES:
            raise ApiError("bad_request", f"minutes must be above 0 and at most {MOST_MINUTES}.")
        return change(api, found, lambda s, now: {**restarted(s, now), "seconds": minutes * 60})
    return change(api, found, started)


def _pause(api, data):
    return change(api, _countdowns(api, data), paused)


def _toggle(api, data):
    return change(api, _countdowns(api, data), toggled)


def _reset(api, data):
    return change(api, _countdowns(api, data), reset)


def _add(api, data):
    seconds = _seconds(data, "seconds")
    return change(api, _countdowns(api, data), lambda s, now: added(s, seconds, now))


def _get(api, data):
    return _answers(_countdowns(api, data, control=False)[:1])


_WHICH = {"source": "?which Countdown (default: the ones on air; with none on air, every one)"}
register_action("countdown.start", "Start the countdown, or carry on after a pause. seconds or minutes starts a "
                "fresh one.", {"seconds": "?a countdown of this many seconds, from the start",
                               "minutes": "?the same in minutes", **_WHICH}, _start)
register_action("countdown.pause", "Pause the countdown.", dict(_WHICH), _pause)
register_action("countdown.toggle", "Start the countdown, or pause it if it's going.", dict(_WHICH), _toggle)
register_action("countdown.reset", "The countdown back to the start, stopped.", dict(_WHICH), _reset)
register_action("countdown.add", "Add seconds to the countdown; negative takes time off.",
                {"seconds": "how many seconds", **_WHICH}, _add)
register_action("countdown.get", "Where the countdown is, without changing it.",
                {"source": "?which Countdown (default: the one on air, else the first)"}, _get)


HOTKEYS = {
    "countdown:toggle": ("Countdown: start or pause", toggled),
    "countdown:reset": ("Countdown: reset", reset),
    "countdown:add": ("Countdown: add a minute", lambda s, now: added(s, 60, now)),
}


def _hotkeys(collection):
    if not any(s.kind in KINDS for s in collection.sources):
        return []
    return [(hid, label) for hid, (label, _fn) in HOTKEYS.items()]


def _run_hotkey(api, hid):
    entry = HOTKEYS.get(hid)
    if entry is None:
        return None
    try:
        change(api, _countdowns(api), entry[1])
    except ApiError as exc:
        log.info("countdown hotkey: %s", exc)
        return exc.message
    return None


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    if source is None or source.kind not in KINDS:
        return
    going = reading(source.settings)["counting"]
    add("Pause" if going else "Start", lambda: change(api, [source], toggled))
    add("Reset", lambda: change(api, [source], reset))
    add("Add a minute", lambda: change(api, [source], lambda s, now: added(s, 60, now)))


register_item_menu(_menu)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _previews(settings: dict[str, Any]) -> list[tuple[str, str]]:
    return [("counting", "Counting Down"), ("last", "Last Seconds"), ("done", "Time's Up")]


def _moment(settings, moment, gone, detail, _size):
    label, done = str(settings.get("label", "") or "").strip(), str(settings.get("done_text", "") or "").strip()
    has_vine = bool(settings.get("vine", True))
    whole = max(1.0, float(seconds_of(settings)))
    left = max(0.0, whole * 0.66 - gone if moment == "counting" else 5.0 - gone if moment == "last" else 0.0)
    if left <= 0:
        return paint_fitted(done or clock_text(0), "" if done else label, settings, False, None, has_vine, detail)
    return paint_fitted(clock_text(left), label, settings, True, left / whole if has_vine else None, has_vine, detail)


moments.add(CountdownSource, _previews, _moment)
