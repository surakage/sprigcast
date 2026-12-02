"""Each system's own fonts, close to one another in look (user 2026-12-02: Windows, Mac and Linux each use fonts
of their own that are similar). Only names a stock install has: asking a Mac for a Windows font made Qt search
every font it has and log "Populating font family aliases" (Dew row 173).

SprigCast's own font, Nunito, ships with it and stays first everywhere; these are what comes after it, and what
plugins and pages that draw plain text use.
"""

from __future__ import annotations

import sys


def _pick(windows: list[str], mac: list[str], linux: list[str], platform: str | None = None) -> list[str]:
    platform = platform or sys.platform
    if platform == "win32":
        return list(windows)
    if platform == "darwin":
        return list(mac)
    return list(linux)


def sans(platform: str | None = None) -> list[str]:
    """The system's interface font: Segoe UI, Helvetica Neue, Noto Sans (DejaVu Sans where Noto isn't)."""
    return _pick(["Segoe UI Variable Display", "Segoe UI"], ["Helvetica Neue"], ["Noto Sans", "DejaVu Sans"],
                 platform)


def mono(platform: str | None = None) -> str:
    """A fixed-width font: Consolas, Menlo, DejaVu Sans Mono."""
    return _pick(["Consolas"], ["Menlo"], ["DejaVu Sans Mono"], platform)[0]


def symbols(platform: str | None = None) -> list[str]:
    """Where symbols and emoji are found before Qt's slow generic fallback."""
    return _pick(["Segoe UI Symbol", "Segoe UI Emoji"], ["Apple Symbols", "Apple Color Emoji"],
                 ["Noto Sans Symbols2", "Noto Color Emoji"], platform)


def choices(platform: str | None = None) -> tuple[str, ...]:
    """The short font list a plugin's Font box offers (typed names still work): what a stock install has."""
    return tuple(_pick(
        ["Arial", "Bahnschrift", "Calibri", "Cascadia Code", "Comic Sans MS", "Consolas", "Georgia", "Impact",
         "Segoe Print", "Segoe UI", "Tahoma", "Times New Roman", "Trebuchet MS", "Verdana"],
        ["Arial", "Avenir Next", "Chalkboard SE", "Futura", "Georgia", "Gill Sans", "Helvetica Neue", "Impact",
         "Menlo", "Optima", "Tahoma", "Times New Roman", "Trebuchet MS", "Verdana"],
        ["DejaVu Sans", "DejaVu Sans Mono", "DejaVu Serif", "Liberation Mono", "Liberation Sans",
         "Liberation Serif", "Noto Sans", "Noto Serif", "Ubuntu"],
        platform))
