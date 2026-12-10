"""Global hotkeys on Linux (X11): each combo is grabbed on the root window, so it reaches SprigCast while a game or
another app has focus, as RegisterHotKey does on Windows.

python-xlib speaks X's own protocol (no compiled parts). The grabs are made on a connection of their own, read on a
thread of its own; each press and let-go is handed to the caller there (Hotkeys and PushKey pass them on with a Qt
signal). A combo another app already grabbed is left out and said once in the log.

Wayland gives no app the keyboard of another, so there grabs would only work while an X window had focus:
`supported()` says no and the desktop's Global Shortcuts portal is asked instead (app/hotkeys_portal.py).
"""

from __future__ import annotations

import logging
import os
import select
import threading
from typing import Callable

log = logging.getLogger(__name__)

# Qt's names for keys (QKeySequence's text) as X's keysym names.
NAMED = {
    "space": "space", "tab": "Tab", "esc": "Escape", "return": "Return", "enter": "Return", "ins": "Insert",
    "del": "Delete", "home": "Home", "end": "End", "pgup": "Prior", "pgdown": "Next", "left": "Left",
    "right": "Right", "up": "Up", "down": "Down", "pause": "Pause", "print": "Print", "scrolllock": "Scroll_Lock",
    "backspace": "BackSpace",
}
PUNCTUATION = {
    "-": "minus", "=": "equal", "[": "bracketleft", "]": "bracketright", ";": "semicolon", "'": "apostrophe",
    ",": "comma", ".": "period", "/": "slash", "\\": "backslash", "`": "grave", "+": "plus",
}


def supported(environ=None) -> bool:
    """An X11 session: a display to grab keys on, and not Wayland (where X only sees its own windows' keys)."""
    env = os.environ if environ is None else environ
    if env.get("WAYLAND_DISPLAY") or env.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return False
    return bool(env.get("DISPLAY"))


def split(combo: str) -> tuple[list[str], str] | None:
    """Qt's "Ctrl+Alt+F5" as (["ctrl", "alt"], "F5"); None for modifiers alone or nothing."""
    if not combo:
        return None
    parts = [p for p in combo.replace(" ", "").split("+") if p]
    if combo.endswith("++"):
        parts.append("+")
    mods = [p.lower() for p in parts if p.lower() in ("ctrl", "alt", "shift", "meta")]
    keys = [p for p in parts if p.lower() not in ("ctrl", "alt", "shift", "meta")]
    if len(keys) != 1:
        return None
    return mods, keys[0]


def keysym_name(key: str) -> str | None:
    """X's name for a key from Qt's ("F5" -> "F5", "PgUp" -> "Prior", "A" -> "a", "-" -> "minus")."""
    low = key.lower()
    if low in NAMED:
        return NAMED[low]
    if low.startswith("f") and low[1:].isdigit() and 1 <= int(low[1:]) <= 24:
        return f"F{int(low[1:])}"
    if len(key) == 1:
        if key.isalnum():
            return low
        return PUNCTUATION.get(key)
    return None


class Grabber:
    """Grabs `bindings` ({combo: (on_press, on_release or None)}) until stop()."""

    def __init__(self, bindings: dict[str, tuple[Callable[[], None], Callable[[], None] | None]]):
        from Xlib import X, XK, display

        self._X = X
        self._display = display.Display()
        root = self._display.screen().root
        masks = {"ctrl": X.ControlMask, "shift": X.ShiftMask, "alt": X.Mod1Mask, "meta": X.Mod4Mask}
        # Caps Lock and Num Lock change the state X reports: each grab is made with and without them.
        self._ignored = X.LockMask | X.Mod2Mask
        self._keys: dict[tuple[int, int], tuple[Callable[[], None], Callable[[], None] | None]] = {}
        self.grabbed: list[str] = []
        for combo, calls in bindings.items():
            parts = split(combo)
            name = keysym_name(parts[1]) if parts else None
            keysym = XK.string_to_keysym(name) if name else 0
            code = self._display.keysym_to_keycode(keysym) if keysym else 0
            if not code:
                log.info("hotkey %r has no key on this keyboard", combo)
                continue
            mods = 0
            for mod in parts[0]:
                mods |= masks[mod]
            failed: list = []
            for extra in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                root.grab_key(code, mods | extra, True, X.GrabModeAsync, X.GrabModeAsync,
                              onerror=lambda err, *_: failed.append(err))
            self._display.sync()
            if failed:
                log.info("hotkey %r is already another app's; it works while SprigCast is focused", combo)
                for extra in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                    root.ungrab_key(code, mods | extra)
                continue
            self._keys[(code, mods)] = calls
            self.grabbed.append(combo)
        self._root = root
        self._down: set[tuple[int, int]] = set()
        self._next = None  # an event read ahead (see _repeats), handled before the next one from X
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hotkeys-x11", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        X, d = self._X, self._display
        try:
            while not self._stop.is_set():
                event, self._next = self._next, None
                if event is None:
                    if not d.pending_events():
                        select.select([d.fileno()], [], [], 0.2)
                        if not d.pending_events():
                            continue
                    event = d.next_event()
                if event.type not in (X.KeyPress, X.KeyRelease):
                    continue
                key = (event.detail, event.state & ~self._ignored & 0xFF)
                if event.type == X.KeyRelease:  # let go after a modifier was: the state no longer has it
                    key = next((held for held in self._down if held[0] == event.detail), key)
                calls = self._keys.get(key)
                if calls is None:
                    continue
                if event.type == X.KeyRelease and self._repeats(event):
                    continue  # a key held down: X sends a let-go and a press each repeat
                if event.type == X.KeyPress:
                    if key in self._down:
                        continue
                    self._down.add(key)
                    calls[0]()
                else:
                    self._down.discard(key)
                    if calls[1] is not None:
                        calls[1]()
        except Exception as exc:  # noqa: BLE001 (the X connection went away: the session ended)
            if not self._stop.is_set():
                log.info("global hotkeys stopped: %s", exc)

    def _repeats(self, release) -> bool:
        """A let-go followed at once by a press of the same key at the same moment is the key repeating."""
        d = self._display
        if not d.pending_events():
            return False
        following = d.next_event()
        if (following.type == self._X.KeyPress and following.detail == release.detail
                and following.time == release.time):
            return True
        self._next = following  # not a repeat: handled next
        return False

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1)
        try:
            self._root.ungrab_key(self._X.AnyKey, self._X.AnyModifier)
            self._display.close()
        except Exception:  # noqa: BLE001 (already closed with the session)
            pass
