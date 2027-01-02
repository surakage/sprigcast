"""Hotkeys that work even while a game or another app has focus.

Combos are stored the way Qt writes them ("Ctrl+Alt+1") and handed to pynput's global
keyboard hook. If pynput can't start (no permission, unsupported platform), the same combos
become ordinary shortcuts that work while SprigCast's window is focused.
"""

from __future__ import annotations

import logging
import sys
import threading
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QWidget

from sprigcast.core.scene import SceneCollection

log = logging.getLogger(__name__)

TOGGLE_STREAM = "toggle_stream"
TOGGLE_RECORD = "toggle_record"
PAUSE_RECORD = "pause_record"  # pause the recording / carry on in the same file
CHAPTER_MARK = "chapter_mark"  # a chapter mark in the recording at this moment
SAVE_REPLAY = "save_replay"  # save the replay buffer's last seconds as clips
SCREENSHOT = "screenshot"  # a PNG of each shape on air, in the recordings folder
TOGGLE_CLIPS = "toggle_clips"  # keep clips ready (replay buffer) on / off
TOGGLE_MODE = "toggle_mode"  # switch between Build and Live
AWAY_TOGGLE = "away_toggle"  # Away mode on, or Back (sprigcast/away_mode.py, Petal pc-08/link)
MUTE_ALL = "mute_all"  # mute every sound, or unmute them all when everything is muted
SCENE_PREFIX = "scene:"
SOUND_PREFIX = "sound:"  # "sound:<source id>:<toggle|mute|unmute>"
MEDIA_PREFIX = "media:"  # "media:<source id>:<toggle|play|pause|restart|stop|next|previous>"
STATE_PREFIX = "state:"  # "state:<sprig id>:<state name>"; an empty name goes back to as built
STAND_BY_PREFIX = "stand-by:"  # "stand-by:<source id>": the camera's Stand By card on / off
GAME_PREFIX = "game:"  # "game:<source id>": a game capture takes the window in front

_MODIFIERS = {"ctrl": "<ctrl>", "alt": "<alt>", "shift": "<shift>", "meta": "<cmd>"}
_NAMED = {
    "space": "<space>", "tab": "<tab>", "esc": "<esc>", "return": "<enter>", "enter": "<enter>",
    "ins": "<insert>", "del": "<delete>", "home": "<home>", "end": "<end>",
    "pgup": "<page_up>", "pgdown": "<page_down>", "left": "<left>", "right": "<right>",
    "up": "<up>", "down": "<down>", "pause": "<pause>", "print": "<print_screen>",
    "scrolllock": "<scroll_lock>", "backspace": "<backspace>",
}


AUDIO_KINDS = ("audio_input", "audio_output", "app_audio")


def _no_shelf() -> list[tuple[str, str]]:
    return []


# "garden:<id>" / "path:<id>" actions, set by the window's GardenControl (app/gardens_menu.py).
shelf_actions = _no_shelf


