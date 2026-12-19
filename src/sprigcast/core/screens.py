"""When the computer's screens last turned off or on (Windows: its screen-off after a few idle minutes).

The owner's PC (build 19, Dew + Oak, 2026-12-18): 8 of 9 "graphics card stalled" lines of ~750 ms, and the window
holds with them, came 3.5 s after Windows woke the monitors (Kernel-Power 566). Those are the screens waking, not
SprigCast or the card being busy: lines that judge a stall ask changed_within() and say so.

Windows: a power-setting notice (GUID_CONSOLE_DISPLAY_STATE) on the main window, read by a native event filter. Mac
and Linux: nothing yet (changed_within() is always False).
"""

from __future__ import annotations

import logging
import sys
import time

log = logging.getLogger(__name__)

NEAR_S = 6.0  # a stall this close to the screens turning on or off is that (owner's PC: 3.5 s before Windows' event)
changed_at = -1e9  # time.monotonic() of the last change seen ("-1e9": none yet)
state = ""  # "off", "on" or "dimmed" after the first notice
_filter = None
_seen_first = False

WM_POWERBROADCAST = 0x0218
PBT_POWERSETTINGCHANGE = 0x8013
STATES = {0: "off", 1: "on", 2: "dimmed"}
# GUID_CONSOLE_DISPLAY_STATE {6FE69556-704A-47A0-8F24-C28D936FDA47}
_GUID = (0x6FE69556, 0x704A, 0x47A0, bytes((0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47)))


def changed_within(seconds: float, now: float | None = None) -> bool:
    """The screens turned off, on or dimmed in the last `seconds` (or are due to have, a moment ago)."""
    return (time.monotonic() if now is None else now) - changed_at <= seconds


def waking_words() -> str:
    """How a line names it: "the screens were waking (Windows)"."""
    return "the screens were turning on or off" + (" (Windows)" if sys.platform == "win32" else "")


def heard(value: int, now: float | None = None) -> None:
    """One notice: Windows sends the state as it is right after registering, which is no change."""
    global changed_at, state, _seen_first
    new = STATES.get(int(value), str(value))
    if not _seen_first:
        _seen_first, state = True, new
        return
    if new == state:
        return
    state = new
    changed_at = time.monotonic() if now is None else now
    log.info("screens: %s (Windows)", "turned off" if new == "off" else "dimmed" if new == "dimmed" else "turned on")


def install(hwnd: int) -> bool:
    """Ask Windows to tell the window `hwnd` when the screens turn off or on. False when it can't (other systems)."""
    global _filter
    if sys.platform != "win32" or _filter is not None:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        class SETTING(ctypes.Structure):  # POWERBROADCAST_SETTING with one DWORD of data
            _fields_ = [("PowerSetting", GUID), ("DataLength", wintypes.DWORD), ("Data", wintypes.DWORD)]

        guid = GUID(_GUID[0], _GUID[1], _GUID[2], (ctypes.c_ubyte * 8)(*_GUID[3]))
        user32 = ctypes.windll.user32
        user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
        user32.RegisterPowerSettingNotification.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.DWORD]
        if not user32.RegisterPowerSettingNotification(wintypes.HANDLE(hwnd), ctypes.byref(guid), 0):
            log.info("screens: Windows won't say when the screens turn off or on")
            return False

        from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

        class Filter(QAbstractNativeEventFilter):
            def nativeEventFilter(self, event_type, message):  # noqa: N802 (Qt naming)
                try:
                    if bytes(event_type) == b"windows_generic_MSG":
                        msg = wintypes.MSG.from_address(int(message))
                        if msg.message == WM_POWERBROADCAST and msg.wParam == PBT_POWERSETTINGCHANGE and msg.lParam:
                            setting = SETTING.from_address(int(msg.lParam))
                            if bytes(setting.PowerSetting) == bytes(guid):
                                heard(setting.Data)
                except Exception:  # noqa: BLE001 (a diagnostic: never in the way of the window)
                    pass
                return False, 0

        _filter = Filter()
        QCoreApplication.instance().installNativeEventFilter(_filter)
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("screens: can't watch the screens turning off or on (%s)", exc)
        return False
