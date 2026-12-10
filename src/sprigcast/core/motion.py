"""Plug-in motion (Settings → General, and Optimize on an older PC): Smooth, or Light.

Light: plug-ins that move (Emote wall, Ticker, Critter Catch, Now playing, Audio visualizer) draw fewer new
pictures a second. Each new picture is a plug-in's drawing in Python plus a copy to the graphics card, so on a
weak PC (the E2-7110 tester, 4 GB) every one saved is time the window and the stream get back. Cards that only
change when something happens (timers, goals, alerts) are the same either way: they draw only on a change.
"""
from __future__ import annotations

SETTING = "general/plugin_motion"  # QSettings: "smooth" or "light"
PICKS = {"smooth": "Smooth", "light": "Light"}
LIGHT_FPS = 20  # moving pictures at most this many a second when Light (scrolling words: LIGHT_SCROLL_FPS)
LIGHT_SCROLL_FPS = 30  # a ticker's words judder below this
_light = [False]


def light() -> bool:
    return _light[0]


def set_light(on: bool) -> None:
    _light[0] = bool(on)


def fps(smooth: float, light_fps: float = LIGHT_FPS) -> float:
    """How many new pictures a second a moving plug-in draws: smooth, or at most light_fps when Light."""
    return min(smooth, light_fps) if _light[0] else smooth


def chosen(settings=None) -> str:
    """The saved pick (QSettings), "smooth" when none."""
    if settings is None:
        from PySide6.QtCore import QSettings

        settings = QSettings()
    value = str(settings.value(SETTING, "smooth") or "smooth")
    return value if value in PICKS else "smooth"


def load(settings=None) -> None:
    """At start and after Settings or Optimize change it."""
    set_light(chosen(settings) == "light")


def save(value: str) -> None:
    """Keep the pick (QSettings) and use it now."""
    from PySide6.QtCore import QSettings

    settings = QSettings()
    settings.setValue(SETTING, value if value in PICKS else "smooth")
    load(settings)