def sections(collection: SceneCollection,
             owners: dict[str, str] | None = None) -> list[tuple[str, list[tuple[str, str]]]]:
    """Everything a hotkey can do, grouped: (title, [(action id, label)]). owners: see plugin_hooks.hotkey_actions."""
    groups: list[tuple[str, list[tuple[str, str]]]] = [
        ("Going live", [(TOGGLE_STREAM, "Go live / End stream"), (TOGGLE_RECORD, "Start / Stop recording"),
                        (PAUSE_RECORD, "Pause / Resume recording"), (CHAPTER_MARK, "Add a chapter mark")]),
        ("Clips and screenshots", [(SAVE_REPLAY, "Save a clip"), (TOGGLE_CLIPS, "Keep clips ready on / off"),
                                   (SCREENSHOT, "Take a screenshot")]),
    ]
    # (A vertical twin is already named "... (vertical)": not "(vertical) (vertical)", Dew row 159.)
    blooms = [(SCENE_PREFIX + scene.id, scene.name if scene.name.lower().endswith(f"({canvas.id})")
               else f"{scene.name} ({canvas.id})")
              for canvas in collection.canvases for scene in collection.scenes_for(canvas.id)]
    groups.append(("Show a bloom", blooms))
    sounds = [(MUTE_ALL, "Mute everything / unmute")]
    from sprigcast.app.audio_page import has_sound

    for source in collection.sources:
        # Every sound the mixer hears, browser pages and videos too: a Watch Party Browser's VOD-safe key was
        # missing here, so Save in Hotkeys dropped it (Dew 2026-12-08, 0.6 build 2)
        if has_sound(source):
            sounds += [(f"{SOUND_PREFIX}{source.id}:toggle", f"{source.name}: mute / unmute"),
                       (f"{SOUND_PREFIX}{source.id}:mute", f"{source.name}: mute"),
                       (f"{SOUND_PREFIX}{source.id}:unmute", f"{source.name}: unmute"),
                       # VOD-safe places (Settings > Stream > Sound) hear it or not: YouTube loses the show's music
                       # while Twitch keeps it (user 2026-12-08, Game Awards)
                       (f"{SOUND_PREFIX}{source.id}:vod", f"{source.name}: VOD-safe on / off")]
    groups.append(("Sound", sounds))
    looks = []
    for part in collection.parts():
        if part.states:
            looks.append((f"{STATE_PREFIX}{part.id}:", f"{part.name}: as built"))
        for state in part.states:
            looks.append((f"{STATE_PREFIX}{part.id}:{state.name}", f"{part.name}: {state.name}"))
    groups.append(("Sprig looks", looks))
    # (user 2026-12-19 "setup hotkey for audio so they can use it to play and pause") sound files apart from videos,
    # each with Play and Pause of its own as well as Play / Pause
    from sprigcast import playlist
    from sprigcast.sources.media import is_sound_file

    videos, sounds = [], []
    for source in collection.sources:
        if source.kind == "media":
            sound = is_sound_file(str(source.settings.get("path", "") or "")) or source.settings.get("only") == "sound"
            jobs = [("toggle", "play / pause"), ("play", "play"), ("pause", "pause"), ("restart", "start over"),
                    ("stop", "stop")]
            if sound and playlist.is_playlist(source.settings):  # a playlist's Next and Previous too
                jobs += [("next", "next"), ("previous", "previous")]
            for what, label in jobs:
                (sounds if sound else videos).append((f"{MEDIA_PREFIX}{source.id}:{what}", f"{source.name}: {label}"))
    groups.append(("Sound files", sounds))
    groups.append(("Videos", videos))
    games = [(f"{GAME_PREFIX}{source.id}", f"{source.name}: capture the window in front")
             for source in collection.sources if source.kind == "game_capture"
             and source.settings.get("mode") == "hotkey"]
    groups.append(("Game capture", games))
    from sprigcast.app.stand_by_menu import can_stand_by

    groups.append(("Stand By", [(f"{STAND_BY_PREFIX}{source.id}", f"{source.name}: Stand By on / off")
                                for source in collection.sources if can_stand_by(source)]))
    from sprigcast import plugin_hooks

    from sprigcast import key_lights

    groups.append(("Lights", key_lights.hotkey_actions()))  # none (no group) until a light is added
    groups.append(("Plugins", plugin_hooks.hotkey_actions(collection, owners)))
    groups.append(("Gardens and paths", shelf_actions()))
    groups.append(("SprigCast", [(TOGGLE_MODE, "Switch Build / Live"), (AWAY_TOGGLE, "Away / Back")]))
    return [(title, items) for title, items in groups if items]


def _AnyKeys(keyboard):
    """pynput's GlobalHotKeys, also hearing pressed-for-you keys: pynput 1.8 skips "injected" presses, so a Stream
    Deck Hotkey button or a macro tool's key combo never reached SprigCast (Dew 2026-12-08)."""

    class AnyKeys(keyboard.GlobalHotKeys):
        def _on_press(self, key, injected=False):
            for hotkey in self._hotkeys:
                hotkey.press(self.canonical(key))

        def _on_release(self, key, injected=False):
            for hotkey in self._hotkeys:
                hotkey.release(self.canonical(key))

    return AnyKeys


