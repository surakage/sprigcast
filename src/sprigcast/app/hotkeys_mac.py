"""Global hotkeys on a Mac: Carbon's RegisterEventHotKey, the way Mac apps have long had keys that work while
another app is in front. Unlike watching every key press (pynput, an event tap), it needs no Input Monitoring or
Accessibility permission, and macOS hands SprigCast only its own combos.

Qt on a Mac calls the Command key "Ctrl" and the Control key "Meta", so a combo saved as "Ctrl+Shift+1" is
Command-Shift-1 here. Keys are by position on the keyboard (Apple's kVK_ANSI codes), as macOS registers them.
The press and let-go come on the main thread, from the app's own run loop.
"""

from __future__ import annotations

import ctypes
import logging
from typing import Callable

from sprigcast.app.hotkeys_x11 import split

log = logging.getLogger(__name__)

CARBON = "/System/Library/Frameworks/Carbon.framework/Carbon"
CMD, SHIFT, OPTION, CONTROL = 0x100, 0x200, 0x800, 0x1000
MODIFIERS = {"ctrl": CMD, "shift": SHIFT, "alt": OPTION, "meta": CONTROL}  # Qt's names on a Mac
KEYS = {  # Apple's virtual key codes (Events.h, kVK_*)
    "a": 0x00, "s": 0x01, "d": 0x02, "f": 0x03, "h": 0x04, "g": 0x05, "z": 0x06, "x": 0x07, "c": 0x08, "v": 0x09,
    "b": 0x0B, "q": 0x0C, "w": 0x0D, "e": 0x0E, "r": 0x0F, "y": 0x10, "t": 0x11, "1": 0x12, "2": 0x13, "3": 0x14,
    "4": 0x15, "6": 0x16, "5": 0x17, "=": 0x18, "9": 0x19, "7": 0x1A, "-": 0x1B, "8": 0x1C, "0": 0x1D, "]": 0x1E,
    "o": 0x1F, "u": 0x20, "[": 0x21, "i": 0x22, "p": 0x23, "return": 0x24, "enter": 0x24, "l": 0x25, "j": 0x26,
    "'": 0x27, "k": 0x28, ";": 0x29, "\\": 0x2A, ",": 0x2B, "/": 0x2C, "n": 0x2D, "m": 0x2E, ".": 0x2F,
    "tab": 0x30, "space": 0x31, "`": 0x32, "backspace": 0x33, "esc": 0x35,
    "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76, "f5": 0x60, "f6": 0x61, "f7": 0x62, "f8": 0x64, "f9": 0x65,
    "f10": 0x6D, "f11": 0x67, "f12": 0x6F, "f13": 0x69, "f14": 0x6B, "f15": 0x71, "f16": 0x6A, "f17": 0x40,
    "f18": 0x4F, "f19": 0x50, "f20": 0x5A, "ins": 0x72, "home": 0x73, "pgup": 0x74, "del": 0x75, "end": 0x77,
    "pgdown": 0x79, "left": 0x7B, "right": 0x7C, "down": 0x7D, "up": 0x7E,
}
SIGNATURE = int.from_bytes(b"SPRG", "big")
KEYBOARD_CLASS = int.from_bytes(b"keyb", "big")
PRESSED, RELEASED = 5, 6  # kEventHotKeyPressed, kEventHotKeyReleased
DIRECT_OBJECT = int.from_bytes(b"----", "big")  # kEventParamDirectObject
HOT_KEY_ID = int.from_bytes(b"hkid", "big")  # typeEventHotKeyID


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _EventType(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


def combo_code(combo: str) -> tuple[int, int] | None:
    """(key code, Carbon modifiers) for Qt's combo, or None when it has no key this can register."""
    parts = split(combo)
    if parts is None:
        return None
    code = KEYS.get(parts[1].lower())
    if code is None:
        return None
    mods = 0
    for mod in parts[0]:
        mods |= MODIFIERS[mod]
    return code, mods


class Grabber:
    """Registers `bindings` ({combo: (on_press, on_release or None)}) until stop()."""

    def __init__(self, bindings: dict[str, tuple[Callable[[], None], Callable[[], None] | None]]):
        carbon = ctypes.CDLL(CARBON)
        self._carbon = carbon
        carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
        carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _HotKeyID, ctypes.c_void_p,
                                               ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        carbon.RegisterEventHotKey.restype = ctypes.c_int32
        carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
        carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, _HANDLER, ctypes.c_ulong,
                                               ctypes.POINTER(_EventType), ctypes.c_void_p,
                                               ctypes.POINTER(ctypes.c_void_p)]
        carbon.InstallEventHandler.restype = ctypes.c_int32
        carbon.RemoveEventHandler.argtypes = [ctypes.c_void_p]
        carbon.GetEventKind.argtypes = [ctypes.c_void_p]
        carbon.GetEventKind.restype = ctypes.c_uint32
        carbon.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                             ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
        carbon.GetEventParameter.restype = ctypes.c_int32
        target = carbon.GetApplicationEventTarget()
        self._calls: dict[int, tuple[Callable[[], None], Callable[[], None] | None]] = {}
        self._refs: list[ctypes.c_void_p] = []
        self.grabbed: list[str] = []
        self._handler = _HANDLER(self._event)  # kept: Carbon calls it for as long as it's installed
        kinds = (_EventType * 2)(_EventType(KEYBOARD_CLASS, PRESSED), _EventType(KEYBOARD_CLASS, RELEASED))
        self._installed = ctypes.c_void_p()
        status = carbon.InstallEventHandler(target, self._handler, 2, kinds, None, ctypes.byref(self._installed))
        if status != 0:
            raise OSError(f"macOS didn't take SprigCast's hotkey handler ({status})")
        for number, (combo, calls) in enumerate(bindings.items(), start=1):
            code = combo_code(combo)
            if code is None:
                log.info("hotkey %r has no key a Mac can register", combo)
                continue
            ref = ctypes.c_void_p()
            status = carbon.RegisterEventHotKey(code[0], code[1], _HotKeyID(SIGNATURE, number), target, 0,
                                                ctypes.byref(ref))
            if status != 0:
                log.info("hotkey %r is already taken on this Mac (%s); it works while SprigCast is focused",
                         combo, status)
                continue
            self._refs.append(ref)
            self._calls[number] = calls
            self.grabbed.append(combo)

    def _event(self, _call, event, _data) -> int:
        try:
            key = _HotKeyID()
            if self._carbon.GetEventParameter(event, DIRECT_OBJECT, HOT_KEY_ID, None, ctypes.sizeof(key), None,
                                              ctypes.byref(key)) != 0 or key.signature != SIGNATURE:
                return -9874  # eventNotHandledErr: another app part's hotkey
            calls = self._calls.get(key.id)
            if calls is None:
                return -9874
            kind = self._carbon.GetEventKind(event)
            if kind == PRESSED:
                calls[0]()
            elif kind == RELEASED and calls[1] is not None:
                calls[1]()
        except Exception as exc:  # noqa: BLE001 (never let an error out into Carbon)
            log.info("hotkey: %s", exc)
        return 0

    def stop(self) -> None:
        for ref in self._refs:
            self._carbon.UnregisterEventHotKey(ref)
        self._refs = []
        if self._installed:
            self._carbon.RemoveEventHandler(self._installed)
            self._installed = ctypes.c_void_p()
        self._calls = {}
