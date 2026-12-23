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


_installed: tuple[str, ...] | None = None


def installed() -> tuple[str, ...]:
    """Every font family installed on this computer, A-Z (user 2026-12-22 "add all the fonts available to windows
    mac and linux in the list"). Asked of Qt once a run, when a Font list first opens (Qt keeps the font list it
    read at start, so this costs a few milliseconds). Hidden ones are left out: Windows' sideways "@" twins of East
    Asian fonts, a Mac's private "." system fonts, and families Qt only lists for symbols."""
    global _installed
    if _installed is None:
        try:
            from PySide6.QtGui import QFontDatabase

            names = {str(f).strip() for f in QFontDatabase.families()}
            names = {n for n in names if n and not n.startswith(("@", ".")) and not QFontDatabase.isPrivateFamily(n)}
            _installed = tuple(sorted(names, key=str.lower))
        except Exception:  # noqa: BLE001 (no Qt yet: the short list only)
            return ()
    return _installed