def actions(collection: SceneCollection) -> list[tuple[str, str]]:
    """(action id, label) for everything a hotkey can do."""
    return [item for _title, items in sections(collection) for item in items]


# Keys Windows or every app already uses: a hotkey there would fire each time you copy, paste or switch apps.
TAKEN = {
    "alt+tab": "Windows uses it to switch apps", "alt+f4": "Windows uses it to close apps",
    "ctrl+alt+del": "Windows keeps it for itself", "ctrl+shift+esc": "Windows uses it for Task Manager",
    "ctrl+esc": "Windows uses it for Start", "alt+esc": "Windows uses it to switch apps",
    "ctrl+c": "every app uses it to copy", "ctrl+v": "every app uses it to paste",
    "ctrl+x": "every app uses it to cut", "ctrl+z": "every app uses it to undo", "ctrl+y": "every app uses it to redo",
    "ctrl+a": "every app uses it to select all", "ctrl+s": "every app uses it to save",
    "ctrl+f": "every app uses it to find", "ctrl+w": "apps use it to close a tab", "ctrl+t": "browsers use it",
    "ctrl+tab": "apps use it to switch tabs", "ctrl+p": "every app uses it to print", "f1": "apps use it for help",
}


# The same on a Mac, where Qt's "Ctrl" is the Command key, and on a Linux desktop.
TAKEN_MAC = {
    "ctrl+tab": "macOS uses it to switch apps", "ctrl+space": "macOS uses it for Spotlight",
    "ctrl+q": "every app uses it to quit", "ctrl+h": "macOS uses it to hide apps",
    "ctrl+m": "macOS uses it to minimize", "ctrl+c": "every app uses it to copy",
    "ctrl+v": "every app uses it to paste", "ctrl+x": "every app uses it to cut", "ctrl+z": "every app uses it to undo",
    "ctrl+a": "every app uses it to select all", "ctrl+s": "every app uses it to save",
    "ctrl+f": "every app uses it to find", "ctrl+w": "apps use it to close a window", "ctrl+t": "browsers use it",
    "ctrl+p": "every app uses it to print", "ctrl+alt+esc": "macOS uses it to force apps to quit",
}
TAKEN_LINUX = {
    "alt+tab": "your desktop uses it to switch apps", "alt+f4": "your desktop uses it to close apps",
    "ctrl+alt+del": "your desktop keeps it for itself", "ctrl+alt+t": "your desktop uses it to open a terminal",
    **{key: why for key, why in TAKEN.items() if why.startswith(("every app", "apps", "browsers"))},
}


def taken_by(combo: str) -> str:
    """Why this key is already the system's or every app's ("" when it's free). On Windows any Windows-key combo
    is."""
    low = combo.replace(" ", "").lower()
    if sys.platform == "darwin":
        return TAKEN_MAC.get(low, "")
    if sys.platform.startswith("linux"):
        return TAKEN_LINUX.get(low, "")
    if low.startswith("meta+") or "+meta+" in low:
        return "Windows keeps Windows-key combos for itself"
    return TAKEN.get(low, "")


def native_grabber(bindings, names: dict[str, str] | None = None):
    """A Mac's or Linux's own global hotkeys for {combo: (on_press, on_release or None)} (app/hotkeys_mac.py,
    app/hotkeys_x11.py, and under Wayland the desktop's shortcuts portal, app/hotkeys_portal.py), or None where
    there are none (Windows uses pynput). `names` are the words the desktop shows beside each combo (Wayland).
    Raises when the system turns them down."""
    if sys.platform == "darwin":
        from sprigcast.app.hotkeys_mac import Grabber

        return Grabber(bindings)
    if sys.platform.startswith("linux"):
        from sprigcast.app import hotkeys_x11

        if hotkeys_x11.supported():
            return hotkeys_x11.Grabber(bindings)
        from sprigcast.sources import wayland_screen

        if wayland_screen.session():
            from sprigcast.app import hotkeys_portal

            return hotkeys_portal.Grabber(bindings, names)
    return None


