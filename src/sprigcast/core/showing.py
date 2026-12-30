"""When an overlay card is on screen (user 2026-12-08): "Stay On Screen", or "Hide After" a few seconds.

"if the setting is set to stay on screen it stays, if it's set to disappear after x [seconds], when you place it, it
fades and only shows up when it's triggered." So a card set to hide shows for its seconds when it's placed (or its
settings change), so the streamer sees where it sits, then fades out and comes back (fading in) only when a viewer
sets it off. A card set to stay never goes away.

Light: a fade is at most STEPS faded copies of the card, made only while it fades in or out; a card that's still
hands over nothing new, as before.
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np

KEY = "on_screen"
STAY, HIDE = "stay", "hide"
CHOICES = [(STAY, "Stay On Screen"), (HIDE, "Hide After")]
# (user 2026-12-13 "the show in are for plugins that are triggered like rewards and such so that if you dont have the
# space for the overlay you can still have the message work") never on screen, not even in Build: chat says it all
CHAT = "chat"
HIDDEN = (CHAT, "Hide, Chat Only")
CHAT_CHOICES = [*CHOICES, HIDDEN]
# (user 2026-12-30 "allow them not to use overlay option to hide or show it so for slower computers it can be for chat
# only") a game that plays in chat: its picture shows, or nothing is drawn or heard and chat gets everything
OVERLAY = [(STAY, "Show"), HIDDEN]
LABEL = "Overlay"
FADE_IN = 0.3  # seconds
FADE_OUT = 0.6
STEPS = 10  # faded copies per fade
# (user 2026-12-09, 0.6 test build 2: "roll call shows on live and then disappear instead of staying invisible and
# only showing on build") no longer shown for its seconds when placed or changed: Build shows it (EDITING), Live
# only when a viewer sets it off. Kept as a switch for tests.
PLACED = False
# "overlays that are placed in build should show all the time for editing but not for live" (user 2026-12-08): the
# main window sets this while Build is open and nothing goes out (no stream, no recording). One picture feeds both the
# Build preview and the output, so once something goes out the cards hide as they would on air, in Build too.
EDITING = False
# (user 2026-12-27 20:07Z) and only the plugins whose right-click Show Sample is on: the main window keeps this to
# their leaf ids, so a card or sample isn't on Build's canvas all the time
SAMPLES: set[str] = set()


def editing(source_id: str | None) -> bool:
    """Build is open, nothing goes out, and this plugin's Show Sample is on (no id: Build is open)."""
    return EDITING and (source_id is None or source_id in SAMPLES)


def stays(settings: dict[str, Any]) -> bool:
    return str(settings.get(KEY) or HIDE) == STAY


def chat_only(settings: dict[str, Any]) -> bool:
    return str(settings.get(KEY) or HIDE) == CHAT


def nothing(source, w: int, h: int) -> np.ndarray | None:
    """What a painted card (its _card an Aside, its _frame a Frame) hands over while it's chat only: one clear frame,
    then nothing new, with its pictures let go."""
    from sprigcast.core import painted

    if source._card.landed == ("unseen",):
        return None
    source._card.drop()
    source._card.landed = ("unseen",)
    source._frame.release()
    source.status = "playing in chat only"
    return painted.clear_frame(w, h)


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


class Showing:
    """One card's fade: step(want) each tick, then out(frame) the picture to hand over."""

    def __init__(self, placed_for: float = 0.0, owner: str | None = None):
        self.owner = owner  # the leaf's id: held up in Build only while its Show Sample is on
        now = time.monotonic()
        self.until = now + (max(0.0, placed_for) if PLACED else 0.0)  # placed (or settings changed): shown until then
        self.level = 0.0  # 0 hidden .. 1 fully shown (before easing)
        self._at = now
        self._full = None  # the last full picture handed over by the card
        self._sent = None  # the step last handed over (None: the full picture as it came)
        self._for_editing = False  # shown only because Build is open (EDITING)

    def placed(self, seconds: float) -> None:
        """Show it for `seconds` from now (just placed, or its settings changed), then fade if it's set to hide."""
        if PLACED:
            self.until = max(self.until, time.monotonic() + max(0.0, seconds))

    def placing(self) -> bool:
        return time.monotonic() < self.until

    def step(self, want: bool, never: bool = False) -> float:
        now = time.monotonic()
        dt, self._at = min(0.25, now - self._at), now
        if never:  # Chat Message Only: gone at once, Build too
            self._for_editing = False
            self.level = 0.0
            return self.level
        if editing(self.owner):
            self._for_editing = not want  # up only so Build can show it
            want = True
        elif self._for_editing:
            # (Dew 2026-12-09, 0.6 test build 2) Build closed, or a stream or recording started: a card held up for
            # editing goes at once rather than fading on Live (a Cut would show the fade)
            self._for_editing = False
            if not want:
                self.level = 0.0
                return self.level
        if want:
            self.level = min(1.0, self.level + dt / FADE_IN) if FADE_IN > 0 else 1.0
        else:
            self.level = max(0.0, self.level - dt / FADE_OUT) if FADE_OUT > 0 else 0.0
        return self.level

    @property
    def hidden(self) -> bool:
        return self.level <= 0.0

    def out(self, frame: np.ndarray | None) -> np.ndarray | None:
        """What to hand over this tick: the card's new picture (faded while fading), a new faded step, or None."""
        if frame is not None:
            self._full, self._sent = frame, None
        full = self._full
        if full is None:
            return None
        step = round(_ease(self.level) * STEPS)
        if step >= STEPS:
            if frame is not None:
                return frame
            if self._sent is None:
                return None
            self._sent = None
            return full
        if frame is None and step == self._sent:
            return None
        self._sent = step
        # premultiplied BGRA: every channel scales with alpha
        return (full.astype(np.uint16) * (step * 256 // STEPS) >> 8).astype(np.uint8)

    def gone(self) -> None:
        """Fully faded and cleared: the next picture starts fresh."""
        self._full, self._sent = None, None