def heard_everywhere() -> bool:
    """Whether hotkeys reach SprigCast while a game or another app is in front on this desktop. Not under Wayland
    without the desktop's Global Shortcuts portal (GNOME 46 on Ubuntu 24.04, for one): there they work only while
    SprigCast is focused, and the Hotkeys window says so."""
    if not sys.platform.startswith("linux"):
        return True
    from sprigcast.app import hotkeys_x11

    if hotkeys_x11.supported():
        return True
    from sprigcast.sources import wayland_screen

    if not wayland_screen.session():
        return False
    from sprigcast.app import hotkeys_portal

    return hotkeys_portal.available()


def to_pynput(combo: str) -> str | None:
    """Qt's "Ctrl+Alt+F5" as pynput's "<ctrl>+<alt>+<f5>". None if a key can't be expressed."""
    if not combo:
        return None
    parts = [p for p in combo.replace(" ", "").split("+") if p] if combo != "+" else ["+"]
    if combo.endswith("++"):
        parts.append("+")
    out = []
    for part in parts:
        low = part.lower()
        if low in _MODIFIERS:
            out.append(_MODIFIERS[low])
        elif low in _NAMED:
            out.append(_NAMED[low])
        elif low.startswith("f") and low[1:].isdigit() and 1 <= int(low[1:]) <= 24:
            out.append(f"<{low}>")
        elif len(part) == 1:
            out.append(low)
        else:
            return None
    if not out or all(p in _MODIFIERS.values() for p in out):
        return None  # modifiers alone are not a hotkey
    return "+".join(out)


class Hotkeys(QObject):
    """Turns the collection's hotkeys into `triggered(action)` signals on the UI thread."""

    triggered = Signal(str)
    pressed = Signal(str, str)  # (action, "global" or "window"): what the window acts on and logs (row 199)
    _again = Signal(object)  # keys that waited for a listener that couldn't be made: apply them on the UI thread

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.window = window
        self.mode = "off"  # "global", "window" (fallback) or "off"
        self._listener = None
        self._shortcuts: list[QShortcut] = []
        self._last_fired = ("", "", 0.0)
        self._making: threading.Thread | None = None  # Windows: an empty listener being made off the window's thread
        self._pending: dict[str, str] | None = None  # keys that came while it was being made
        self._clashes: frozenset = frozenset()  # combos set for more than one key, as last logged
        self._again.connect(self.apply)

    def _log_clashes(self, hotkeys: dict[str, str], bindings: dict[str, str]) -> None:
        """One line when the combos set twice change, naming the key that fires and the ones that don't (no names:
        keys are plugin and sprig ids)."""
        found = clashes(hotkeys)
        now = frozenset(found)
        if now == self._clashes:
            return
        self._clashes = now
        for combo, actions in found.items():
            fires = bindings.get(combo)
            quiet = ", ".join(a for a in actions if a != fires)
            log.warning("hotkeys: %s is set for %d keys; only %s fires, not %s", combo, len(actions), fires, quiet)

    def apply(self, hotkeys: dict[str, str]) -> None:
        bindings = {combo: action for action, combo in hotkeys.items() if combo}
        self._log_clashes(hotkeys, bindings)
        # Windows: a garden with no hotkeys keeps the listener too, with nothing to listen for, so the next garden
        # with some doesn't make a new one on the window's thread (Dew, build 13: 409-812 ms on Test Garden -> Main).
        if sys.platform == "win32":
            if self._swap(bindings):
                return
            if self._making is not None:  # one is being made: it takes these when ready
                self._pending = bindings
                return
            if not bindings and self._listener is None:
                # The first garden has no hotkeys (Dew, build 14: Test Garden after a restart, then Main held 822 ms):
                # make the empty listener now, off the window's thread, so the next garden's keys only swap in.
                self.stop()
                self._make_empty()
                return
        self.stop()
        if not bindings:
            return
        if sys.platform != "win32":
            self._apply_native(bindings)
            return
        try:
            from pynput import keyboard

            mapping = {}
            for combo, action in bindings.items():
                key = to_pynput(combo)
                if key is None:
                    log.warning("hotkey %r for %s can't be used globally", combo, action)
                    continue
                # pynput calls these on its own thread; emitting a signal hands them to the UI thread.
                mapping[key] = lambda a=action: self._fire(a, "global")
            self._listener = _AnyKeys(keyboard)(mapping)
            self._listener.daemon = True
            self._listener.start()
            self.mode = "global"
        except Exception as exc:  # pynput missing or not supported here: fall back to in-app shortcuts
            log.info("global hotkeys unavailable (%s); using window shortcuts", exc)
            self._listener = None
            self._window_shortcuts(bindings)
            self.mode = "window"

    def _make_empty(self) -> None:
        def make() -> None:
            listener = None
            try:
                from pynput import keyboard

                listener = _AnyKeys(keyboard)({})
                listener.daemon = True
                listener.start()
            except Exception as exc:  # noqa: BLE001 - pynput missing: the keys that wait go the usual way
                log.info("global hotkeys: the listener couldn't be made ahead (%s)", type(exc).__name__)
                listener = None
            if self._making is not thread:  # stopped meanwhile (SprigCast closing)
                if listener is not None:
                    listener.stop()
                return
            self._listener = listener
            pending, self._pending = self._pending, None
            self._making = None
            if pending and not (listener is not None and self._swap(pending)):
                self._again.emit(pending)

        thread = threading.Thread(target=make, name="hotkeys-listener", daemon=True)
        self._making = thread
        self._pending = None
        thread.start()

    def _swap(self, bindings: dict[str, str]) -> bool:
        """Windows: the running listener takes the new keys in place. A new listener works out the keyboard layout
        on the window's thread (pynput's win32 _generate_layout): 725 ms of a garden switch (PC, 0.6 build 5).
        False when there is none running to hand them to."""
        listener = self._listener
        if listener is None or not hasattr(listener, "_hotkeys") or not listener.is_alive():
            return False
        try:
            from pynput import keyboard

            fresh = []
            for combo, action in bindings.items():
                key = to_pynput(combo)
                if key is None:
                    log.warning("hotkey %r for %s can't be used globally", combo, action)
                    continue
                fresh.append(keyboard.HotKey(keyboard.HotKey.parse(key), lambda a=action: self._fire(a, "global")))
        except Exception:  # noqa: BLE001 - a key pynput can't parse: start afresh the usual way
            return False
        listener._hotkeys = fresh  # one assignment: its thread sees the old list or the new one, never half
        self.mode = "global" if fresh else "off"
        return True

    def _apply_native(self, bindings: dict[str, str]) -> None:
        """A Mac's or Linux's own global hotkeys; any combo they don't take works while SprigCast is focused."""
        try:
            grabber = native_grabber({combo: (lambda a=action: self._fire(a, "global"), None)
                                      for combo, action in bindings.items()},
                                     {combo: f"SprigCast: {action}" for combo, action in bindings.items()})
        except Exception as exc:  # noqa: BLE001 (no X connection, Carbon refused)
            log.info("global hotkeys unavailable (%s); using window shortcuts", exc)
            grabber = None
        self._listener = grabber
        grabbed = set(grabber.grabbed) if grabber is not None else set()
        # The desktop's portal binds after the person answers (Wayland): until then, or if it never does, the same
        # combos work while SprigCast is focused (a bound one is the desktop's, so it doesn't reach the window too).
        window_too = grabber is not None and getattr(grabber, "also_window", False)
        self._window_shortcuts({combo: action for combo, action in bindings.items()
                                if window_too or combo not in grabbed})
        self.mode = "global" if grabbed and len(grabbed) == len(bindings) else "window"
        if grabbed:
            log.info("global hotkeys: %d of %d", len(grabbed), len(bindings))

    def _window_shortcuts(self, bindings: dict[str, str]) -> None:
        for combo, action in bindings.items():
            shortcut = QShortcut(QKeySequence(combo), self.window)
            shortcut.setContext(shortcut.context().ApplicationShortcut)
            shortcut.activated.connect(lambda a=action: self._fire(a, "window"))
            self._shortcuts.append(shortcut)

    def _fire(self, action: str, how: str) -> None:
        """A press (on pynput's or the grabber's thread for a global one): the signals hand it to the UI thread.
        One press heard both ways at once (the desktop's shortcut and the window's) counts once."""
        now = time.monotonic()
        last = self._last_fired
        if last[0] == action and last[1] != how and now - last[2] < 0.15:
            return
        self._last_fired = (action, how, now)
        self.pressed.emit(action, how)
        self.triggered.emit(action)

    def stop(self) -> None:
        self._making = None  # one being made stops itself when it's ready
        self._pending = None
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
        for shortcut in self._shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._shortcuts = []
        self.mode = "off"


def clashes(hotkeys: dict[str, str]) -> dict[str, list[str]]:
    """{combo: its keys} for every combo set for more than one key. The listener takes one key per combo, so only the
    last one in the file fires (Dew, build 16: a linked vertical sprig's Freeze key and the one lent to its partner
    had one combo, and the old one won)."""
    by_combo: dict[str, list[str]] = {}
    for action, combo in hotkeys.items():
        if combo:
            by_combo.setdefault(combo, []).append(action)
    return {combo: actions for combo, actions in by_combo.items() if len(actions) > 1}


class PushKey:
    """The push-to-talk key: calls on_change(True) when the whole combo is down and on_change(False) once any of it
    is let go. It only says when; the mixer opens and closes the mic per block (with "Let go after").

    Heard globally with pynput, so it works while a game has focus. Without pynput there is no push to talk:
    `mode` says "off" and the mic stays as it is."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.mode = "off"
        self.combo = ""
        self._listener = None
        self._down = False

    def apply(self, combo: str, active: bool = True) -> None:
        if combo == self.combo and active == (self._listener is not None):
            return
        self.stop()
        self.combo = combo
        key = to_pynput(combo) if active else None
        if key is None:
            return
        if sys.platform != "win32":
            self._apply_native(combo)
            return
        try:
            from pynput import keyboard

            wanted = set(keyboard.HotKey.parse(key))
            held: set = set()

            def changed() -> None:
                down = wanted <= held
                if down != self._down:
                    self._down = down
                    self.on_change(down)

            def press(k) -> None:
                held.add(listener.canonical(k))
                changed()

            def release(k) -> None:
                held.discard(listener.canonical(k))
                changed()

            listener = keyboard.Listener(on_press=press, on_release=release)
            listener.daemon = True
            listener.start()
            self._listener = listener
            self.mode = "global"
        except Exception as exc:  # pynput missing or not supported here
            log.info("push to talk unavailable (%s)", exc)
            self._listener = None
            self.mode = "off"

    def _apply_native(self, combo: str) -> None:
        """A Mac's or Linux's own hotkeys say when the combo goes down and when it's let go."""

        def held(down: bool) -> None:
            if down != self._down:
                self._down = down
                self.on_change(down)

        try:
            grabber = native_grabber({combo: (lambda: held(True), lambda: held(False))}, {combo: "SprigCast: push to talk"})
        except Exception as exc:  # noqa: BLE001
            log.info("push to talk unavailable (%s)", exc)
            grabber = None
        if grabber is None or not grabber.grabbed:
            if grabber is not None:
                grabber.stop()
            return
        self._listener = grabber
        self.mode = "global"

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
        if self._down:  # a key held as it stops counts as let go
            self._down = False
            self.on_change(False)
        self.mode = "off"
        self.combo = ""
