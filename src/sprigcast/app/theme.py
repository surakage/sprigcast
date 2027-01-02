"""The Slothbloom look, "Night Canopy": calm near-neutral greens, one green accent, pink only for Live.

Uses Qt's Fusion style so it looks the same on every Windows version. Settings › Look picks
the theme (saved in QSettings "general/theme"); the environment variable SPRIGCAST_THEME=system
overrides it.
"""

from __future__ import annotations

import re

import logging
import os
import sys
import threading
import time

from PySide6.QtCore import QEvent, QPointF, QRectF, QSettings, QStandardPaths, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette, QPen, QTransform
from PySide6.QtWidgets import QApplication

from sprigcast.core.lang import tr
from sprigcast.core.pacing import quick_switch_s

log = logging.getLogger(__name__)

# Night Canopy: near-neutral deep greens, hairline edges, one green accent for actions and
# selection, and pink kept for the things that matter on stream: Live and Recording.
BG = "#0a0e0c"  # window background (deeper than the cards on it, so each card stands off it: user 2026-11-28)
CHROME = "#0b0f0d"  # menu bar, toolbars, status bar and wells (meters, text boxes)
PANEL = "#1a241f"  # docks, lists, cards and pop-ups
RAISED = "#26322c"  # buttons, and a card on a card (a sound strip)
RAISED_HOVER = "#2a3730"
PRESSED = "#1b2420"
CARD = "#1d2722"  # a soft card on a pop-up (pop-ups are PANEL)
EDGE = "#2a3630"  # hairline borders
EDGE_STRONG = "#3a4841"  # borders that must read (inputs, pop-up frames)
CARD_EDGE = "#52655b"  # the edge every card on the main window wears, so cards never blend into one
HIGHLIGHT = "#33403a"  # the faint lit top edge on raised things
TEXT = "#e6ede8"
TEXT_BRIGHT = "#f2f7f3"
MUTED = "#a2b0a8"
ACCENT = "#4fd88f"  # actions, focus and selection
ACCENT_HOVER = "#6be3a3"
ACCENT_TEXT = "#07130d"  # text on an ACCENT fill
SELECT_BG = "#214030"  # ACCENT at 13% over PANEL
SELECT_TEXT = "#bff3d6"
SELECT_SOFT = "#214030"  # a tint behind ordinary text (chat mentions); in Light the pale pick, not the deep one
SELECT_EDGE = "#4fd88f"  # the edge a picked choice wears (the accent in dark; a deeper green in light)
LIVE = "#f0477f"  # on air and recording only
LIVE_HOVER = "#f4699a"
LIVE_EDGE = "#c2305f"
# Buttons: one look everywhere, a lighter fill with a visible rounded edge and a faintly lit top, so a
# button always reads as a button on any surface (BG, CHROME, PANEL, CARD or RAISED). See button_style().
BUTTON = "#2e3c35"
BUTTON_HOVER = "#384840"
BUTTON_PRESSED = "#25302b"
BUTTON_EDGE = "#566860"  # about 2.6:1 against PANEL and CARD
BUTTON_EDGE_HOVER = "#6e8479"
BUTTON_TOP = "#64776d"  # the lit top edge
BUTTON_OFF_EDGE = "#3e4c45"  # a disabled button keeps its shape, just quieter
# Titled sections (Settings and other pop-ups): a card that stands off the window, fields that sink into
# it, labels bright enough to read at a glance. Contrast: card 2.0:1 on BG, field edge 3.2:1 on the card,
# labels 9.5:1 on the card.
SECTION = "#202c26"
SECTION_EDGE = "#465850"
FIELD = CHROME
FIELD_EDGE = "#6f867a"
LABEL = "#d2dcd6"
SECTION_TITLE_PX = 15
WARN = "#e6c55a"
# Level bars (0..1 of -60..0 dBFS, following the peak): yellow above -18 dB, pink above -3 dB (about to clip).
LOUD_LEVEL = 0.7
CLIP_LEVEL = 0.95
BAD = "#f2665e"
INFO = "#7fb8ff"

# Settings → Look: text size and a color preset. Both are read once, when SprigCast starts: every style in
# the app is built from the names above as it loads, so a change shows after a restart (Settings says so).
TEXT_SIZE_KEY = "appearance/text_size"
# (user 2026-12-03) Settings → Look → Spacing: the room between and around things, for every layout.
SPACINGS = {"snug": ("Snug", 0.8), "normal": ("Normal", 1.0), "roomy": ("Roomy", 1.2)}
SPACING_KEY = "appearance/spacing"
COLORS_KEY = "appearance/colors"
TEXT_SIZES = {"small": ("Small", 0.9), "normal": ("Normal", 1.0), "large": ("Large", 1.15)}
COLOR_PRESETS = {"default": "Default", "colorblind": "Color-Blind friendly", "contrast": "High contrast"}
# What each preset changes. Color-Blind friendly: blue, yellow and orange-red in place of green, yellow and red
# (told apart with the common kinds of color blindness). High contrast: brighter text and stronger edges.
PRESET_COLORS: dict[str, dict[str, str]] = {
    "default": {},
    "colorblind": {
        "ACCENT": "#56b4e9", "ACCENT_HOVER": "#7cc6ef", "ACCENT_TEXT": "#06121a", "SELECT_BG": "#17303f",
        "SELECT_TEXT": "#c4e4f7", "SELECT_EDGE": "#56b4e9", "WARN": "#f0e442", "BAD": "#e8743b", "INFO": "#c9a7ff",
    },
    "contrast": {
        "BG": "#060908", "TEXT": "#ffffff", "TEXT_BRIGHT": "#ffffff", "MUTED": "#b4c2ba", "EDGE": "#3b4b43",
        "EDGE_STRONG": "#62776c", "SECTION_EDGE": "#62776c", "FIELD_EDGE": "#8da196", "LABEL": "#e3ebe6",
        "BUTTON_EDGE": "#7d9187", "BUTTON_TOP": "#8da196",
    },
}


# Sound type colors (the Sound card's groups, Build's sound strips and Type filter). Fixed, not turned with the
# theme: a theme's accent would land on another type's color (Autumn's amber on Orange, Moonlit's aqua on Teal).
# None is pink (Live's). Each reads at 3:1 or more on every surface in every theme. The color-blind set is told
# apart with red-green and blue-yellow color blindness (tests/test_sound_types.py simulates both).
TYPE_COLOR_SETS: dict[str, dict[str, str]] = {
    "default": {"green": "#4fd88f", "blue": "#7fb8ff", "yellow": "#e6c55a", "violet": "#c79bff",
                "teal": "#5fd0c5", "orange": "#f2a65a", "brown": "#b08968", "gray": "#8b9a92"},
    "colorblind": {"green": "#56b4e9", "blue": "#e69f00", "yellow": "#f0e442", "violet": "#91cba9",
                   "teal": "#dcdcdc", "orange": "#c0826c", "brown": "#9a7a3a", "gray": "#7d8681"},
}
TYPE_COLOR_NAMES: dict[str, dict[str, str]] = {  # what each swatch is called under a preset (its tooltip)
    "default": {"green": "Green", "blue": "Blue", "yellow": "Yellow", "violet": "Violet", "teal": "Teal",
                "orange": "Orange", "brown": "Brown", "gray": "Gray"},
    "colorblind": {"green": "Sky blue", "blue": "Orange", "yellow": "Yellow", "violet": "Mint", "teal": "White",
                   "orange": "Clay", "brown": "Olive", "gray": "Gray"},
}


_TYPE_COLORS: dict[tuple[str, str], dict[str, str]] = {}


def type_colors(preset: str | None = None, theme_name: str | None = None) -> dict[str, str]:
    """Sound type colors for a color preset and a theme (default: the ones this run is drawn with). A light theme
    gets them deeper, hue kept: made for dark cards, they were too pale to read on a near-white one."""
    preset = colors_in_use if preset is None else preset
    theme_name = theme_in_use if theme_name is None else theme_name
    key = (preset, theme_name)
    if key not in _TYPE_COLORS:
        colors = dict(TYPE_COLOR_SETS.get(preset, TYPE_COLOR_SETS["default"]))
        if mode_of(theme_name) == "light":
            surfaces = palette(theme_name, preset)
            # Deep enough on every surface they're drawn on (Light's cream cards and chrome are deeper than
            # its raised buttons now, so no one surface is the deepest for every theme).
            for surface in ("RAISED_HOVER", "PANEL", "CARD", "SECTION", "RAISED", "CHROME"):
                colors = {name: deepened(color, surfaces[surface], 3.2) for name, color in colors.items()}
        _TYPE_COLORS[key] = colors
    return dict(_TYPE_COLORS[key])


def type_color_names(preset: str | None = None) -> dict[str, str]:
    preset = colors_in_use if preset is None else preset
    return dict(TYPE_COLOR_NAMES.get(preset, TYPE_COLOR_NAMES["default"]))


def preset_colors(name: str) -> dict[str, str]:
    """The good / warning / bad colors a preset shows (for its preview in Settings)."""
    base = {"ACCENT": "#4fd88f", "WARN": "#e6c55a", "BAD": "#f2665e"}
    return {**base, **{k: v for k, v in PRESET_COLORS.get(name, {}).items() if k in base}}


def _settings() -> QSettings:
    """SprigCast's settings, also before the app has been given its name (this module loads before that)."""
    from PySide6.QtCore import QCoreApplication

    return QSettings() if QCoreApplication.organizationName() else QSettings("Slothbloom", "SprigCast")


def chosen_colors() -> str:
    try:
        name = str(_settings().value(COLORS_KEY, "default"))
    except Exception:  # noqa: BLE001  (no settings yet)
        return "default"
    return name if name in COLOR_PRESETS else "default"


def chosen_text_size() -> str:
    try:
        name = str(_settings().value(TEXT_SIZE_KEY, "normal"))
    except Exception:  # noqa: BLE001
        return "normal"
    return name if name in TEXT_SIZES else "normal"


def chosen_spacing() -> str:
    try:
        name = str(_settings().value(SPACING_KEY, "normal"))
    except Exception:  # noqa: BLE001
        return "normal"
    return name if name in SPACINGS else "normal"


# Themes: Night Canopy in other colors. Each one keeps every surface, edge and text exactly as bright as Night
# Canopy's (so buttons, sections and labels read just as well) and only turns the hue: `neutral` is the hue and
# the strength of the backgrounds and greys, `accent` the hue of the one action color. Pink stays for Live and
# Recording in all of them, and warning yellow and bad red never move. Like text size and colors, a theme is
# read once, when SprigCast starts.
THEME_KEY = "general/theme"
THEMES = {
    "slothbloom": "Night Canopy",
    "moonlit": "Moonlit Pond",
    "orchid": "Dusk Orchid",
    "autumn": "Autumn Leaf",
    "stone": "River Stone",
    "morning": "Morning Canopy",
    "clearpond": "Clear Pond",
    "spring": "Spring Orchid",
    "meadow": "Golden Meadow",
    "pale": "Pale Stone",
    "system": "System (Windows default)" if sys.platform == "win32" else "System",
}
# The light themes: each its own theme with its own name, drawn pale with dark text. A theme is in one mode only.
# Which list a theme is in (Settings → Look → Light / Dark); the ones not named are dark. Windows' own look is
# pale grey, so "system" is listed with the light ones.
THEME_MODES = {"morning": "light", "clearpond": "light", "spring": "light", "meadow": "light", "pale": "light",
               "system": "light"}
THEME_LOOKS: dict[str, dict[str, tuple[float, float] | None]] = {
    "slothbloom": {"neutral": None, "accent": None},
    "moonlit": {"neutral": (218.0, 1.6), "accent": (190.0, 1.2)},  # deep blue water, an aqua accent
    "orchid": {"neutral": (266.0, 1.5), "accent": (262.0, 1.4)},  # dusk violet, a lavender accent
    "autumn": {"neutral": (26.0, 1.3), "accent": (32.0, 1.5)},  # warm bark, an amber accent
    "stone": {"neutral": (215.0, 0.3), "accent": None},  # near-grey stone, Night Canopy's green accent
    "morning": {"neutral": None, "accent": None},  # pale greens, a deep green accent
    "clearpond": {"neutral": (212.0, 1.4), "accent": (200.0, 1.2)},  # pale blue water, a deep blue accent
    "spring": {"neutral": (270.0, 1.3), "accent": (268.0, 1.3)},  # pale lilac, a violet accent
    "meadow": {"neutral": (40.0, 1.3), "accent": (30.0, 1.5)},  # warm cream, an amber accent
    "pale": {"neutral": (215.0, 0.3), "accent": None},  # quiet pale greys, a deep green accent
}
THEME_ABOUT = {
    "slothbloom": "Deep greens, a green accent",
    "moonlit": "Deep blues, an aqua accent",
    "orchid": "Dusk violets, a lavender accent",
    "autumn": "Warm bark, an amber accent",
    "stone": "Quiet greys, a green accent",
    "morning": "Pale greens, a deep green accent",
    "clearpond": "Pale blues, a deep blue accent",
    "spring": "Pale lilacs, a violet accent",
    "meadow": "Warm creams, an amber accent",
    "pale": "Pale greys, a deep green accent",
}


def _rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def luminance(color: str) -> float:
    """How bright a color looks, 0 .. 1 (WCAG relative luminance)."""
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tint(color: str, look: dict[str, tuple[float, float] | None]) -> str:
    """A Night Canopy color in a theme's hue, exactly as bright as it was. Only Night Canopy's greens turn:
    strong ones (the accent family) to the theme's accent, soft ones (surfaces, edges, text) to its neutral."""
    import colorsys

    if not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
        return color
    r, g, b = _rgb(color)
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    if sat < 0.02 or not 90 <= hue * 360 <= 185:
        return color
    to = look.get("accent" if sat >= 0.25 else "neutral")
    if to is None:
        return color
    new_hue, new_sat = to[0] / 360, min(1.0, sat * to[1])
    want, low, high = luminance(color), 0.0, 1.0
    for _ in range(24):  # the lightness in the new hue that looks as bright as the old color did
        mid = (low + high) / 2
        out = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(new_hue, mid, new_sat))
        if luminance(out) < want:
            low = mid
        else:
            high = mid
    return out


MODES = {"dark": "Dark", "light": "Light||theme"}  # ("||theme": its own word in es/fr, apart from Light = lighter) Appearance's switch: each mode has its own themes, never shared
LIGHT_KEEPS = ("LIVE", "LIVE_HOVER", "LIVE_EDGE",  # Live's pink is the same in every theme and mode
               "V1_KNOB")  # and the slider knob stays pale, as the mockups draw it in Light too


def mode_of(theme_name: str) -> str:
    """ "light" or "dark": the list a theme belongs to."""
    return THEME_MODES.get(theme_name, "dark")


# Light mode's surfaces, by how light each is (its hue stays the theme's): a tinted window, near-white cards on
# it, and edges dark enough to see, so no two neighbours blend into one (user 2026-11-28).
# (user 2026-12-02: "you cannot tell the background from the card": the window a clear step darker than its cards,
# the sunken strips and edges deeper too.)
# (user 2026-12-02, again: "the card and the background blends too well ... darken the background and give the
# card a nicer light shade instead of straight white": panels and pop-ups a soft sage, the cards on them a pale
# mint a clear step lighter, the window darker still; nothing is plain white but a text field.)
# (later: "the white on cream looks weird": the cards a richer cream, not near white, a clear step off the
# background; fields cream too.)
# (later still: "these cards ... are too white" and "the selection should be a shade darker white instead of a shade
# darker cream so it can stand out": cards a deeper cream, and the pills and chips on them a soft off-white.)
# (user 2026-12-03 on the private V1 build: "light version is even worse": the window, cards, rows and chat were
# one mustard cream and ran together.) A calmer cream (less saturation), the window a clear step below the cards,
# the cards' edges and the meters' empty tracks drawn deep enough to see.
LIGHT_SURFACES = {"BG": 0.76, "CHROME": 0.82, "PANEL": 0.885, "CARD": 0.905, "RAISED": 0.965, "RAISED_HOVER": 0.945,
                  "PRESSED": 0.93, "SECTION": 0.925, "FIELD": 0.99, "EDGE": 0.78, "EDGE_STRONG": 0.64,
                  "CARD_EDGE": 0.56, "SECTION_EDGE": 0.66, "FIELD_EDGE": 0.55, "HIGHLIGHT": 1.0, "TRACK": 0.74}


# Light highlight (user 2026-12-02, Version 1 look): a picked segment, tab, menu row or list row was too pale and
# blended into the white. In light these are set by lightness and saturation, each theme's own hue kept (Night
# Canopy: fill #aedcc2, text #0a3d22, edge #4f9e74). Dark is unchanged.
# (user 2026-12-02, later: "the highlights are too bright so you cant see what is selected": deepened again, to
# Night Canopy's fill #8fcfab, edge #3b8660.)
# (user 2026-12-02, place pop-up: "change the background to white and the highlight to a different color that matches
# the light mode and make the text darker and richer to pop with the off white": fields white; a picked segment,
# tab or row the deep green of Light's switches and Go Live, white words; text a deep ink in the theme's own hue.)
LIGHT_PICKED = {"SELECT_BG": (0.27, 0.52), "SELECT_TEXT": (0.975, 0.40), "SELECT_EDGE": (0.20, 0.55),
                "SELECT_SOFT": (0.80, 0.40), "TEXT": (0.11, 0.42), "TEXT_BRIGHT": (0.085, 0.50), "LABEL": (0.14, 0.32)}


# A light theme's surfaces in a colorway of their own rather than its accent's hue, as Dark is a deep green rather
# than black (user 2026-12-02: "does not have to be white but a lighter colorway maybe cream"): (hue, saturation).
LIGHT_SURFACE_HUES = {"morning": (0.118, 0.38)}
LIGHT_OFF_WHITE = ("RAISED", "RAISED_HOVER", "PRESSED", "FIELD")  # a whisper of the colour only: they stand out  # Morning Canopy: warm cream, its greens kept for accents


def in_light(name: str, color: str, theme_name: str | None = None) -> str:
    """A dark theme's color, by name, as the light mode draws it."""
    import colorsys

    if name in LIGHT_KEEPS:
        return color
    if name in LIGHT_PICKED and isinstance(color, str) and len(color) == 7 and color.startswith("#"):
        hue = colorsys.rgb_to_hls(*_rgb(color))[0]
        light, sat = LIGHT_PICKED[name]
        return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, light, sat))
    if name in LIGHT_SURFACES and isinstance(color, str) and len(color) == 7 and color.startswith("#"):
        hue, _light, sat = colorsys.rgb_to_hls(*_rgb(color))
        neutral = (THEME_LOOKS.get(theme_name or theme_in_use) or {}).get("neutral")
        if neutral and sat < 0.12:
            # A near-grey's own hue is a rounding accident: Pale Stone's window took 240 (lavender) while its
            # header took 210 (V1 build 3, PC check). Its theme's hue instead, so every surface is one colourway.
            hue = neutral[0] / 360
        sat = min(1.0, max(sat * 1.6, 0.30))  # tinted enough to read as the theme's colour, never plain white
        if (theme_name or theme_in_use) in LIGHT_SURFACE_HUES:
            hue, sat = LIGHT_SURFACE_HUES[theme_name or theme_in_use]
        if name in LIGHT_OFF_WHITE:
            sat = min(sat, 0.35)
        return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, LIGHT_SURFACES[name], sat))
    return daylight(color)


def daylight(color: str) -> str:
    """A dark theme's color for the light mode: same hue, its lightness turned over (deep surfaces become pale
    ones, pale text becomes dark text), a little less so at the ends so white isn't glaring and text isn't
    pure black."""
    import colorsys

    if not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
        return color
    hue, light, sat = colorsys.rgb_to_hls(*_rgb(color))
    turned = 0.06 + (1.0 - light) * 0.91
    if sat >= 0.25 and 0.3 < light < 0.8:  # accents and marks: deeper, so they read on a pale surface
        turned = min(turned, 0.36)
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, turned, min(1.0, sat * 0.9)))


def chosen_theme() -> str:
    if os.environ.get("SPRIGCAST_THEME", "").lower() == "system":
        return "system"
    try:
        q = _settings()
        # (Linux .ini: "general" can read back as "General" until systems.mend_general_settings() puts it right)
        name = str(q.value(THEME_KEY, q.value("General/theme", "slothbloom")))
    except Exception:  # noqa: BLE001  (no settings yet)
        return "slothbloom"
    return name if name in THEMES else "slothbloom"


_NIGHT_CANOPY: dict[str, str] = {name: value for name, value in list(globals().items())
                                 if name.isupper() and isinstance(value, str) and len(value) == 7
                                 and value.startswith("#")}


def palette(theme_name: str = "slothbloom", preset: str = "default") -> dict[str, str]:
    """Every theme color by name, for a theme and a color preset (what Settings → Look previews, and
    what this run is drawn with)."""
    look = THEME_LOOKS.get(theme_name) or THEME_LOOKS["slothbloom"]
    colors = {**_NIGHT_CANOPY, **PRESET_COLORS.get(preset, {})}
    out = {name: tint(value, look) for name, value in colors.items()}
    if mode_of(theme_name) == "light":
        out = readable_in_light({name: in_light(name, value, theme_name) for name, value in out.items()})
    # (user 2026-12-03 "Switch to gray") every pick, tab, segment, menu row and drop-down choice: a soft gray off
    # the panel, not the green, with the usual bright (Dark) or deep (Light) words and a gray edge.
    out["SELECT_BG"] = _gray_off(out["PANEL"], 0.11, 0.09)
    out["SELECT_EDGE"] = _gray_off(out["PANEL"], 0.30, 0.42)
    out["SELECT_TEXT"] = out["TEXT_BRIGHT"]
    # the tint behind a chat line that mentions you: the same gray in Dark, a paler one in Light
    out["SELECT_SOFT"] = out["SELECT_BG"] if mode_of(theme_name) != "light" else _gray_off(out["PANEL"], 0.11, 0.05)
    if preset == "contrast":  # (Petal, High contrast in Dark and Light) field edges at 4.5:1, a picked row's edge in
        for name in ("FIELD_EDGE", "BUTTON_EDGE"):  # the text colour
            out[name] = reach(out[name], out["PANEL"], 4.5)
        out["SELECT_EDGE"] = out["TEXT_BRIGHT"]
    return _distinct(out)


# Colors that are the same in every theme (white icons on job colors, the off-white pearl buttons and their ink and
# rims): no theme color may equal one, so a new theme painted in place (restyle.py) leaves them alone.
FIXED_COLORS = frozenset({"#ffffff", "#000000", "#f4f3ee", "#26302b", "#fbfaf6", "#dedcd3", "#6f6c63", "#8f8c82",
                          "#d6d4cb", "#dcdad2", "#d98a00"})


def _own(color: str, step: int) -> str:
    """`color` a hair off (its blue `step` levels away, never seen): a name that borrows another's color keeps a
    value of its own, so a new theme painted in place (restyle.py) can tell the two apart."""
    r, g, b = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
    b = b + step if b + step <= 255 else b - step - 1  # (from 255: 254 is the first step, never 255 itself)
    return f"#{r:02x}{g:02x}{b:02x}"


def _distinct(colors: dict[str, str]) -> dict[str, str]:
    """Every name its own value (the first keeps it, a later twin goes a hair off): see _own. Pure white and black
    are left to the fixed colors (white icons on job colors), so no theme color is either."""
    seen: set[str] = set(FIXED_COLORS)
    out = {}
    for name, value in colors.items():
        c = value.lower()
        if len(c) == 7 and c.startswith("#"):
            step = 1
            while c in seen:
                c = _own(value.lower(), step)
                step += 1
            seen.add(c)
        out[name] = c if len(c) == 7 and c.startswith("#") else value
    return out


def _gray_off(color: str, darker_up: float, lighter_down: float) -> str:
    """A near-neutral gray `darker_up` lighter than a dark `color`, or `lighter_down` darker than a light one."""
    import colorsys

    hue, light, sat = colorsys.rgb_to_hls(*_rgb(color))
    if light < 0.5:  # every dark theme's gray the same plain gray as Night Canopy's, so each reads the same
        light = min(1.0, colorsys.rgb_to_hls(*_rgb(_NIGHT_CANOPY["PANEL"]))[1] + darker_up)
        sat = 0.0
    else:
        light = max(0.0, light - lighter_down)
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, light, min(sat, 0.06)))


# Light mode: (what is read, what it is read on, the least contrast). Text reads at 4.5 or better and an edge that
# marks a field at 3 (WCAG's own lines), whatever the theme's hue: yellow and green are far brighter than blue or
# purple at one lightness, so turning the lightness over alone left Morning Canopy's button text at 3.5.
# (User rule 2026-12-02: "text that look faded is darken": Light's soft text is held to 6.5, well past the 4.5
# line, so secondary words never wash into a pale card or window.)
LIGHT_READS = (("MUTED", "RAISED", 6.5), ("MUTED", "BG", 6.5), ("LABEL", "BG", 9.0), ("WARN", "RAISED", 4.5),
               ("BAD", "RAISED", 4.5), ("INFO", "RAISED", 4.5), ("ACCENT", "RAISED", 4.5), ("ACCENT_HOVER", "RAISED", 5.0),
               ("ACCENT_DARK", "RAISED", 4.5), ("SELECT_TEXT", "SELECT_BG", 5.5), ("FIELD_EDGE", "SECTION", 3.0),
               ("FIELD_EDGE", "FIELD", 3.0), ("BUTTON_EDGE", "PANEL", 2.2), ("CARD_EDGE", "PANEL", 1.9),
               ("CARD_EDGE", "BG", 1.5), ("ACCENT", "PANEL", 4.5), ("WARN", "PANEL", 4.5), ("BAD", "PANEL", 4.5),
               ("INFO", "PANEL", 4.5), ("MUTED", "PANEL", 6.5))  # (the panels a deeper cream since 2026-12-02)
LIGHT_ACCENT = 0.48  # the accent's lightness in light mode before LIGHT_READS deepens it: a color, never near black


def deepened(color: str, on: str, least: float) -> str:
    """`color` made darker, hue kept, until it reads on `on` with at least `least` contrast."""
    import colorsys

    hue, light, sat = colorsys.rgb_to_hls(*_rgb(color))
    for _ in range(60):
        if contrast(color, on) >= least or light <= 0.02:
            break
        light = max(0.0, light - 0.01)
        color = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, light, sat))
    return color


def reach(color: str, on: str, least: float) -> str:
    """`color` moved away from `on` (lighter on a dark `on`, darker on a light one), hue kept, until the two read
    apart at `least` contrast (High contrast's lines, bars and edges)."""
    import colorsys

    hue, light, sat = colorsys.rgb_to_hls(*_rgb(color))
    up = luminance(on) < 0.18
    for _ in range(100):
        if contrast(color, on) >= least or not 0.0 < light < 1.0:
            break
        light = min(1.0, light + 0.01) if up else max(0.0, light - 0.01)
        color = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, light, sat))
    return color


_INKS: dict[tuple[str, str, float], str] = {}
# Light reads (user rule 2026-12-02, Version 1 look): in a light theme every fixed color (chat names, sound types,
# leaf kinds, icon tiles, status dots) gets a darker twin of its own hue, deep enough to read on the pale background.
# Dark themes keep the color as it is. Official platform logos are never changed.
INK_TEXT = 4.5  # colored text and icons
INK_DOT = 4.0  # small dots (a sound type's, a folder's)
INK_TILE = 3.2  # a colored tile under a white icon: the tile is deepened until the white reads on it


def ink_on(color: str, on: str, least: float = INK_TEXT) -> str:
    """A fixed color (a leaf kind's, a sound type's, a folder's) as it is drawn on `on` in this run: itself in a
    dark theme; in a light one deep enough to read there, hue kept. Worked out once per pair."""
    if mode_in_use != "light":
        return color
    key = (color, on, least)
    if key not in _INKS:
        _INKS[key] = deepened(color, on, least)
    return _INKS[key]



# Icon style B (Version 1): the Live screen's tools carry the icon pack's colored tile (icons.tile_icon, icon_pack.TILE).
# The same in every theme: icons never change between Dark and Light.
# (user 2026-12-04, colour sheet) Capture tools are teal, information is blue, Edit slate, Add green.
# (user 2026-12-04) each card button its own job colour: Edit yellow, Details blue, Add green, Settings orange.
TOOL_TILES = {"clip": "magenta", "screenshot": "cocoa", "camera": "teal", "edit": "yellow", "add": "green",
              "details": "blue", "chat": "lime", "settings": "orange"}


# An icon-only button that is just its colored tile (the + Add buttons, Version 1): no fill or edge of its own.
BARE_ICON_STYLE = (
    "QPushButton { background: transparent; border: 2px solid transparent; border-radius: 12px; padding: 0;"
    " min-height: 0; min-width: 0; }"
    "QPushButton:hover { background: rgba(128, 128, 128, 46); }"  # (seen on dark and light panes alike)
    "QPushButton:pressed { background: rgba(128, 128, 128, 90); }"
    f"QPushButton:focus {{ border-color: {ACCENT}; }}"
    "QPushButton:disabled { background: transparent; }"
)


def line_button_style(size: int = 28, selector: str = "QPushButton") -> str:
    """(user 2026-12-29 "smaller icons like this turn them into the line art style and remove the buttons") a small
    button that is its line icon alone, in the words' ink: a soft round fill under the mouse, a step darker pressed."""
    return (f"{selector} {{ background: transparent; border: none; border-radius: {size // 2}px; padding: 0;"
            f" color: {TEXT}; min-width: {size}px; max-width: {size}px; min-height: {size}px; max-height: {size}px; }}"
            f"{selector}:hover {{ background: rgba(128, 128, 128, 46); }}"
            f"{selector}:pressed {{ background: rgba(128, 128, 128, 90); }}")


def bare_icon_style(tile: int) -> str:
    """BARE_ICON_STYLE for a fixed tile button of `tile` px plus its 2 px edge: the style's min-width: 0 is applied
    as the button's least size when the style polishes it, after setFixedSize, so a tight Blooms card squeezed the
    pencil to 4 px behind the transition chip (1024 screen, 2026-12-04). Pinning the least size here keeps it whole."""
    return BARE_ICON_STYLE + f"QPushButton {{ min-width: {tile}px; min-height: {tile}px; }}"


EDIT_TILE = 26  # an icon-only Edit, the same size as the icon-only Add


def edit_icon(button, editing: bool = False) -> None:
    """A card's Edit (Blooms, Sound, Destinations: Version 1) as its pencil tile alone, to save room (user
    2026-12-02). While editing the tile stays its own yellow (green means
    add) in a bright ring, held down, and the tooltip says Done; a click ends it as before."""
    from PySide6.QtCore import QSize

    from sprigcast.app import icons
    from sprigcast.core.lang import tr

    if button.property("edit_tip") is None:  # what Edit does, kept from the first call
        button.setProperty("edit_tip", button.toolTip())
        button.setText("")
        button.setFixedSize(EDIT_TILE + 4, EDIT_TILE + 4)
        button.setIconSize(QSize(EDIT_TILE, EDIT_TILE))
    button.setIcon(icons.press_tile_icon("pencil", TOOL_TILES["edit"], EDIT_TILE))
    ring = f"QPushButton {{ border: 2px solid {TEXT_BRIGHT}; border-radius: 10px; }}" if editing else ""
    if button.styleSheet() != bare_icon_style(EDIT_TILE) + ring:
        button.setStyleSheet(bare_icon_style(EDIT_TILE) + ring)
    button.setProperty("editing", editing)
    button.setAccessibleName(tr("Done") if editing else tr("Edit"))
    button.setToolTip(tr("Done") if editing else button.property("edit_tip"))


def readable_in_light(colors: dict[str, str]) -> dict[str, str]:
    """A light palette with every pair in LIGHT_READS readable; the big buttons' text is white on the accent."""
    import colorsys

    out = dict(colors)
    for name in ("ACCENT", "ACCENT_HOVER", "ACCENT_DARK"):
        if name in out:
            hue, _light, sat = colorsys.rgb_to_hls(*_rgb(out[name]))
            out[name] = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(
                hue, LIGHT_ACCENT - (0.04 if name == "ACCENT_HOVER" else 0.0), max(sat, 0.5)))
    for name, on, least in LIGHT_READS:
        if name in out and on in out:
            out[name] = deepened(out[name], out[on], least)
    if "ACCENT_TEXT" in out:
        out["ACCENT_TEXT"] = "#ffffff"
        out["ACCENT"] = deepened(out["ACCENT"], "#ffffff", 4.6)
        out["ACCENT_HOVER"] = deepened(out.get("ACCENT_HOVER", out["ACCENT"]), "#ffffff", 5.2)
    return out


def _themed(name: str, color: str) -> str:
    """A color named further down this file, written in Night Canopy's greens: in the theme this run uses."""
    _NIGHT_CANOPY[name] = color
    out = tint(color, THEME_LOOKS[theme_in_use])
    if mode_in_use != "light":
        return out
    out = in_light(name, out)
    for read, on, least in LIGHT_READS:  # the same floor as the palette's own names
        if read == name and on in globals():
            out = deepened(out, globals()[on], least)
    return out


_chosen = chosen_theme()
theme_in_use = _chosen if _chosen in THEME_LOOKS else "slothbloom"  # the colors this run is drawn with
mode_in_use = mode_of(theme_in_use)
colors_in_use = chosen_colors()  # what this run is drawn with (Settings compares it to what's saved)
text_size_in_use: str | None = None  # set when the theme is first applied
spacing_in_use: str | None = None  # likewise (Appearance → Spacing)
globals().update(palette(theme_in_use, colors_in_use))

# Older names, kept so plugins and older code keep working.
BARK, MOSS, LICHEN, LEAF, BLOOM, INPUT, PETAL, DUSK = BG, PANEL, EDGE_STRONG, ACCENT, LIVE, CHROME, TEXT, MUTED

ON_AIR_STYLE = (
    f"background: {LIVE}; color: #ffffff; font-weight: bold; border: 1px solid {LIVE_EDGE};"
    f" border-top-color: {LIVE_HOVER}; border-radius: 14px;"
)
GO_LIVE_STYLE = (  # Go live waits in calm green; once on air the button turns LIVE pink (ON_AIR_STYLE)
    f"QPushButton {{ background: {ACCENT}; color: {ACCENT_TEXT}; font-weight: bold; border: 1px solid {ACCENT};"
    f" border-radius: 14px; }}"
    f"QPushButton:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}"
    f"QPushButton:disabled {{ background: transparent; color: {MUTED}; border-color: {BUTTON_OFF_EDGE}; }}"
)
def shade(color: str, step: float) -> str:
    """`color` a step lighter (step > 0) or darker (step < 0), hue kept: the stops of a shaded button."""
    import colorsys

    hue, light, sat = colorsys.rgb_to_hls(*_rgb(color))
    light = max(0.0, min(1.0, light + step))
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, light, sat))


def pick_gray() -> str:
    """(user 2026-12-03) the soft gray behind a picked row and selected text: the pick colour itself now."""
    return SELECT_BG


def _pale(color: str) -> bool:
    import colorsys

    return colorsys.rgb_to_hls(*_rgb(color))[1] > 0.72


def raised(color: str, top: float = 0.14, bottom: float = -0.07, shine: float = 0.12) -> str:
    """A shaded fill, lit from above (V1 "Option B" buttons, the mockup's .btn): a thin lit line along the top, then
    lighter fading through the color to a touch darker at the foot. One gradient in the style sheet, no shadow or
    effect: as cheap to draw as a flat fill. A pale color (Light's white buttons) shades down from white instead."""
    # (user 2026-12-04 "do it for the others too that has a glow like the send button for chat or anything else")
    # no lit top or glow on any button: the colour evenly, shading a little darker just inside every edge (as
    # pearl_fill); `top`, `bottom` and `shine` kept for callers, unused
    return lit_fill(color)  # (user 2026-12-24) lit, shaded, on its ledge, as every button


def rim(color: str) -> str:
    """The edge of a raised button: darker than its fill (the mockup's #1b2420 around #2e3c35), so the lit top
    reads as depth. Light's white buttons keep their grey edge."""
    # (user 2026-12-03: "still feels a bit flat") a deeper edge and shading, still one gradient, no shadow
    return shade(color, -0.36) if _pale(color) else shade(color, -0.16)


# Round icon buttons (search, menu, the gears, mute, chat's buttons, every x): the same dark raised disc with a
# near-white icon in Dark and in Light (mockup: "body.light .btn.icon"), in the theme's own hue.
# (user 2026-12-04, V1 build 3: "the dark button in light looks misplaced along with the dark that blends") Dark: a
# step lighter than the cards it sits on, so it stands off them; Light: a raised light disc like Light's other
# buttons, the icon in deep ink.
DISC = tint("#3a4a42", THEME_LOOKS[theme_in_use]) if mode_in_use != "light" else _own(RAISED, 2)
DISC_ICON = "#eef5f0" if mode_in_use != "light" else _own(TEXT_BRIGHT, 3)


def mix(a: str, b: str, share: float) -> str:
    """`a` with `share` of `b` mixed in."""
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(round((x + (y - x) * share) * 255) for x, y in zip(ra, rb))


# (0.8 flat layout, user 12-23 9:19 PM CT "Strengthen them") the shared values of the flat look, one each so a later
# answer is a token change: the pane fill on the BG well, the line between areas and rows (about CARD_EDGE: it must read
# on a dim monitor too, Petal's separation rule), and the tinted bar a section's title sits on.
PANE_FILL = PANEL
PANE_LINE = mix(EDGE_STRONG, CARD_EDGE, 0.55)
# (Petal README, Thyme 12-24) the bar is one step off the pane: lighter in Dark (#222f29 on #1a2520), darker in Light
# (#ebe3d0 on #f6f2e8), where RAISED is lighter than the pane
PANE_TITLE = mix(PANEL, RAISED, 0.6) if luminance(PANEL) < 0.5 else mix(PANEL, PANE_LINE, 0.18)


# The header's round buttons each in a soft colour of their own (user 2026-12-04: "its specific colors so that they
# can be seen but nothing over the top"): a hint of it in the disc and its edge, the icon in it.
# One colour, one job (user 2026-12-04, colour sheet): Find = indigo, Menus = violet, Settings = orange.
HEADER_HUES = {"search": "#5560e8", "menu": "#8a55d6", "settings": "#e8702e", "tour": "#1593a5"}
if colors_in_use == "default":  # (Petal's 3D buttons, 2026-12-29)
    HEADER_HUES = {"search": "#5b69ff", "menu": "#9751e4", "settings": "#ff6e25", "tour": "#1593a5"}
# "Where you are" (the picked side of Live | Build): silver in Dark, charcoal in Light, never a job colour.
PICK_FILL = "#e3ebe6" if mode_in_use != "light" else "#3c4a44"


def _in_theme_hue(color: str, like: str) -> str:
    """`color` with `like`'s hue (its own lightness and saturation): the pick pill in each theme's own tint
    (Petal, themes in the flat look) instead of one grey-green in all ten. A grey `like` leaves it as it is."""
    import colorsys

    try:
        hue, _l, sat = colorsys.rgb_to_hls(*_rgb(like))
        _h, light, own_sat = colorsys.rgb_to_hls(*_rgb(color))
    except (TypeError, ValueError):
        return color
    if sat < 0.04:
        return color
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, light, own_sat))


PICK_FILL = _in_theme_hue(PICK_FILL, PANE_TITLE if isinstance(globals().get("PANE_TITLE"), str) else BG)
PICK_TEXT = "#14201a" if mode_in_use != "light" else "#fffffb"  # (a hair off white: see _own)
# (user 2026-12-24 "along with the accessibility", Petal, user "looks good") High contrast in Dark and Light: the line
# between areas at 3.5:1 on the pane, a section's bar at 1.28:1 (the other preset changes text and edges in palette()).
if colors_in_use == "contrast":
    PANE_LINE = reach(PANE_LINE, PANE_FILL, 3.5)
    PANE_TITLE = reach(PANE_TITLE, PANE_FILL, 1.28)


def pick_fill() -> str:
    """The picked side of a pick-one switch (Live | Build, Both | Horizontal | Vertical): silver in Dark, charcoal in
    Light, one flat fill (Petal 415, user OK: picks stay flat, a ledge always means "press me")."""
    return PICK_FILL


def pick_checked(selector: str) -> str:
    """The picked side's style rule: the same silver look everywhere "where you are" is shown (user 2026-12-04:
    Both | Horizontal | Vertical "get the same live build treatment")."""
    return (f"{selector}:checked {{ background: {pick_fill()}; color: {PICK_TEXT};"
            f" border: 1px solid {shade(PICK_FILL, -0.3)}; font-weight: 800; }}")


# More jobs from the colour sheet (user 2026-12-04, "what about these?"): Gardens = cyan (switch your setup), the
# status pill = Information blue. (Record is the plain grey disc whose dot blinks red while recording.)
JOB_HUES = {"gardens": "#1497b8", "info": "#3d7fd6"}


def bubble(c: str) -> str:
    """A coloured pill's fill (user 2026-12-04: no glow, "shadow ... light just enough to give the button some
    depth"): the colour evenly, a light shade just inside the edge (pearl_fill)."""
    return pearl_fill(c)


def bubble_disc(c: str) -> str:
    """The round coloured buttons (Search, Menu, Settings, Close ...): raised, its light and ledge set in for a circle."""
    return disc_fill(c)


def bubble_rim(c: str) -> str:
    return shade(c, -0.38)


# (user 2026-12-04) Record, Go Live and Pause: one off-white raised bubble in Dark and Light, lit in the middle and
# shading darker toward its edge (the "inner shadow"), so only the icon's colour says what is happening.
PEARL = "#f4f3ee"
PEARL_INK = "#26302b"  # the icons while nothing is happening


def pearl_fill(c: str, glow: float = 1.0, toward: str = "#000000", depth: float = 1.0) -> str:
    """The pearl look on any light fill (user 2026-12-04: "the darker interior edges is good now ... do that for
    other light buttons"): lit in the middle, the colour through the body, then shading darker toward every edge
    from the inside, so the button reads as a clean bubble. On a pill the gradient stretches with the box, so its
    ends and foot darken too. `glow`: how close to white the lit middle gets (lower keeps a coloured button's hue).
    One gradient in the style sheet, no effect: as cheap to draw as a flat fill."""
    # (user 2026-12-04 "the glow inside the button is too strong remove the glow and leave the shadow in the
    # interior around the button") flat colour through the middle, only the shade toward the edge; `glow` kept for
    # callers, unused
    return lit_fill(c, toward, depth)


def lit_fill(c: str, toward: str = "#000000", depth: float = 1.0) -> str:
    """(user 2026-12-24 "make sure the buttons pop ... proper shading, lighting, outlining and shadow to show that
    its an actual thing to press"; Petal's "Raised buttons" recipe, user "perfect") a raised button in one gradient:
    a light line along the inside top (lighting), lighter at the top to a touch darker lower down (shading), then a
    hard dark ledge along its foot (its shadow), inside the button's rim (outline). The ledge sits in the button's
    own box, so no button changes size and nothing around it moves; pressed and off states use a flat fill, so a
    pressed button loses its ledge and reads sunk. No effect, no blur: as cheap to draw as a flat fill."""
    return _lit(c, toward, depth, 0.07, 0.86)


_RIM_AT = re.compile(r"(border: 1px solid (#[0-9a-fA-F]{6});)")


def raise_up(style: str) -> str:
    """(user 2026-12-24) the button's shadow: its foot edge a deeper shade of its rim, the same 1 px width, so the
    button sits up off the surface without a stripe and without changing size."""
    if colors_in_use != "contrast":
        style = _three_d(style)
    # (user 12-25 "the buttons should feel like its elevated off the screen", Petal's lift) an even rim; the shadow
    # is a fading one under the button, painted by app/lift.py for a style marked here
    style = style + ("" if "/*lift*/" in style else "/*lift*/")
    if mode_in_use == "dark":  # (Hemlock 12-25) an off job button's dark words vanished on its faded fill on a dark pane
        style = _OFF_INK.sub(r"\1rgba(255, 255, 255, 0.72)", style)
    else:  # and in light themes they read at 2.7 to 1: the ink a little stronger
        style = _OFF_DARK_INK.sub(r"\g<1>0.82)", style)
    return style


_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_EDGE_COLOUR = re.compile(r"(border(?:-bottom)?(?:-color)?:\s*(?:1px solid )?)(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))(?=\s*;)")


def _three_d(style: str) -> str:
    """(user 2026-12-29 "whole button 3d but the icon line art style") a raised button's colours for the 3D finish
    (app/bevel.py draws the light and the dark foot on the edge): no drawn rim, so the shape itself is the edge, and
    one quiet grey while off. The rim keeps its 1 px of room, so no button changes size."""
    if MARK_3D in style:  # done already
        return style

    def rule(found: re.Match) -> str:
        where, what = found.group(1), found.group(2)
        if ":focus" in where or ":checked" in where or "::" in where:
            return found.group(0)
        if ":disabled" in where:
            return f"{where}{{{what.rstrip()} background: {OFF_FILL}; color: {OFF_INK}; border-color: transparent; }}"
        return f"{where}{{{_EDGE_COLOUR.sub(lambda m: m.group(1) + 'transparent', what)}}}"

    return _RULE.sub(rule, style) + MARK_3D


MARK_3D = "/*3d*/"
OFF_FILL = mix(PANE_FILL, "#ffffff" if mode_in_use != "light" else "#6b5a2c", 0.10 if mode_in_use != "light" else 0.16)
OFF_INK = reach(MUTED, OFF_FILL, 3.2)

_OFF_INK = re.compile(r"(:disabled \{[^}]*?color: )rgba\([^)]*\)")
_OFF_DARK_INK = re.compile(r"(:disabled \{[^}]*?color: rgba\(\s*\d+,\s*\d+,\s*\d+,\s*)0\.6\)")


def foot_edge(rim_colour: str) -> str:
    return mix(rim_colour, "#000000", 0.45)


def disc_fill(c: str, toward: str = "#000000", depth: float = 1.0) -> str:
    """lit_fill for a round button. (user 12-25 "a weird light at the top") Petal's lift: no light line on discs
    either, the same two-stop fill as the buttons, the lift being the shadow under it (app/lift.py)."""
    return _lit(c, toward, depth, 0.16, 0.78, start=0.08)


# how much lighter a button's top is and how much darker its foot (the 3D finish shades the edge itself)
LIT, SHADED = (0.14, 0.16) if colors_in_use == "contrast" else (0.05, 0.06)


def _lit(c: str, toward: str, depth: float, line_end: float, ledge_at: float, start: float = 0.0) -> str:
    """(user 2026-12-24 "The shadow at the bottom makes it look weird": no hard band) the light line at the top,
    then a smooth shade from a touch lighter down to a touch darker at the foot; the shadow is the darker foot edge
    (raise_up), not a stripe inside the button."""
    # (user 12-25, Petal's lift) no light line along the top, on buttons and discs alike: the two-stop fill alone, a
    # touch lighter at the top to a touch darker at the foot; the lift is the shadow under it (app/lift.py)
    return (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {mix(c, '#ffffff', LIT)},"
            f" stop:0.55 {c}, stop:1 {mix(c, toward, SHADED * depth)})")


def pearl_rim(c: str) -> str:
    return mix(c, "#000000", 0.41)


def pearl_disc(size: int, selector: str = "QPushButton") -> str:
    inner = size - 2
    body = disc_fill(PEARL)
    hover = disc_fill("#fbfaf6")
    return raise_up((
        f"{selector} {{ background: {body}; border: 1px solid #8f8c82; border-radius: {size // 2}px; padding: 0;"
        f" min-height: {inner}px; max-height: {inner}px; min-width: {inner}px; max-width: {inner}px; }}"
        f"{selector}:hover {{ background: {hover}; }}"
        f"{selector}:pressed {{ background: #d6d4cb; }}"
        f"{selector}::menu-indicator {{ width: 0; image: none; }}"
    ))


def pearl_mute_disc(size: int, selector: str = "QPushButton") -> str:
    """(user 2026-12-04 "volume use off white darken shadows interior rims so it feels like its popping") a
    sound's mute: the off-white pearl of Record and Go Live with a deeper shade inside its edge and a darker rim;
    only the icon's colour says playing (green) or muted (red)."""
    inner = size - 2
    return raise_up((
        f"{selector} {{ background: {pearl_fill(PEARL, depth=2.2)}; border: 1px solid #6f6c63;"
        f" border-radius: {size // 2}px; padding: 0;"
        f" min-height: {inner}px; max-height: {inner}px; min-width: {inner}px; max-width: {inner}px; }}"
        f"{selector}:hover {{ background: {pearl_fill('#fbfaf6', depth=2.2)}; }}"
        f"{selector}:pressed {{ background: {pearl_fill('#dedcd3', depth=2.2)}; }}"
        f"{selector}:checked {{ background: {pearl_fill(PEARL, depth=2.2)}; border-color: #6f6c63; }}"
        f"{selector}::menu-indicator {{ width: 0; image: none; }}"
    ))


MUTE_ON_INK = "#17a85a"  # a sound playing: its speaker green on the pearl
MUTE_OFF_INK = "#e0303e"  # muted: red
if colors_in_use == "colorblind":  # (Petal's job set) playing = blue, muted = orange-red, the slashed speaker
    MUTE_ON_INK, MUTE_OFF_INK = "#2f7fb0", "#c85500"


def job_style(colour: str, radius: int, padding: str, selector: str = "QPushButton", extra: str = "") -> str:
    """A text button in its job's colour (the colour sheet): solid and lit from above, white words, a deeper rim.
    The same in Dark and Light, like the header's round buttons."""
    parts = [x.strip() for x in selector.split(",")]
    sel = lambda state: ", ".join(f"{x}{state}" for x in parts)  # noqa: E731
    rim_c = bubble_rim(colour)
    return raise_up((
        f"{sel('')} {{ background: {bubble(colour)}; color: #ffffff; border: 1px solid {rim_c};"
        f" border-radius: {radius}px; padding: {padding}; font-weight: 700; {extra} }}"
        f"{sel(':hover')} {{ background: {bubble(mix(colour, '#ffffff', 0.1))}; border-color: {rim_c}; }}"
        f"{sel(':pressed')} {{ background: {shade(colour, -0.1)}; border-color: {rim_c}; }}"
        f"{sel(':disabled')} {{ background: {mix(colour, BG, 0.5)}; color: rgba(255, 255, 255, 0.7); }}"
        + "".join(f"{x}::menu-indicator {{ width: 0; image: none; }}" for x in parts)
    ))


def hue_ink(colour: str) -> str:
    """A coloured icon on a plain surface: its colour, light on Dark and deep on Light."""
    return mix(colour, "#ffffff", 0.35) if mode_in_use != "light" else shade(colour, -0.18)


def hue_disc_style(size: int, colour: str, selector: str = "QToolButton") -> str:
    """A header round button in its own colour, solid and lit from above with a white icon (color_disc). A hint of
    the colour on a dark disc looked "washed ... they dont pop ... flat" (user 2026-12-04)."""
    return color_disc(size, colour, selector)


def disc_style(size: int = 38, selector: str = "QPushButton", extra: str = "", ring: bool = False) -> str:
    """A round icon button as the mockup draws it: a raised dark disc, a dark rim, the icon in DISC_ICON. The size
    is pinned in the style: the app's min-height otherwise squeezed round buttons into flat rectangles."""
    inner = size - 2  # inside the 1 px rim
    bad = shade(BAD, -0.28)
    # (user 2026-12-04) Light's pale discs: the pearl bubble, darker toward the edge from the inside
    fill = lambda c: disc_fill(c)  # noqa: E731 (user 2026-12-24) raised like every round button
    edge = pearl_rim(DISC) if _pale(DISC) else rim(DISC)
    return raise_up((
        f"{selector} {{ background: {fill(DISC)}; color: {DISC_ICON}; border: 1px solid {edge};"
        f" border-radius: {size // 2}px; padding: 0; min-height: {inner}px; max-height: {inner}px;"
        f" min-width: {inner}px; max-width: {inner}px; {extra} }}"
        f"{selector}:hover {{ background: {fill(shade(DISC, 0.04) if not _pale(DISC) else mix(DISC, '#ffffff', 0.4))}; }}"
        f"{selector}:pressed {{ background: {shade(DISC, -0.03)}; }}"
        f"{selector}:checked {{ background: {raised(bad, 0.07, -0.03, 0.06)}; border-color: {shade(bad, -0.10)}; }}"
        + (f"{selector}:focus {{ border-color: {ACCENT}; }}" if ring else "") +
        f"{selector}:disabled {{ background: {shade(DISC, -0.02)}; }}"
        f"{selector}::menu-indicator {{ width: 0; image: none; }}"
    ))


CLOSE_RED = "#ec3b48"  # every × (Close, Cancel, Remove, Clear): a red disc with a white cross (user 2026-12-02)
ON_GREEN = "#1fc469"  # a round on/off button while on (a sound's Mute while it plays); off is CLOSE_RED
if colors_in_use == "colorblind":  # (Petal's job set) on = blue, off / Close = orange-red
    CLOSE_RED, ON_GREEN = "#c85500", "#56b4e9"


def color_disc(size: int, base: str, selector: str = "QPushButton", extra: str = "", checked: str | None = None) -> str:
    """A round icon button on a bright color (white icon), raised like disc_style; `checked`: its color when on."""
    inner = size - 2
    on = checked or base

    def lit(c: str) -> str:  # crisp: a clean lit top into the full color, no muddy foot (user 2026-12-02)
        return (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {c}, stop:0.45 {c},"
                f" stop:1 {shade(c, -0.07)})")

    def raised(c: str) -> str:  # (user 2026-12-04) a bubble: glow on top, darker toward the edge
        return bubble_disc(c)

    def rim(c: str) -> str:
        return bubble_rim(c)

    return raise_up((
        f"{selector} {{ background: {raised(base)}; color: #ffffff; border: 1px solid {rim(base)};"
        f" border-radius: {size // 2}px; padding: 0; min-height: {inner}px; max-height: {inner}px;"
        f" min-width: {inner}px; max-width: {inner}px; {extra} }}"
        f"{selector}:hover {{ background: {raised(shade(base, 0.06))}; }}"
        f"{selector}:pressed {{ background: {shade(base, -0.06)}; }}"
        f"{selector}:checked {{ background: {raised(on)}; border-color: {rim(on)}; }}"
        f"{selector}:checked:hover {{ background: {raised(shade(on, 0.06))}; }}"
        f"{selector}:disabled {{ background: {shade(base, -0.2)}; }}"
        f"{selector}::menu-indicator {{ width: 0; image: none; }}"
    ))


PRIMARY_STYLE = (  # the one big "do it" button on a panel, such as Go
    f"QPushButton {{ font-weight: bold; padding: 6px 28px; }}"
    # V1 (mockup "Option B"): the go button is lit from above, a bright top fading to the accent, with a deeper edge.
    f"QPushButton:enabled {{ background: {raised(ACCENT, 0.12, -0.06)}; color: {ACCENT_TEXT};"
    f" border: 1px solid {shade(ACCENT, -0.25)}; }}"
    f"QPushButton:enabled:hover {{ background: {raised(ACCENT_HOVER, 0.10, -0.05)}; border-color: {shade(ACCENT, -0.25)}; }}"
)
# The unpicked words of a pick-one switch (Live | Build, Both | Horizontal | Vertical, a card's tabs): soft in Dark;
# in Light the label ink, or they melt into the pale strip (user 2026-12-02: "these text should be darker").
SEG_TEXT = _own(LABEL if mode_in_use == "light" else MUTED, 5)
GO_FILL, GO_FILL_HOVER, GO_RIM = raised(ACCENT, 0.12, -0.06), raised(ACCENT_HOVER, 0.10, -0.05), shade(ACCENT, -0.25)
LIVE_FILL, LIVE_FILL_HOVER = raised(LIVE, 0.10, -0.06), raised(LIVE_HOVER, 0.08, -0.05)
# (Every "go" and on-air button is raised like the rest: these replace the flat ones defined above the helpers.)
ON_AIR_STYLE = (f"background: {LIVE_FILL}; color: #ffffff; font-weight: bold; border: 1px solid {LIVE_EDGE};"
                f" border-radius: 14px;")
GO_LIVE_STYLE = (
    f"QPushButton {{ background: {GO_FILL}; color: {ACCENT_TEXT}; font-weight: bold; border: 1px solid {GO_RIM};"
    f" border-radius: 14px; }}"
    f"QPushButton:hover {{ background: {GO_FILL_HOVER}; border-color: {GO_RIM}; }}"
    f"QPushButton:disabled {{ background: transparent; color: {MUTED}; border-color: {BUTTON_OFF_EDGE}; }}"
)
GO_LIVE_STYLE = raise_up(GO_LIVE_STYLE)
NOTE_STYLE = f"background: {SELECT_BG}; color: {SELECT_TEXT}; border-radius: 12px;"  # inline notes and banners
MUTED_STYLE = f"color: {MUTED}"
PRIMARY_STYLE = raise_up(PRIMARY_STYLE)  # (user 2026-12-24) a darker foot edge: its shadow


# Light's buttons (mockup "body.light .btn"): white shading down to a pale grey-green, a grey edge.
_LIGHT_BUTTON = mode_in_use == "light"
# (user 2026-12-02: "make buttons and others a shade darker so that they do not blend in": a soft grey-green, not
# white, inside a firm edge.)
_FILL = tint("#dbe4df", THEME_LOOKS[theme_in_use]) if _LIGHT_BUTTON else _own(BUTTON, 6)
_FILL_HOVER = tint("#e6ede9", THEME_LOOKS[theme_in_use]) if _LIGHT_BUTTON else _own(BUTTON_HOVER, 7)
_FILL_PRESSED = tint("#cbd6d0", THEME_LOOKS[theme_in_use]) if _LIGHT_BUTTON else _own(BUTTON_PRESSED, 8)
_RIM = tint("#6f867a", THEME_LOOKS[theme_in_use]) if _LIGHT_BUTTON else rim(BUTTON)
if colors_in_use != "contrast":  # (Petal's 3D buttons, 2026-12-29) a plain button's own gray-green, lighter than its pane
    _FILL, _FILL_HOVER, _FILL_PRESSED = (tint(c, THEME_LOOKS[theme_in_use]) for c in (
        ("#eef3e3", "#f7faee", "#d3d9c6") if _LIGHT_BUTTON else ("#48564e", "#52625a", "#3a4740")))
BUTTON_FILL, BUTTON_RIM = _FILL, _RIM  # for pills that draw themselves (the header's status pill)
if colors_in_use == "contrast":  # (Petal, High contrast) a firmer rim: 1 px, 4.5:1 on the pane (its inner line: _lit)
    _RIM = BUTTON_RIM = reach(_RIM, PANE_FILL, 4.5)


def flat_pane(name: str, fill: str | None = None) -> str:
    """(0.8 flat layout, user OK 12-23) A pane of the main window: one flat fill (PANEL unless given), no edge, no
    corners, no gradient. Panes sit 1 px apart on PANE_LINE, which is the line between them (it must read)."""
    return f"#{name} {{ background: {fill or PANE_FILL}; border: none; border-radius: 0px; }}"


def button_style(radius: int = 13, padding: str = "6px 14px", selector: str = "QPushButton", extra: str = "") -> str:
    """The one SprigCast button: a lighter rounded fill with a visible edge, so it never blends into the
    card, pop-up or panel behind it. Hover lifts it, pressed sinks it, checked turns it green-tinted,
    disabled keeps the shape but goes quiet. `selector` may list several ("QPushButton, QToolButton").
    Every one-off button style in the app builds on this rather than painting its own fill."""
    parts = [x.strip() for x in selector.split(",")]
    sel = lambda state: ", ".join(f"{x}{state}" for x in parts)  # noqa: E731
    fill = pearl_fill  # (user 2026-12-24) every button raised: lit_fill
    return raise_up((
        f"{sel('')} {{ background: {fill(_FILL)}; color: {TEXT}; border: 1px solid {_RIM};"
        f" border-radius: {radius}px; padding: {padding}; font-weight: 700; {extra} }}"
        f"{sel(':hover')} {{ background: {fill(_FILL_HOVER)}; border-color: {_RIM}; }}"
        f"{sel(':pressed')} {{ background: {_FILL_PRESSED}; border-color: {_RIM}; }}"
        f"{sel(':checked')} {{ background: {SELECT_BG}; color: {SELECT_TEXT}; border-color: {SELECT_EDGE}; }}"
        f"{sel(':disabled')} {{ background: transparent; color: {MUTED}; border-color: {BUTTON_OFF_EDGE}; }}"
        + "".join(f"{x}::menu-indicator {{ width: 0; image: none; }}" for x in parts)
    ))



_CROSS_ICONS: dict = {}  # (colour, size): one drawn × for every button that shows it


def cross_icon(colour: str | None = None, size: int = 10, width: float = 1.6):
    """A drawn ×: two even strokes with round ends, centred and sharp at any scale. The letter × sat small
    and off centre, and its button took the letter's shape (user 2026-11-19: "fix the shape of the x that
    closes, across the app")."""
    from PySide6.QtGui import QIcon, QPixmap

    key = (colour or TEXT, size, width)
    if key not in _CROSS_ICONS:
        ratio = 3.0
        made = QIcon()
        for mode, ink in ((QIcon.Mode.Normal, key[0]), (QIcon.Mode.Disabled, OFF_INK)):
            pixmap = QPixmap(round(size * ratio), round(size * ratio))
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            p = QPainter(pixmap)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(ink), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(1.5, 1.5), QPointF(size - 1.5, size - 1.5))
            p.drawLine(QPointF(size - 1.5, 1.5), QPointF(1.5, size - 1.5))
            p.end()
            made.addPixmap(pixmap, mode)
        _CROSS_ICONS[key] = made
    return _CROSS_ICONS[key]


# (user 2026-12-02) Remove pops in both modes: a raised red pill with white words. Between Blooms, places...
REMOVE_PILL = (
    "QPushButton { background: " + pearl_fill("#d6424a") + ";"
    " color: #ffffff; border: 1px solid #9c2229; border-radius: 15px; padding: 5px 16px;"
    " min-height: 20px; font-weight: 800; }"
    "QPushButton:hover { background: " + pearl_fill("#e0525a") + "; }"
    "QPushButton:pressed { background: #b02a31; }"
    "QPushButton:disabled { background: rgba(214, 64, 72, 0.35); color: rgba(255, 255, 255, 0.7);"
    " border-color: rgba(156, 34, 41, 0.45); }")
REMOVE_COLORS = raise_up(  # the same red on any pill's own shape (Settings' Clear)
    "QPushButton { background: " + pearl_fill("#d6424a") + "; color: #ffffff; border: 1px solid #9c2229; }"
    "QPushButton:hover { background: " + pearl_fill("#e0525a") + "; }"
    "QPushButton:pressed { background: #b02a31; }")
REMOVE_PILL = raise_up(REMOVE_PILL)  # (user 2026-12-24) a darker foot edge: its shadow
# (Petal 01-02) what clears or removes, beside everyday buttons: red words in a red outline, CLEAR_GAP from the rest.
# The filled red is for the last press in the box that asks, and for a lone Remove in a pop-up's foot.
CLEAR_LINE = (
    f"QPushButton {{ background: transparent; color: {BAD}; border: 1px solid {BAD}; border-radius: 15px;"
    " padding: 5px 16px; min-height: 20px; font-weight: 800; }"
    f"QPushButton:hover, QPushButton:focus {{ background: {mix(PANE_FILL, BAD, 0.16)}; }}"
    f"QPushButton:pressed {{ background: {mix(PANE_FILL, BAD, 0.28)}; }}"
    f"QPushButton:disabled {{ color: {MUTED}; border-color: {MUTED}; }}")
CLEAR_INK = BAD
CLEAR_GAP = 24

# (user 2026-12-02: "all save buttons are green, remove buttons are red, apply I will let you decide")
# Save: the mockup's light green in both modes, dark words; a Save with nothing to save stays green, just faded.
# Apply: a soft sky blue, so "use it now" reads apart from "keep it" (green) and "take it away" (red).
# Colours only: add them after a button's own size and shape.
SAVE_COLORS = (
    "QPushButton:enabled { background: " + pearl_fill(mix("#7cebaa", "#43cf84", 0.5), 0.45) + ";"
    " color: #0c2b1a; border: 1px solid #2a9a5c; }"
    "QPushButton:enabled:hover { background: " + pearl_fill(mix("#8ff2b8", "#52d891", 0.5), 0.5) + ";"
    " border-color: #2a9a5c; }"
    "QPushButton:enabled:pressed { background: #3cbf78; }"
    "QPushButton:disabled { background: rgba(80, 214, 140, 0.38); color: rgba(12, 43, 26, 0.6);"
    " border: 1px solid rgba(42, 154, 92, 0.5); }")
APPLY_COLORS = (
    "QPushButton:enabled { background: " + pearl_fill(mix("#8fd0f5", "#57a9e0", 0.5), 0.45) + ";"
    " color: #0b2236; border: 1px solid #3a80b5; }"
    "QPushButton:enabled:hover { background: " + pearl_fill(mix("#a2daf8", "#66b4e6", 0.5), 0.5) + ";"
    " border-color: #3a80b5; }"
    "QPushButton:enabled:pressed { background: #4c9bd1; }"
    "QPushButton:disabled { background: rgba(98, 174, 226, 0.35); color: rgba(11, 34, 54, 0.6);"
    " border: 1px solid rgba(58, 128, 181, 0.5); }")
SAVE_COLORS = raise_up(SAVE_COLORS)  # (user 2026-12-24) a darker foot edge: its shadow
APPLY_COLORS = raise_up(APPLY_COLORS)  # (user 2026-12-24) a darker foot edge: its shadow

# Defaults (user 2026-12-03: "give default a color as well"): warm amber, "put it back", apart from Save's green,
# Apply's blue and Remove's red.
RESET_COLORS = (
    "QPushButton:enabled { background: " + pearl_fill(mix("#ffd27a", "#e8a83a", 0.5), 0.45) + ";"
    " color: #3a2504; border: 1px solid #b07a1e; }"
    "QPushButton:enabled:hover { background: " + pearl_fill(mix("#ffdb90", "#efb34a", 0.5), 0.5) + ";"
    " border-color: #b07a1e; }"
    "QPushButton:enabled:pressed { background: #d9982c; }"
    "QPushButton:disabled { background: rgba(232, 168, 58, 0.35); color: rgba(58, 37, 4, 0.6);"
    " border: 1px solid rgba(176, 122, 30, 0.5); }")
RESET_COLORS = raise_up(RESET_COLORS)  # (user 2026-12-24) a darker foot edge: its shadow

# Cancel (user 2026-12-03: "Cancel buttons need a color"): a cool slate, "leave it as it was", calmer than the
# four above so it never reads as the main button.
CANCEL_COLORS = (
    "QPushButton:enabled { background: " + pearl_fill(mix("#b3c2d3", "#8597ad", 0.5), 0.45) + ";"
    " color: #101b27; border: 1px solid #5d6f86; }"
    "QPushButton:enabled:hover { background: " + pearl_fill(mix("#c1cedd", "#92a4b9", 0.5), 0.5) + ";"
    " border-color: #5d6f86; }"
    "QPushButton:enabled:pressed { background: #7a8ca2; }"
    "QPushButton:disabled { background: rgba(133, 151, 173, 0.35); color: rgba(16, 27, 39, 0.6);"
    " border: 1px solid rgba(93, 111, 134, 0.5); }")
CANCEL_COLORS = raise_up(CANCEL_COLORS)  # (user 2026-12-24) a darker foot edge: its shadow

# Sap (user 2026-12-16, Chat Bot live data): teal, "pull live data in", a job of its own (Insert Sap, Look).
SAP_COLORS = (
    "QPushButton:enabled { background: " + pearl_fill(mix("#7fe6dc", "#2fb8ab", 0.5), 0.45) + ";"
    " color: #062b28; border: 1px solid #1f8a80; }"
    "QPushButton:enabled:hover { background: " + pearl_fill(mix("#95eee5", "#3ec4b7", 0.5), 0.5) + ";"
    " border-color: #1f8a80; }"
    "QPushButton:enabled:pressed { background: #2aa99d; }"
    "QPushButton:disabled { background: rgba(47, 184, 171, 0.35); color: rgba(6, 43, 40, 0.6);"
    " border: 1px solid rgba(31, 138, 128, 0.5); }")
# Info (the colour sheet's Information blue, as Details and Help): "read more about it", here a button that opens a
# web page to read (a Sap's Get a Free Key). Deeper than Apply's sky blue.
INFO_COLORS = (
    "QPushButton:enabled { background: " + pearl_fill(mix("#8fb6ee", "#3d7fd6", 0.5), 0.45) + ";"
    " color: #081a33; border: 1px solid #2c5fa3; }"
    "QPushButton:enabled:hover { background: " + pearl_fill(mix("#a1c2f2", "#4d8cde", 0.5), 0.5) + ";"
    " border-color: #2c5fa3; }"
    "QPushButton:enabled:pressed { background: #3570c0; }"
    "QPushButton:disabled { background: rgba(61, 127, 214, 0.35); color: rgba(8, 26, 51, 0.6);"
    " border: 1px solid rgba(44, 95, 163, 0.5); }")
# Test (user 2026-12-16): violet, "try it, nothing is sent" (a Sap's Test, Test Chat).
TEST_COLORS = (
    "QPushButton:enabled { background: " + pearl_fill(mix("#cdb6ff", "#9a7be8", 0.5), 0.45) + ";"
    " color: #1d0f3d; border: 1px solid #6b4fc0; }"
    "QPushButton:enabled:hover { background: " + pearl_fill(mix("#d9c6ff", "#a88af0", 0.5), 0.5) + ";"
    " border-color: #6b4fc0; }"
    "QPushButton:enabled:pressed { background: #8a6bdc; }"
    "QPushButton:disabled { background: rgba(154, 123, 232, 0.35); color: rgba(29, 15, 61, 0.6);"
    " border: 1px solid rgba(107, 79, 192, 0.5); }")
SAP_COLORS = raise_up(SAP_COLORS)  # (user 2026-12-24) a darker foot edge: its shadow
INFO_COLORS = raise_up(INFO_COLORS)  # (user 2026-12-24) a darker foot edge: its shadow
TEST_COLORS = raise_up(TEST_COLORS)  # (user 2026-12-24) a darker foot edge: its shadow


def _job(top: str, bottom: str, edge: str, ink: str) -> str:
    """A job button's colours (as SAVE_COLORS) from Petal's [top, bottom, rim] and its words' colour."""
    body = mix(top, bottom, 0.5)
    r, g, b = (round(c * 255) for c in _rgb(bottom))
    ir, ig, ib = (round(c * 255) for c in _rgb(ink))
    er, eg, eb = (round(c * 255) for c in _rgb(edge))
    return raise_up(
        "QPushButton:enabled { background: " + pearl_fill(body, 0.45) + ";"
        f" color: {ink}; border: 1px solid {edge}; }}"
        "QPushButton:enabled:hover { background: " + pearl_fill(mix(body, "#ffffff", 0.12), 0.5) + ";"
        f" border-color: {edge}; }}"
        f"QPushButton:enabled:pressed {{ background: {shade(bottom, -0.04)}; }}"
        f"QPushButton:disabled {{ background: rgba({r}, {g}, {b}, 0.35); color: rgba({ir}, {ig}, {ib}, 0.6);"
        f" border: 1px solid rgba({er}, {eg}, {eb}, 0.5); }}")


# (user 2026-12-24 "along with the accessibility and color blind mode", Petal's job set, user "looks good") Color-Blind
# friendly: no green beside red. Save / Go Live / Add / on = blue, Apply / Test = pink-purple, Remove / No / off =
# orange-red with white words, Defaults = yellow; Cancel's slate and Live's pink stay. The Okabe-Ito colours, told
# apart with red-green and blue-yellow colour blindness.
CB_JOBS = {"save": ("#86cbf0", "#56b4e9", "#2f7fb0"), "apply": ("#e0a6c6", "#cc79a7", "#93486f"),
           "remove": ("#e27a2c", "#c85500", "#8f3c00"), "defaults": ("#f6ec74", "#f0e442", "#a89e1c")}
if colors_in_use == "colorblind":
    SAVE_COLORS = _job(*CB_JOBS["save"], "#06121a")
    APPLY_COLORS = TEST_COLORS = _job(*CB_JOBS["apply"], "#2a0d1e")
    RESET_COLORS = _job(*CB_JOBS["defaults"], "#2b2703")
    _top, _bottom, _edge = CB_JOBS["remove"]
    REMOVE_PILL = raise_up(
        "QPushButton { background: " + pearl_fill(mix(_top, _bottom, 0.5)) + ";"
        f" color: #ffffff; border: 1px solid {_edge}; border-radius: 15px; padding: 5px 16px;"
        " min-height: 20px; font-weight: 800; }"
        "QPushButton:hover { background: " + pearl_fill(_top) + "; }"
        f"QPushButton:pressed {{ background: {shade(_bottom, -0.04)}; }}"
        "QPushButton:disabled { background: rgba(200, 85, 0, 0.35); color: rgba(255, 255, 255, 0.7);"
        " border-color: rgba(143, 60, 0, 0.45); }")


if colors_in_use == "default":  # (Petal's 3D buttons, 2026-12-29) the faces she picked, a little deeper than before
    def _faced(style: str, face: str) -> str:
        """`style` with its three fills (ready, hover, pressed) from one face colour."""
        fills = iter((lit_fill(face), lit_fill(mix(face, "#ffffff", 0.08)), mix(face, "#000000", 0.08)))
        return re.sub(r"background: (?!rgba)[^;{}]+;", lambda m: f"background: {next(fills, m.group(0)[12:-1])};",
                      style, count=3)

    SAVE_COLORS, APPLY_COLORS, CANCEL_COLORS, REMOVE_PILL = (
        _faced(style, face) for style, face in ((SAVE_COLORS, "#35c87b"), (APPLY_COLORS, "#5badef"),
                                                (CANCEL_COLORS, "#8d9fb2"), (REMOVE_PILL, "#dc4038")))


def make_cross(button, size: int = 30, styled: bool = True, extra: str = "", red: bool = False):
    """Turn `button` into the app's one × button: a true circle of `size` with the drawn cross in its
    middle. styled=False leaves the look to a style sheet further up (set its radius to size // 2 - 1).
    red=True is a pop-up's Close: the red disc with a white cross (user 2026-12-02: the red × is only for
    closing pop-ups; a Remove or Clear × keeps the plain disc)."""
    from PySide6.QtCore import QSize

    button.setText("")
    if styled and red:
        button.setIcon(cross_icon("#ffffff", 11, 2.2))  # (bold, crisp on red)
        button.setIconSize(QSize(11, 11))
    else:
        button.setIcon(cross_icon(DISC_ICON if styled else None))
        button.setIconSize(QSize(10, 10))
    button.setFixedSize(size, size)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if styled:
        # The size is pinned in the style too: the app's QPushButton min-height (18 px) otherwise won over
        # setFixedSize and squeezed every × to 20 px tall, a flat rectangle instead of a circle (user 2026-11-22).
        button.setStyleSheet(color_disc(size, CLOSE_RED, extra=extra) if red else disc_style(size, extra=extra))
    return button


def paint_button(p: QPainter, rect: QRectF, radius: float, hover: bool = False) -> None:
    """Draw the shared button shape (fill, edge, lit top) for painted widgets such as bloom tiles."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    p.setPen(QPen(QColor(BUTTON_EDGE_HOVER if hover else BUTTON_EDGE), 1))
    p.setBrush(QColor(BUTTON_HOVER if hover else BUTTON))
    p.drawRoundedRect(r, radius, radius)
    p.restore()


# Live screen (see live_stage.py) and pop-ups: round pill buttons in the shared button look.
TRACK = _themed("TRACK", "#3a4842")  # the empty part of thin level bars: 1.7:1 on a card, so an idle bar still shows
STAGE_EMPTY = _themed("STAGE_EMPTY", "#1d3428")  # a bloom tile before it has a picture
LIVE_TEXT = ink_on("#ff8fb4", PANEL)  # pink text for the on-air clock (a deeper pink in light themes: light reads)
PILL_STYLE = button_style(19, "10px 14px")
SMALL_PILL_STYLE = button_style(13, "6px 13px", "QPushButton, QToolButton")  # chips and small tools
PILL_SELECTED_STYLE = PILL_STYLE + f"QPushButton {{ background: {SELECT_BG}; color: {SELECT_TEXT}; border-color: {SELECT_EDGE}; }}"
PILL_ON_AIR_STYLE = PILL_STYLE + f"QPushButton {{ background: {LIVE_FILL}; color: #ffffff; border-color: {LIVE_EDGE}; }}" \
    f"QPushButton:hover {{ background: {LIVE_FILL_HOVER}; border-color: {LIVE_EDGE}; }}"
BIG_GO_STYLE = (
    f"QPushButton {{ background: {GO_FILL}; color: {ACCENT_TEXT}; border: 1px solid {GO_RIM}; border-radius: 24px;"
    f" padding: 13px; font-size: 16px; font-weight: 700; }}"
    f"QPushButton:hover {{ background: {GO_FILL_HOVER}; }}"
    f"QPushButton:disabled {{ background: transparent; color: {MUTED}; border: 1px solid {BUTTON_OFF_EDGE}; }}"
)
BIG_END_STYLE = BIG_GO_STYLE + f"QPushButton {{ background: {LIVE_FILL}; color: #ffffff; border-color: {LIVE_EDGE}; }}" \
    f"QPushButton:hover {{ background: {LIVE_FILL_HOVER}; }}"
BLOOM_PILL_STYLE = (  # Build's bloom tabs: a swatch and a name
    f"QPushButton {{ background: transparent; color: {MUTED}; border: none; border-radius: 18px;"
    f" padding: 5px 16px 5px 5px; font-weight: 500; text-align: left; min-height: 26px; }}"
    f"QPushButton:hover {{ color: {TEXT}; background: {PANEL}; }}"
    f"QPushButton:checked {{ background: {RAISED_HOVER}; color: {TEXT_BRIGHT}; font-weight: 600; }}"
)
SOFT_FIELD_STYLE = (  # borderless inputs on the Build inspector
    f"QLineEdit, QDoubleSpinBox {{ background: {PANEL}; border: none; border-radius: 12px; padding: 8px 10px;"
    f" color: {TEXT}; }}"
    f"QLineEdit:focus, QDoubleSpinBox:focus {{ background: {RAISED}; }}"
    # No arrow buttons (type, scroll or use the arrow keys), so the number is centred on the whole box.
    # setButtonSymbols(NoButtons) can't be used: with the app stylesheet it shrinks the text field to 1 px.
    "QDoubleSpinBox { padding: 6px 0px; }"
    "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {"
    " subcontrol-origin: margin; width: 0px; height: 0px; border: none; }"
)
# Small header buttons (a card's Edit, + Add, ⚙; a pop-up's "Last streams"): a compact button, never bare text.
LINK_STYLE = button_style(12, "4px 11px")

# Every scroll bar keeps clear of what it scrolls: the bar's own left margin (8 px) is the gap, so
# rows, buttons and text never touch it, and nothing else needs its own padding. The handle is 6 px wide
# at the far edge; the top and bottom margins keep it off rounded corners.
SCROLL_GAP = 8
SCROLL_BARS = f"""
QScrollBar:vertical {{ background: transparent; width: {6 + SCROLL_GAP + 4}px; margin: 8px 4px 8px {SCROLL_GAP}px; }}
QScrollBar:horizontal {{ background: transparent; height: {6 + SCROLL_GAP + 4}px; margin: {SCROLL_GAP}px 8px 4px 8px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {EDGE_STRONG}; border-radius: 3px; }}
QScrollBar::handle:vertical {{ min-height: 30px; }}
QScrollBar::handle:horizontal {{ min-width: 30px; }}
QScrollBar::handle:hover {{ background: {MUTED}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
""".strip()

# A scroll area that lets its card show through. Only the area, its viewport and the page inside are cleared, and the
# slim bars are restated with it: the old "QScrollArea > QWidget > QWidget" also caught the scroll bar (it sits in a
# QWidget container), and Windows then drew its own bar there, with arrow boxes and a checkered track (user's PC,
# V1 build 2, 2026-12-04: "scroll bar should be like the original not this misplaced one").
CLEAR_SCROLL = ("QScrollArea { background: transparent; } QScrollArea > #qt_scrollarea_viewport,"
                " QScrollArea > #qt_scrollarea_viewport > QWidget { background: transparent; }" + SCROLL_BARS)
# (user 12-26 "a small scrolling effect that clips the top or bottom") Build's Sound faders: a sideways bar 1 px
# shorter (bottom margin 3, not 4), so the room left under the strips is exactly what they need. Kept here, with the
# one shared rule (test_scroll_gap: no widget brings its own scroll bar rule).
SNUG_SIDEWAYS_BAR = (f" QScrollBar:horizontal {{ height: {6 + SCROLL_GAP + 3}px;"
                     f" margin: {SCROLL_GAP}px 8px 3px 8px; }}")


# (Petal, High contrast) an empty meter or slider track wears a 1 px edge that reads, as the switch track does
TRACK_EDGE = f" border: 1px solid {FIELD_EDGE};" if colors_in_use == "contrast" else ""
# (Petal, High contrast) a picked row wears a clear 2 px edge in the text colour
PICKED_EDGE = ("\nQListWidget::item:selected, QTreeWidget::item:selected, QComboBox QAbstractItemView::item:selected"
               f" {{ border: 2px solid {SELECT_EDGE}; }}") if colors_in_use == "contrast" else ""
STYLESHEET = f"""
QWidget {{ selection-background-color: {pick_gray()}; selection-color: {TEXT_BRIGHT}; }}
QMainWindow::separator {{ background: {BG}; width: 6px; height: 6px; }}
QToolTip {{ color: {TEXT}; background: {PANEL}; border: 1px solid {EDGE_STRONG}; border-radius: 10px; padding: 5px 9px; }}
QDockWidget {{ color: {MUTED}; }}
QDockWidget::title {{ background: {CHROME}; padding: 6px 8px; border-bottom: 1px solid {EDGE}; }}
QToolBar {{ background: {CHROME}; border: none; border-bottom: 1px solid {EDGE}; spacing: 4px; padding: 2px; }}
QPushButton {{
    background: {raised(_FILL)}; color: {TEXT};
    border: 1px solid {_RIM};
    border-radius: 13px; padding: 6px 14px; min-height: 18px; text-align: center; font-weight: 700;
}}
QPushButton:hover {{ background: {raised(_FILL_HOVER)}; border-color: {_RIM}; }}
QPushButton:pressed {{ background: {_FILL_PRESSED}; border-color: {_RIM}; padding-top: 7px; padding-bottom: 5px; }}
QPushButton:checked {{ background: {SELECT_BG}; color: {SELECT_TEXT}; border-color: {SELECT_EDGE}; }}
QPushButton:default {{ background: {GO_FILL}; color: {ACCENT_TEXT}; border-color: {GO_RIM}; font-weight: 700; }}
QPushButton:default:hover {{ background: {GO_FILL_HOVER}; border-color: {GO_RIM}; }}
QPushButton:disabled {{ color: {MUTED}; background: transparent; border-color: {BUTTON_OFF_EDGE}; }}
QPushButton::menu-indicator {{ subcontrol-position: right center; right: 6px; }}
QToolButton {{ border: 1px solid transparent; border-radius: 10px; padding: 3px 6px; color: {TEXT}; }}
QToolButton:hover {{ background: {RAISED_HOVER}; border-color: {EDGE_STRONG}; }}
QToolButton[autoRaise="false"] {{
    background: {raised(_FILL)}; border: 1px solid {_RIM}; padding: 3px 10px;
}}
QToolButton:pressed {{ background: {PRESSED}; }}
QToolButton:checked {{ background: {SELECT_BG}; color: {SELECT_TEXT}; border-color: {SELECT_EDGE}; }}
QDialog, QMessageBox {{ background: {PANEL}; border: 1px solid {EDGE_STRONG}; }}
QGroupBox {{
    background: {SECTION}; border: 1px solid {SECTION_EDGE}; border-radius: 18px; margin-top: 0px;
    padding: 46px 16px 14px 16px;
}}
QGroupBox[title=""] {{ padding-top: 14px; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; left: 18px; top: 14px; padding: 0px;
    color: {TEXT_BRIGHT}; font-size: {SECTION_TITLE_PX}px; font-weight: 600; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {FIELD}; color: {TEXT}; border: 1px solid {FIELD_EDGE}; border-radius: 10px; padding: 3px 8px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {ACCENT};
}}
QLineEdit, QPlainTextEdit, QTextEdit {{ placeholder-text-color: {LABEL}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {EDGE_STRONG}; border-radius: 12px; outline: none;
    padding: 4px; }}
QComboBox QAbstractItemView::item {{ padding: 6px 10px; min-height: 18px; border-radius: 9px; border: none; }}
QComboBox QAbstractItemView::item:hover {{ background: {RAISED}; }}
QComboBox QAbstractItemView::item:selected {{ background: {SELECT_BG}; color: {SELECT_TEXT}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px; height: 14px; border: 1px solid {EDGE_STRONG}; background: {CHROME};
}}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QListWidget, QTreeWidget, QListView, QTreeView, QTableView {{
    background: {PANEL}; border: 1px solid {EDGE}; border-radius: 14px; outline: none;
}}
QListWidget::item, QTreeWidget::item {{ padding: 3px 6px; border-radius: 7px; }}
QTreeView {{ show-decoration-selected: 0; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {RAISED}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {SELECT_BG}; color: {SELECT_TEXT}; }}{PICKED_EDGE}
QListWidget::indicator {{ width: 12px; height: 12px; border: 1px solid {EDGE_STRONG}; border-radius: 3px; background: {CHROME}; }}
QListWidget::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QHeaderView::section {{ background: {CHROME}; color: {MUTED}; border: none; border-bottom: 1px solid {EDGE}; padding: 4px; }}
QTabWidget::pane {{ border: 1px solid {EDGE}; border-radius: 14px; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 6px 14px; margin: 2px; border: none; border-radius: 12px;
    min-height: 16px; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ background: {SELECT_BG}; color: {SELECT_TEXT}; border: none; }}
QMenuBar {{ background: {CHROME}; color: {MUTED}; border-bottom: 1px solid {EDGE}; }}
QMenuBar::item {{ padding: 4px 10px; border-radius: 9px; }}
QMenuBar::item:selected {{ background: {RAISED}; color: {TEXT}; }}
QMenu {{ background: {PANEL}; border: 1px solid {EDGE_STRONG}; border-radius: 14px; padding: 7px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 9px; color: {TEXT}; }}
QMenu::icon {{ padding-left: 10px; }}
QMenu::right-arrow {{ width: 8px; height: 8px; margin-right: 6px; }}
QMenu::item:selected {{ background: {SELECT_BG}; color: {SELECT_TEXT}; }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::separator {{ height: 1px; background: {EDGE}; margin: 4px 8px; }}
QSlider::groove:horizontal {{ height: 6px; background: {EDGE if mode_in_use == 'light' else FIELD}; border-radius: 3px;{TRACK_EDGE} }}
QSlider::handle:horizontal {{
    background: {TEXT_BRIGHT}; border: 2px solid {ACCENT}; width: 10px; margin: -4px 0; border-radius: 7px;
}}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QProgressBar {{ background: {CHROME}; border: 1px solid {EDGE}; border-radius: 7px; text-align: center; color: {TEXT}; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}
{SCROLL_BARS}
QStatusBar {{ background: {CHROME}; color: {MUTED}; border-top: 1px solid {EDGE}; }}
QSplitter::handle {{ background: {BG}; }}
"""


KNOB = 18  # the slider's round handle
SLIDER_H = KNOB + 4  # a slider is always taller than its handle, so the circle is never cut
looks_applied = 0  # how many times a theme was applied: a font may have changed since a widget measured itself
_applied: str | None = None  # the theme last applied: re-applying it restyles every widget (~1 s)

_system_style: str | None = None


FONT_ENGINE = "SPRIGCAST_FONT_ENGINE"  # "directwrite" keeps Qt's default font engine


def use_light_font_engine() -> None:
    """Windows: pick Qt's text engine. Call before the QApplication is made.

    FreeType, as Linux draws: SprigCast's Nunito has no hinting of its own, and Windows' GDI engine drew it thin,
    soft and spaced out on the user's PC while Linux (FreeType) and the Mac looked clean (user 2026-12-03: "text is
    still not clear on pc", "windows is drastically worse"). FreeType is as light as GDI; DirectWrite took 16 MB
    more. SPRIGCAST_FONT_ENGINE=gdi or =directwrite picks another, and a QT_QPA_PLATFORM set by hand always wins.
    """
    if sys.platform != "win32" or os.environ.get("QT_QPA_PLATFORM"):
        return
    chosen = os.environ.get(FONT_ENGINE, "").strip().lower()
    if chosen == "directwrite":
        return
    engine = chosen if chosen in ("gdi", "freetype") else font_engine_for(os.environ.get("QT_SCALE_FACTOR", ""))
    os.environ["QT_QPA_PLATFORM"] = f"windows:fontengine={engine}"


def font_engine_for(scale: str) -> str:
    """FreeType for SprigCast's own font at any scale (see use_light_font_engine; at a part scale such as 0.943 on
    a 1366x768 laptop Windows' engines also split words: "Default m ic", sim PC build 22). With the system's own
    font (SPRIGCAST_SYSTEM_FONT, hinted Segoe UI) at a whole scale, GDI as before."""
    try:
        whole = not scale.strip() or float(scale) == 1.0
    except ValueError:
        whole = True
    return "gdi" if whole and os.environ.get("SPRIGCAST_SYSTEM_FONT") else "freetype"


def _set_symbol_fallbacks(app: QApplication) -> None:
    """Point Qt straight at Windows' symbol and emoji fonts for icons like ● ⚙ ▲ 🩺.

    Without this, Qt looks for a missing glyph through its generic fallback list, which loads large
    Chinese and Japanese fonts (SimSun, MingLiU, Microsoft YaHei, ~120 MB of RAM) on the way.
    """
    # Windows only: a Mac's and Linux's own fallback (Core Text, fontconfig) already find Apple's and Noto's
    # symbols. Named there, a missing family changed every text's width (the 1024x768 cut-off test, 2026-12-02).
    if sys.platform != "win32" or os.environ.get("SPRIGCAST_NO_SYMBOL_FONTS"):
        return
    from sprigcast.core import system_fonts

    font = app.font()
    font.setFamilies([*(font.families() or [font.family()]), *system_fonts.symbols()])
    app.setFont(font)


def colour_emoji(font: QFont) -> QFont:
    """`font` with Windows' colour emoji font ahead of its symbol font, for names people type (a bloom called
    "🔴 Live" showed a flat white dot: Segoe UI Symbol has that emoji too, in one colour; Dew's V1 check)."""
    if sys.platform != "win32":
        return font
    families = list(font.families() or [font.family()])
    if "Segoe UI Emoji" in families[:2]:
        return font
    out = QFont(font)
    out.setFamilies([families[0], "Segoe UI Emoji", *[f for f in families[1:] if f != "Segoe UI Emoji"]])
    return out


def _set_brand_font(app: QApplication) -> None:
    """The app's text in SprigCast's own font (Nunito, shipped in data/fonts) on Windows, Mac and Linux, so every
    screen reads as the Version 1 mockups do (user 2026-12-02; before, each system used its own font). The
    system's font stays next in line for anything Nunito has no letters for (Chinese, Japanese, Korean)."""
    if os.environ.get("SPRIGCAST_SYSTEM_FONT"):
        return
    from sprigcast.core.painted import brand_fonts

    families = brand_fonts()
    if not families:
        log.warning("font: SprigCast's font (Nunito) couldn't be loaded; the system's font is used")
        return  # couldn't load it: the system's font, as before
    font = app.font()
    font.setFamilies([families[0], *[f for f in (font.families() or [font.family()]) if f != families[0]]])
    font.setWeight(QFont.Weight.DemiBold)  # the mockups' body text is 600 (Nunito's Regular is thin on dark surfaces)
    if font.pointSizeF() > 0:  # Nunito is drawn smaller than a system font of the same size: a step up (mockup: 13.5 px)
        font.setPointSizeF(font.pointSizeF() + 1)
    if sys.platform == "win32":
        # Nunito carries no hinting of its own: snapped to whole pixels across, its letters looked spaced out and
        # soft on the user's 1080p screen (2026-12-03). Snapped up and down only, as a Mac draws it.
        font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    app.setFont(font)


# The kinds of widget a system gives its own font: a Mac draws tool buttons (Live | Build), menus, tool tips and
# list headers in a smaller "small control" size, so they came out tiny on the user's Mac (real Mac pictures,
# 2026-12-03) while Linux and Windows drew them at the app's size.
_OWN_FONT_CLASSES = ("QToolButton", "QPushButton", "QComboBox", "QLabel", "QLineEdit", "QAbstractSpinBox", "QMenu",
                     "QMenuBar", "QHeaderView", "QTabBar", "QListView", "QTreeView", "QCheckBox", "QRadioButton",
                     "QTipLabel", "QMessageBoxLabel", "QSmallFont", "QMiniFont", "QTextEdit", "QPlainTextEdit")


def _same_font_everywhere(app: QApplication) -> None:
    """Every kind of widget in the app's one font and size, on every system (see _OWN_FONT_CLASSES)."""
    font = app.font()
    for name in _OWN_FONT_CLASSES:
        app.setFont(font, name)


def _set_text_size(app: QApplication) -> None:
    """Settings → Look → Text size: the app's font, a little smaller or larger. Once, at start."""
    global text_size_in_use
    text_size_in_use = chosen_text_size()
    scale = TEXT_SIZES[text_size_in_use][1]
    if scale != 1.0:
        font = app.font()
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * scale)
        elif font.pixelSize() > 0:
            font.setPixelSize(round(font.pixelSize() * scale))
        app.setFont(font)
    _same_font_everywhere(app)


def _set_spacing() -> None:
    """Settings → Look → Spacing: every layout's gaps and margins a little tighter or roomier. Once, at
    start. It scales the numbers as SprigCast's own code hands them to a layout (a hook on the Python call, like
    fit_widgets), so Qt never calls into Python while it lays out or draws."""
    global spacing_in_use
    spacing_in_use = chosen_spacing()
    scale = SPACINGS[spacing_in_use][1]
    if scale == 1.0:
        return
    from PySide6.QtWidgets import QBoxLayout, QGridLayout, QLayout

    def scaled(value):
        return value if not isinstance(value, int) or value <= 0 else max(1, round(value * scale))

    def hook(cls, name: str) -> None:
        call = getattr(cls, name)

        def hooked(self, *args, _call=call):
            if len(args) == 1 and hasattr(args[0], "left"):  # setContentsMargins(QMargins)
                m = args[0]
                return _call(self, scaled(m.left()), scaled(m.top()), scaled(m.right()), scaled(m.bottom()))
            return _call(self, *(scaled(a) for a in args))
        setattr(cls, name, hooked)

    for name in ("setSpacing", "setContentsMargins"):
        hook(QLayout, name)
    hook(QBoxLayout, "addSpacing")
    for name in ("setHorizontalSpacing", "setVerticalSpacing"):
        hook(QGridLayout, name)


def guarded_style(base: str):
    """The system look. A plain Qt style: no Python in it (see roomy_style)."""
    from PySide6.QtWidgets import QStyleFactory

    fit_widgets()
    return QStyleFactory.create(base)


def roomy_style():
    """Fusion. A plain Qt style with no Python in it: what every drop-down, number box and menu needs is done
    as each one is made (fit_widgets), not in the style.

    The style used to be a Python subclass whose polish() Qt called for every widget: ~3,600 calls for
    Settings › Going Live › Destinations, each waiting for Python's lock while the render thread and workers ran. Opening a
    pop-up froze the window and the canvases for a second (PC 2026-11-18: Settings › Going Live › Destinations 1.5 s, the minute
    at 26 fps). Measured with two busy Python threads: 1,348 ms with the Python style, 291 ms without.
    """
    from PySide6.QtWidgets import QStyleFactory

    fit_widgets()
    # A new one each time: QApplication.setStyle takes ownership and deletes the style it replaces.
    return QStyleFactory.create("Fusion")


_fitted = False


def fit_widgets() -> None:
    """Once: each drop-down and number box gets the wheel guard as it's made (and a number box room for its
    number, see wheel_guard), and each menu is a rounded card before it's first shown.
    These hook the Python calls that make or show them, so Qt never calls into Python for every widget."""
    global _fitted
    if _fitted:
        return
    _fitted = True
    from PySide6.QtWidgets import (QAbstractSpinBox, QComboBox, QDoubleSpinBox, QMenu, QMenuBar, QPushButton,
                                   QSpinBox, QSystemTrayIcon, QToolButton)

    from sprigcast.app import lift, wheel_guard

    lift.hook(mode_in_use)

    for cls in (QComboBox, QSpinBox, QDoubleSpinBox):
        made = cls.__init__

        def init(self, *args, _made=made, **kwargs):
            _made(self, *args, **kwargs)
            wheel_guard.guard_new(self)
        cls.__init__ = init
    aligned = QAbstractSpinBox.setAlignment

    def set_alignment(self, *args, **kwargs):
        aligned(self, *args, **kwargs)
        wheel_guard.number_room(self)  # centred: room on both sides
    QAbstractSpinBox.setAlignment = set_alignment
    symbols = QAbstractSpinBox.setButtonSymbols

    def set_button_symbols(self, which, *args, **kwargs):
        # (Petal, build 16: Subscriber Perks' boxes looked empty) with the app's style sheet NoButtons leaves the
        # number 1 px wide: the arrows are taken away by the sheet instead, so every such box shows its number
        if which == QAbstractSpinBox.ButtonSymbols.NoButtons:
            kind = type(self).__name__ if type(self).__name__ in ("QSpinBox", "QDoubleSpinBox") else "QAbstractSpinBox"
            rule = (f"{kind}::up-button, {kind}::down-button {{ subcontrol-origin: margin; width: 0px; height: 0px;"
                    " border: none; }")
            if rule not in self.styleSheet():
                self.setStyleSheet(self.styleSheet() + rule)
            log.debug("number box %r: no arrows, taken away by the sheet", self.objectName() or self.accessibleName())
            return None
        return symbols(self, which, *args, **kwargs)
    QAbstractSpinBox.setButtonSymbols = set_button_symbols

    def before(cls, name: str, menu_at) -> None:
        call = getattr(cls, name)

        def hooked(self, *args, _call=call, **kwargs):
            args = list(args)
            menu = menu_at(self, args)
            if menu is not None:
                rounded_menus(menu)
            result = _call(self, *args, **kwargs)
            if isinstance(result, QMenu):  # addMenu("title") makes the submenu
                rounded_menus(result)
            return result
        setattr(cls, name, hooked)

    def itself(self, args):
        if not isinstance(self, QMenu):
            return None
        fit_on_screen(self, args)
        return self
    given = lambda self, args: next((a for a in args if isinstance(a, QMenu)), None)  # noqa: E731
    before(QMenu, "exec", itself)
    before(QMenu, "popup", itself)
    before(QMenu, "addMenu", given)
    before(QMenuBar, "addMenu", given)
    before(QPushButton, "setMenu", given)
    before(QToolButton, "setMenu", given)
    before(QSystemTrayIcon, "setContextMenu", given)


def fit_on_screen(menu, args) -> None:
    """(Dew's V1 check, 2026-12-03: the Live bloom menu ran off the bottom of a 1080p screen) a menu opened at a
    point is moved up, or left, so all of it is on that screen's free area (above the taskbar). args is the
    exec/popup call's own list; its point is replaced in place when the menu would not fit."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication

    if not args or not isinstance(args, list) or not isinstance(args[0], QPoint):
        return
    at = args[0]
    screen = QGuiApplication.screenAt(at) or QGuiApplication.primaryScreen()
    if screen is None:
        return
    room = screen.availableGeometry()
    size = menu.sizeHint()
    x = min(at.x(), room.right() - size.width())
    y = at.y() if at.y() + size.height() <= room.bottom() else at.y() - size.height()
    y = max(room.top(), min(y, room.bottom() - size.height()))
    args[0] = QPoint(max(room.left(), x), y)


def rounded_menus(menu) -> None:
    """Every menu a true rounded card: no square window corners or square shadow behind it (and its submenus)."""
    from PySide6.QtWidgets import QMenu

    for each in [menu, *menu.findChildren(QMenu)]:
        try:
            if each.isVisible() or each.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground):
                continue  # done already (or showing: new window flags would hide it)
            each.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            each.setWindowFlags(each.windowFlags() | Qt.WindowType.FramelessWindowHint
                                | Qt.WindowType.NoDropShadowWindowHint)
        except RuntimeError:  # deleted meanwhile
            continue


# While the window builds widgets (Settings, any pop-up), Qt calls back into Python thousands of times
# (style polish, ~7,000 calls for Settings). Each call needs Python's lock, and while streaming and recording
# other threads hold it: with the usual 1 ms hand-over each call could wait about that long, so Settings
# took seconds to open and the whole window froze (PC test, 2026-11-17). For the moment widgets are being
# made, the lock changes hands every 0.1 ms instead; then the usual interval comes back.
#
# Only a window or pop-up being shown starts one (the window itself is polished before its widgets), and one
# lasts at most BURST_MAX_S. Started by any restyle, a label recoloured every second on the Live screen kept
# it on for good: every thread then swapped the lock every 0.1 ms, and the 2026-11-17 heavy run on build
# 44094725157 fell from ~55 to 14-41 fps with SprigCast's CPU doubled (10 to 22%).
BURST_SWITCH_S = quick_switch_s()  # 1 ms on Windows, where a shorter wait is none at all
BURST_HOLD_S = 0.4
BURST_MAX_S = 3.0
_burst_until = 0.0
_burst_began = 0.0
_usual_switch: float | None = None


def ui_burst(starts: bool = True) -> None:
    """Widgets are being made on the window's thread: hand Python's lock over quickly until it settles.

    starts=False only keeps a burst already running going (any widget polished meanwhile), up to BURST_MAX_S."""
    global _burst_until, _burst_began, _usual_switch
    now = time.monotonic()
    starting = _usual_switch is None
    if starting and not starts:
        return
    if starting:
        _burst_began = now
    elif now - _burst_began > BURST_MAX_S:
        return  # long enough: let it end on time, whatever keeps restyling
    _burst_until = now + BURST_HOLD_S
    if starting:
        _usual_switch = sys.getswitchinterval()
        sys.setswitchinterval(min(_usual_switch, BURST_SWITCH_S))
        from PySide6.QtCore import QTimer

        QTimer.singleShot(int(BURST_HOLD_S * 1000), _burst_over)
        # And ended for sure from a thread of its own: the timer above runs on the window's thread, and when that
        # thread is the one starved, the burst never ended. Every thread then swapped Python's lock every 0.1 ms,
        # which starved the window more: Mikedog151's PC (4 cores, build 48) froze 26 s opening Garden Check while
        # live and 8.8 s opening "End the stream?", "Python itself held up" both times (report SC-6WN4A4).
        # One watcher thread does this for every burst, made once: starting a new thread for each burst made
        # the window thread wait for it to come up, 1.0 s on a starved 4 GB PC opening a pop-up (E2-7110 log).
        _burst_wake.set()
        if _burst_guard is None:
            start_burst_guard()


_burst_wake = threading.Event()
_burst_guard: threading.Thread | None = None


def start_burst_guard() -> None:
    """Start the one thread that ends bursts past BURST_MAX_S. Done early (the app starting, this module loaded),
    while the PC is calm, so no pop-up opening ever waits for a thread to start."""
    global _burst_guard
    if _burst_guard is not None and _burst_guard.is_alive():
        return
    _burst_guard = threading.Thread(target=_burst_watch, name="ui-burst-end", daemon=True)
    _burst_guard.start()


def _burst_watch() -> None:
    while True:
        _burst_wake.wait()
        _burst_wake.clear()
        while _usual_switch is not None:
            left = _burst_began + BURST_MAX_S + BURST_HOLD_S - time.monotonic()
            if left <= 0:
                _burst_end_for_sure()
                break
            time.sleep(min(left, 1.0))  # (a new burst meanwhile moves _burst_began: looked at again)


def bursting() -> bool:
    """Widgets are being made (a pop-up opening): the window's own repaints can wait a moment (meters)."""
    return _usual_switch is not None


def _burst_end_for_sure() -> None:
    global _usual_switch
    usual = _usual_switch
    if usual is not None and time.monotonic() - _burst_began >= BURST_MAX_S:
        sys.setswitchinterval(usual)
        _usual_switch = None


def _burst_over() -> None:
    global _usual_switch
    left = _burst_until - time.monotonic()
    if left > 0:  # still making widgets: look again then
        from PySide6.QtCore import QTimer

        QTimer.singleShot(int(left * 1000) + 10, _burst_over)
        return
    if _usual_switch is not None:
        sys.setswitchinterval(_usual_switch)
        _usual_switch = None


def ticked(action, on: bool) -> None:
    """Mark the one that's on with a tick at the right end of its row, not a checkbox column.

    A checkable item makes Qt keep an empty tick column on the left of every row in the menu,
    so the lists in the top menus use plain items with the tick where a shortcut would go."""
    text = action.text().partition("\t")[0]
    action.setText((f"{text}\t✓" if on else tr(text)))


NUMBER_PAD = 12  # px between a number and the left edge of its box, the same as text fields


_ACTIVATION = frozenset((QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate))


def same_when_inactive(palette: QPalette) -> None:
    """The window's colours don't change when another window (a pop-up) takes the focus. Qt repaints a whole
    window on that change unless both colour groups match, and Windows' own palette (its accent, inactive
    selections) doesn't: every pop-up repainted the main window as it opened and again as it closed, its bloom
    tiles and panels painting in Python (76-214 ms of opening Settings or the Plugin store, PC 2026-11-18)."""
    active, inactive = QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive
    for role in QPalette.ColorRole:
        if role != QPalette.ColorRole.NColorRoles:
            palette.setBrush(inactive, role, palette.brush(active, role))


def view_activation(view: QWidget, event) -> bool | None:
    """For an item view's event(): a pop-up taking or giving back the focus doesn't repaint it. Qt's item views
    repaint their whole viewport on that change, whatever the colours; the Library's rows paint in Python, and
    every pop-up opened over Build mode repainted them twice (101-156 ms, PC 2026-11-18). Their colours don't change
    (same_when_inactive), so nothing needs it. Returns the answer, or None to go on as usual."""
    if event.type() in _ACTIVATION:
        return True  # taken here: passed on, the view (and its viewport, sent it next) would repaint
    return None


def apply_theme(app: QApplication, name: str | None = None) -> bool:
    """Apply a theme (default: the saved choice). Returns True when the dark theme is on."""
    global _system_style, _applied
    # Every theme but "system" is the same style sheet in this run's colors (a new theme's colors come in
    # at the next start), so picking another one mustn't restyle the app.
    wanted = "system" if (name or chosen_theme()) == "system" else "slothbloom"
    if wanted == _applied:
        return wanted != "system"
    _applied = wanted
    global looks_applied
    looks_applied += 1  # widgets that remember their measurements measure again (live_stage.Elided)
    if _system_style is None:
        _system_style = app.style().name()
        _set_brand_font(app)
        _set_symbol_fallbacks(app)
        _set_text_size(app)
        _set_spacing()
        start_burst_guard()  # now, while the PC is calm: never while a pop-up opens
        from sprigcast.app import a11y

        a11y.show_keyboard_focus(app)  # a green ring wherever Tab puts the keyboard (A4)
    if wanted == "system":
        app.setStyleSheet("")
        app.setStyle(guarded_style(_system_style))  # the system look, still with the wheel guard
        app.setPalette(app.style().standardPalette())
        return False
    app.setStyle(roomy_style())
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: CHROME,  # checkboxes, spin boxes and combo boxes
        QPalette.ColorRole.AlternateBase: PANEL,
        QPalette.ColorRole.ToolTipBase: PANEL,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: RAISED,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.BrightText: LIVE,
        QPalette.ColorRole.Highlight: pick_gray(),  # (user 2026-12-03) gray, not green, behind selected text
        QPalette.ColorRole.HighlightedText: TEXT_BRIGHT,
        QPalette.ColorRole.Link: ACCENT,
        QPalette.ColorRole.PlaceholderText: LABEL,  # (user 2026-12-03) hints that read, not fade
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(MUTED))
    same_when_inactive(palette)
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET + nature_rules())
    _own_tooltips(app)
    return True


def _own_tooltips(app: QApplication) -> None:
    """Tool tips in the app's font and colours. A tip takes QToolTip's own palette and font, which Windows fills
    from the system (Segoe UI on black in dark mode: Dew's sweep 37), not the app's."""
    from PySide6.QtWidgets import QToolTip

    palette = QToolTip.palette()
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(PANEL))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Window, QColor(PANEL))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    QToolTip.setPalette(palette)
    QToolTip.setFont(app.font())


def keep_own_look(app: QApplication | None = None) -> None:
    """After the system changes its look (Windows light/dark switch, text size, a settings broadcast), Qt hands
    menus, tool tips and lists the system's font and tip colours again: give them SprigCast's back (U4).
    Cheap: a dozen font entries, no repaint of its own."""
    app = app or QApplication.instance()
    if app is None or _applied != "slothbloom" or os.environ.get("SPRIGCAST_SYSTEM_FONT"):
        return
    font = app.font()
    from sprigcast.core.painted import brand_fonts

    brand = brand_fonts()
    if brand and (font.families() or [font.family()])[0] != brand[0]:
        # (Lichen, Ubuntu 24.04 GNOME, builds 9-10: the whole app in Ubuntu's font, so the leaf panel's rows came
        # out wider than its column) the desktop's font settings replaced the app's: SprigCast's again
        log.info("font: the system set the app's font to %s; back to %s", font.family(), brand[0])
        font.setFamilies([brand[0], *[f for f in (font.families() or [font.family()]) if f != brand[0]]])
        font.setWeight(QFont.Weight.DemiBold)
        app.setFont(font)
        _same_font_everywhere(app)
    elif any(QApplication.font(name) != font for name in _OWN_FONT_CLASSES):
        _same_font_everywhere(app)
    _own_tooltips(app)



_told_menu_font = False


def own_font(widget) -> None:
    """A menu about to open in SprigCast's font when the system handed it its own (Lichen, Ubuntu 24.04 GNOME,
    build 14: Build's Leaves + Add menu came up in Ubuntu's font while the main menu was right; the Add menu is
    made once at start and kept, so it holds whatever font menus had then)."""
    global _told_menu_font
    app = QApplication.instance()
    if app is None or _applied != "slothbloom" or os.environ.get("SPRIGCAST_SYSTEM_FONT"):
        return
    want, has = app.font(), widget.font()
    if (has.families() or [has.family()])[0] == (want.families() or [want.family()])[0]:
        return
    if not _told_menu_font:
        _told_menu_font = True
        log.info("font: a menu came up in %s; SprigCast's %s again", has.family(), want.family())
    widget.setFont(want)


# Nature shapes ---------------------------------------------------------------------------------
# SprigCast's controls grow instead of click: a tick box is a leaf (an outline when off, a filled
# leaf when on), a radio choice is a seed that sprouts, and sliders and switches carry a leaf. The
# style sheet can only show pictures for checkbox, radio and slider parts, so those are small SVGs
# written once to the cache folder; painted widgets use leaf_path()/paint_leaf().

LEAF_OFF = _themed("LEAF_OFF", "#5d6b64")  # an unpicked leaf's outline: reads on PANEL and CARD without shouting

# One leaf in unit space: stem end bottom-left, tip top-right, both edges curved.
_LEAF = ((-0.5, 0.5), (-0.6, -0.2), (0.1, -0.6), (0.55, -0.55), (0.6, 0.05), (0.1, 0.6))
_VEIN_END = (0.3, -0.3)


def _leaf_map(rect: QRectF, mirror: bool):
    sx = rect.width() / 1.2 * (-1 if mirror else 1)
    sy = rect.height() / 1.2
    cx, cy = rect.center().x(), rect.center().y()
    return lambda x, y: QPointF(cx + x * sx, cy + y * sy)


def leaf_path(rect: QRectF, tilt: float = 0.0, mirror: bool = False) -> QPainterPath:
    """A leaf filling `rect`: stem end at the bottom-left corner, tip at the top-right (or the other
    way round with mirror). `tilt` turns it about the rect's centre, in degrees clockwise."""
    at = _leaf_map(rect, mirror)
    (x0, y0), c1, c2, end, c3, c4 = _LEAF
    path = QPainterPath(at(x0, y0))
    path.cubicTo(at(*c1), at(*c2), at(*end))
    path.cubicTo(at(*c3), at(*c4), at(x0, y0))
    if tilt:
        c = rect.center()
        path = QTransform().translate(c.x(), c.y()).rotate(tilt).translate(-c.x(), -c.y()).map(path)
    return path


def paint_leaf(p: QPainter, rect: QRectF, filled: bool, colour: str | QColor = ACCENT,
               vein: str | QColor | None = None, width: float = 1.6, tilt: float = 0.0,
               mirror: bool = False) -> None:
    """Draw a leaf: filled in `colour` with a dark vein, or as an outline with a matching vein."""
    colour = QColor(colour)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(colour if filled else Qt.BrushStyle.NoBrush)
    p.drawPath(leaf_path(rect, tilt, mirror))
    at = _leaf_map(rect, mirror)
    line = QPainterPath(at(*_LEAF[0]))
    line.lineTo(at(*_VEIN_END))
    if tilt:
        c = rect.center()
        line = QTransform().translate(c.x(), c.y()).rotate(tilt).translate(-c.x(), -c.y()).map(line)
    p.setPen(QPen(QColor(vein or (ACCENT_TEXT if filled else colour)), width * 0.85, Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(line)
    p.restore()


ACCENT_DARK = _themed("ACCENT_DARK", "#2a9c5e")  # a deeper leaf green, for a sprout drawn on a light knob
V1_KNOB = _themed("V1_KNOB", "#e6f8ec")  # Version 1's slider knob: a pale mint inside the green ring



def _v1_box_svg(fill: str, edge: str, tick: str | None) -> str:
    """Version 1's tick box: a plain rounded square with a clear edge; ticked, green with a dark tick."""
    mark = (f'<path d="{TICK_D}" fill="none" stroke="{tick}" stroke-width="2.4" stroke-linecap="round"'
            ' stroke-linejoin="round"/>') if tick else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<rect x="2" y="2" width="20" height="20" rx="5.5" fill="{fill}" stroke="{edge}" stroke-width="1.6"/>'
            f'{mark}</svg>')


def v1_controls(selector: str = "") -> str:
    """Version 1's sliders and tick boxes, for a pop-up's style sheet (the rest of the app keeps its own)."""
    pic = nature_pictures()
    clear = "border: none; background: transparent;"
    s = f"{selector} " if selector else ""
    rules = [
        f"{s}QCheckBox::indicator {{ width: 20px; height: 20px; {clear} border-radius: 0; image: url({pic['v1_box_off']}); }}",
        f"{s}QCheckBox::indicator:hover {{ {clear} image: url({pic['v1_box_hover']}); }}",
        f"{s}QCheckBox::indicator:checked {{ {clear} image: url({pic['v1_box_on']}); }}",
        f"{s}QCheckBox::indicator:disabled {{ {clear} image: url({pic['v1_box_off_disabled']}); }}",
        f"{s}QCheckBox::indicator:checked:disabled {{ {clear} image: url({pic['v1_box_on_disabled']}); }}",
        f"{s}QCheckBox {{ spacing: 9px; color: {TEXT_BRIGHT}; font-weight: 600; }}",  # (reads in Light too)
        # (user 12-27 "slider is clipped") an exact 18 px box for the 18 px knob, in a slider 4 px taller than it
        f"{s}QSlider:horizontal {{ min-height: {SLIDER_H}px; }} {s}QSlider:vertical {{ min-width: {SLIDER_H}px; }}",
        f"{s}QSlider::handle:horizontal {{ {clear} width: {KNOB}px; height: {KNOB}px; margin: -6px 0;"
        f" border-radius: {KNOB // 2}px; image: url({pic['v1_knob']}); }}",
        f"{s}QSlider::handle:vertical {{ {clear} width: {KNOB}px; height: {KNOB}px; margin: 0 -6px;"
        f" border-radius: {KNOB // 2}px; image: url({pic['v1_knob']}); }}",
    ]
    return "\n".join(rules) + "\n"


# The tick box: a rounded square cut like a leaf, two opposite corners fully round (top-left, bottom-right)
# and two nearly square. Ticked, it fills green with a dark tick. 24 px design grid.
LEAFCUT_D = ("M2.5,11 Q2.5,2.5 11,2.5 L19.5,2.5 Q21.5,2.5 21.5,4.5 L21.5,13 Q21.5,21.5 13,21.5 "
             "L4.5,21.5 Q2.5,21.5 2.5,19.5 Z")
TICK_D = "M7,12.5 L10.5,16 L17,8.5"


def _leafcut_svg(fill: str, stroke: str, tick: str | None) -> str:
    mark = (f'<path d="{TICK_D}" fill="none" stroke="{tick}" stroke-width="2.4" stroke-linecap="round" '
            'stroke-linejoin="round"/>') if tick else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<path d="{LEAFCUT_D}" fill="{fill}" stroke="{stroke}" stroke-width="1.6" stroke-linejoin="round"/>'
            f'{mark}</svg>')


def leafcut_path(rect: QRectF) -> QPainterPath:
    """The leaf-cut tick box filling `rect` (for painted widgets; the style sheet uses the SVG)."""
    sx, sy = rect.width() / 24, rect.height() / 24
    at = lambda x, y: QPointF(rect.x() + x * sx, rect.y() + y * sy)  # noqa: E731
    path = QPainterPath(at(2.5, 11))
    path.quadTo(at(2.5, 2.5), at(11, 2.5))
    path.lineTo(at(19.5, 2.5))
    path.quadTo(at(21.5, 2.5), at(21.5, 4.5))
    path.lineTo(at(21.5, 13))
    path.quadTo(at(21.5, 21.5), at(13, 21.5))
    path.lineTo(at(4.5, 21.5))
    path.quadTo(at(2.5, 21.5), at(2.5, 19.5))
    path.closeSubpath()
    return path


def paint_tick_box(p: QPainter, rect: QRectF, on: bool, enabled: bool = True) -> None:
    """Draw the leaf-cut tick box, the same as every QCheckBox: green with a dark tick when on."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    width = max(1.2, rect.width() / 15)
    if on:
        colour = QColor(ACCENT if enabled else MUTED)
        p.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(colour)
    else:
        p.setPen(QPen(QColor(LEAF_OFF if enabled else EDGE_STRONG), width, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(QColor(CHROME if enabled else PANEL))
    p.drawPath(leafcut_path(rect))
    if on:
        sx, sy = rect.width() / 24, rect.height() / 24
        at = lambda x, y: QPointF(rect.x() + x * sx, rect.y() + y * sy)  # noqa: E731
        tick = QPainterPath(at(7, 12.5))
        tick.lineTo(at(10.5, 16))
        tick.lineTo(at(17, 8.5))
        p.setPen(QPen(QColor(ACCENT_TEXT if enabled else PANEL), rect.width() / 10, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(tick)
    p.restore()


def _seed_svg(ring: str, fill: str, sprout: str | None) -> str:
    """A round seed; picked, it sprouts two small leaves."""
    leaves = ""
    if sprout:
        leaves = (f'<path d="M12,17 L12,11" stroke="{sprout}" stroke-width="1.6" stroke-linecap="round"/>'
                  f'<path d="M12,12 C12,8 15,6.5 17,6.5 C17,9.5 15,11.5 12,12 Z" fill="{sprout}"/>'
                  f'<path d="M12,13.5 C12,10.5 9.5,9.5 7.5,9.5 C7.5,12 9.5,13.5 12,13.5 Z" fill="{sprout}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<circle cx="12" cy="12" r="10" fill="{fill}" stroke="{ring}" stroke-width="1.8"/>{leaves}</svg>')


NATURE_PICTURES = {
    # Tick boxes: the leaf-cut box (the names stay "leaf" for the style-sheet rules below).
    "leaf_off": lambda: _leafcut_svg(CHROME, LEAF_OFF, None),
    "leaf_hover": lambda: _leafcut_svg(CHROME, ACCENT, None),
    "leaf_on": lambda: _leafcut_svg(ACCENT, ACCENT, ACCENT_TEXT),
    "leaf_off_disabled": lambda: _leafcut_svg(PANEL, EDGE_STRONG, None),
    "leaf_on_disabled": lambda: _leafcut_svg(MUTED, MUTED, PANEL),
    "seed_off": lambda: _seed_svg(LEAF_OFF, CHROME, None),
    "seed_hover": lambda: _seed_svg(ACCENT, CHROME, None),
    "seed_on": lambda: _seed_svg(ACCENT, ACCENT, ACCENT_TEXT),
    "seed_off_disabled": lambda: _seed_svg(EDGE_STRONG, PANEL, None),
    "seed_on_disabled": lambda: _seed_svg(MUTED, MUTED, PANEL),
    # (user 2026-12-03: "remove the sprig looking sliders") every slider wears V1's plain knob, as the mockups
    "seed_handle": lambda: NATURE_PICTURES["v1_knob"](),
    # Version 1 pop-ups (mockups 21, 41): a plain light knob with a green ring, and a rounded tick box.
    "v1_knob": lambda: ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
                        f'<circle cx="12" cy="12" r="10" fill="{V1_KNOB}" stroke="{ACCENT}" stroke-width="3"/></svg>'),
    "v1_box_off": lambda: _v1_box_svg("none", LEAF_OFF, None),
    "v1_box_hover": lambda: _v1_box_svg("none", ACCENT, None),
    "v1_box_on": lambda: _v1_box_svg(ACCENT, ACCENT, ACCENT_TEXT),
    "v1_box_off_disabled": lambda: _v1_box_svg("none", EDGE, None),
    "v1_box_on_disabled": lambda: _v1_box_svg(MUTED, MUTED, PANEL),
    # On/off switches drawn for plain tick boxes too (user 2026-12-03: "toggles instead of the tick boxes
    # everywhere"): live_stage.Switch's green pill and white knob, 40 x 22.
    "v1_switch_on": lambda: _switch_svg(ACCENT, "#ffffff", True),
    "v1_switch_off": lambda: _switch_svg(EDGE_STRONG, MUTED, False),
    "v1_switch_hover": lambda: _switch_svg(LEAF_OFF, TEXT, False),
    "v1_switch_on_disabled": lambda: _switch_svg(ACCENT, "#ffffff", True, 0.45),
    "v1_switch_off_disabled": lambda: _switch_svg(EDGE_STRONG, MUTED, False, 0.45),
    # A section title's mark: a small filled leaf before the title.
    "section_leaf": lambda: ('<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 16 16">'
                             f'<path d="M2 14C2 6 7 2 14 2c0 7-4 12-12 12z" fill="{ACCENT}"/>'
                             f'<path d="M3.5 12.5L10 6" stroke="{ACCENT_TEXT}" stroke-width="1.3"'
                             ' stroke-linecap="round"/></svg>'),
    "chevron": lambda: (f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
                        f'<path d="M3,4.5 L6,7.5 L9,4.5" fill="none" stroke="{MUTED}" stroke-width="1.6"'
                        ' stroke-linecap="round" stroke-linejoin="round"/></svg>'),
    # the white one, on a coloured button's darker cap (the Gardens picker)
    "chevron_white": lambda: ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
                              '<path d="M8.5,10.5 L12,14 L15.5,10.5" fill="none" stroke="#ffffff" stroke-width="2"'
                              ' stroke-linecap="round" stroke-linejoin="round"/></svg>'),
    # the same in the words' ink, on a plain button
    "chevron_ink": lambda: ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
                            f'<path d="M8.5,10.5 L12,14 L15.5,10.5" fill="none" stroke="{TEXT}" stroke-width="2"'
                            ' stroke-linecap="round" stroke-linejoin="round"/></svg>'),
}


def _switch_svg(track: str, knob: str, on: bool, alpha: float = 1.0) -> str:
    x = 29 if on else 11
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="22" viewBox="0 0 40 22" opacity="{alpha}">'
            f'<rect x="0" y="0" width="40" height="22" rx="11" fill="{track}"/>'
            f'<circle cx="{x}" cy="11" r="8" fill="{knob}"/></svg>')


def menu_arrow_style(selector: str = "QPushButton", pad: int = 12) -> str:
    """A button that opens a menu: its words, then the chevron at its right end (V1 "All Types ⌄")."""
    pic = nature_pictures()
    return (f"{selector} {{ padding-right: {pad + 18}px; }}"
            f"{selector}::menu-indicator {{ image: url({pic['chevron']}); subcontrol-origin: padding;"
            f" subcontrol-position: right center; right: {pad - 2}px; width: 12px; height: 12px; }}")


def v1_switches(selector: str = "") -> str:
    """Every plain tick box under `selector` drawn as the V1 switch (its words stay beside it)."""
    pic = nature_pictures()
    clear = "border: none; background: transparent; border-radius: 0;"
    s = f"{selector} " if selector else ""
    return "\n".join((
        f"{s}QCheckBox::indicator {{ width: 40px; height: 22px; {clear} image: url({pic['v1_switch_off']}); }}",
        f"{s}QCheckBox::indicator:hover {{ {clear} image: url({pic['v1_switch_hover']}); }}",
        f"{s}QCheckBox::indicator:checked {{ {clear} image: url({pic['v1_switch_on']}); }}",
        f"{s}QCheckBox::indicator:disabled {{ {clear} image: url({pic['v1_switch_off_disabled']}); }}",
        f"{s}QCheckBox::indicator:checked:disabled {{ {clear} image: url({pic['v1_switch_on_disabled']}); }}",
        f"{s}QCheckBox {{ spacing: 12px; }}",
        # A few picks of one thing in a row (Snap to: Edges, Parts, Center) read better as tick boxes (user
        # 2026-12-03: "only add tick boxes if it makes it better"): tick.setProperty("tick", True).
        f"{s}QCheckBox[tick=\"true\"]::indicator {{ width: 20px; height: 20px; {clear} image: url({pic['v1_box_off']}); }}",
        f"{s}QCheckBox[tick=\"true\"]::indicator:hover {{ {clear} image: url({pic['v1_box_hover']}); }}",
        f"{s}QCheckBox[tick=\"true\"]::indicator:checked {{ {clear} image: url({pic['v1_box_on']}); }}",
        f"{s}QCheckBox[tick=\"true\"]::indicator:disabled {{ {clear} image: url({pic['v1_box_off_disabled']}); }}",
        f"{s}QCheckBox[tick=\"true\"]::indicator:checked:disabled {{ {clear} image: url({pic['v1_box_on_disabled']}); }}",
        f"{s}QCheckBox[tick=\"true\"] {{ spacing: 9px; }}",
    )) + "\n"


def nature_pictures(folder: str | None = None) -> dict[str, str]:
    """Write the control pictures (once) and return name -> path with forward slashes for the style sheet."""
    import hashlib
    import tempfile
    from pathlib import Path

    # (Hemlock 2026-12-23) the pictures only change with these colours: remaking all of them and their sha1 just to
    # find the cache key cost 1.7 ms a call, once per drop-down (14 ms for the AI window, a plugin card's long hold)
    colours = (folder, ACCENT, ACCENT_TEXT, CHROME, EDGE, EDGE_STRONG, LEAF_OFF, MUTED, PANEL, TEXT, V1_KNOB)
    known = _NATURE_BY_COLOURS.get(colours)
    if known is not None:
        return dict(known)
    base = Path(folder or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
                or tempfile.gettempdir()) / "theme"
    files = {name: f"{name}-{hashlib.sha1(make().encode()).hexdigest()[:8]}.svg"  # new colours, new file
             for name, make in NATURE_PICTURES.items()}
    key = (str(base), tuple(files.values()))
    if key in _NATURE_WRITTEN:  # written already this run: no disk work (a mkdir on every Last streams open
        _NATURE_BY_COLOURS[colours] = _NATURE_WRITTEN[key]  # held the window 137 ms on the PC while live, 2026-11-18)
        return dict(_NATURE_WRITTEN[key])
    base.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, file in files.items():
        path = base / file
        if not path.exists():
            path.write_text(NATURE_PICTURES[name](), encoding="utf-8")
        out[name] = path.as_posix()
    _NATURE_WRITTEN[key] = _NATURE_BY_COLOURS[colours] = dict(out)
    return out


_NATURE_WRITTEN: dict[tuple, dict[str, str]] = {}  # nature_pictures' answers, by folder and picture files
_NATURE_BY_COLOURS: dict[tuple, dict[str, str]] = {}  # the same answers, by folder and the colours they're drawn in


def section_title_rule(pic: dict[str, str], selector: str = "QGroupBox::title") -> str:
    """A titled section's leaf mark, drawn before the title (the room for it is the title's left padding)."""
    return (f"{selector} {{ padding-left: 20px; background-image: url({pic['section_leaf']});"
            " background-repeat: no-repeat; background-position: left center; }")


def combo_arrow_rule(selector: str = "QComboBox") -> str:
    """A drop-down's mark: the drawn chevron at its right end (the stock arrow is a tiny triangle, or nothing
    at all once the button part is styled). "" when the picture can't be written."""
    try:
        pic = nature_pictures()
    except OSError:
        return ""
    return (f"{selector}::down-arrow {{ image: url({pic['chevron']}); width: 12px; height: 12px;"
            " margin-right: 8px; }")


def nature_rules(folder: str | None = None) -> str:
    """Style sheet rules that swap tick boxes, radio buttons and slider handles for leaf-cut boxes and seeds."""
    try:
        pic = nature_pictures(folder)
    except OSError:  # can't write the pictures: keep the plain shapes
        return ""
    rules = []
    clear = "border: none; background: transparent;"  # the plain rules above fill a checked box green
    for widget, kind in (("QCheckBox", "leaf"), ("QRadioButton", "seed"), ("QListWidget", "leaf"),
                         ("QTreeWidget", "leaf")):
        size = 16 if widget == "QCheckBox" else 18 if widget == "QRadioButton" else 15
        rules += [
            f"{widget}::indicator {{ width: {size}px; height: {size}px; border: none; background: transparent;"
            f" border-radius: 0; image: url({pic[kind + '_off']}); }}",
            f"{widget}::indicator:hover {{ {clear} image: url({pic[kind + '_hover']}); }}",
            f"{widget}::indicator:checked {{ {clear} image: url({pic[kind + '_on']}); }}",
            f"{widget}::indicator:disabled {{ {clear} image: url({pic[kind + '_off_disabled']}); }}",
            f"{widget}::indicator:checked:disabled {{ {clear} image: url({pic[kind + '_on_disabled']}); }}",
        ]
    # Sliders: a round seed handle. The slider is made tall enough for it, so it's never cut off.
    # (user 12-27 "slider is clipped") the handle's box is exactly its 18 px circle: the 6 px groove plus 6 either
    # side (a -7 margin made an 18 x 20 box, and at some screen scales the picture came out cut flat top and bottom),
    # and the slider stands 4 px taller than it, so nothing rounds it off. tests/test_slider_handle.py keeps it so.
    rules.append(f"QSlider:horizontal {{ min-height: {SLIDER_H}px; }} QSlider:vertical {{ min-width: {SLIDER_H}px; }}")
    rules.append(f"QSlider::handle:horizontal {{ background: transparent; border: none; width: {KNOB}px;"
                 f" height: {KNOB}px; margin: -6px 0; border-radius: {KNOB // 2}px; image: url({pic['seed_handle']}); }}")
    rules.append(f"QSlider::handle:vertical {{ background: transparent; border: none; width: {KNOB}px;"
                 f" height: {KNOB}px; margin: 0 -6px; border-radius: {KNOB // 2}px; image: url({pic['seed_handle']}); }}")
    rules.append(section_title_rule(pic))
    # Tick lists get room to breathe: nothing touches the box's edge, rows aren't packed together.
    rules.append("QListWidget, QTreeWidget { padding: 6px; }")
    rules.append("QListWidget::item, QTreeWidget::item { padding: 5px 8px; min-height: 22px; }")
    rules.append("QListWidget::indicator, QTreeWidget::indicator { margin-right: 6px; }")
    return "\n".join(rules) + "\n"


# A pop-up card's soft shadow: one small picture, made once, whose corners are copied and whose edges are stretched
# to any card's size. A QGraphicsDropShadowEffect on the card drew the whole card into a picture and blurred it on
# every repaint of anything in it (a Garden check's numbers each second, a busy bar, hover): part of every pop-up's
# open on the PC while live (2026-11-18). A picture per card size still blurred a whole card the first time each
# size was shown, and a card that fits its contents changes size as it fills (Garden check and Stream details,
# about 55 ms each on the PC, 2026-11-19).
CARD_SHADOW = (36, 10, 190)  # blur, drop and darkness, as the effect had them
CARD_RADIUS = 24
SHADOW_CORNER = CARD_RADIUS + CARD_SHADOW[0]  # this far in from a card's corner its shadow is the same all along
_SHADOW_CARD = 2 * SHADOW_CORNER + 8  # the small card the picture is made from
_shadow_pictures: dict[tuple, tuple] = {}


def _shadow_picture(ratio: float, colour: str) -> tuple:
    """(picture, left, top, right, bottom): the shadow of a small rounded card, and how far it reaches past each of
    the card's sides."""
    from PySide6.QtGui import QBrush, QImage, QPixmap
    from PySide6.QtWidgets import QGraphicsDropShadowEffect, QGraphicsPathItem, QGraphicsScene

    key = (ratio, colour)
    found = _shadow_pictures.get(key)
    if found is not None:
        return found
    blur, drop, dark = CARD_SHADOW
    side = _SHADOW_CARD
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, side, side), CARD_RADIUS, CARD_RADIUS)
    scene = QGraphicsScene()
    # No index: a scene with one keeps a 2-second timer going after an item is added, for a scene that lives a
    # few milliseconds. That timer's tick, handed to the scene's freed index, was the start-up check's rare
    # access violation (2026-11-19/20; the scene had been freed on another thread, see pacing.thread_stacks).
    scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
    item = QGraphicsPathItem(path)
    item.setPen(QPen(Qt.PenStyle.NoPen))
    item.setBrush(QBrush(QColor(colour)))
    effect = QGraphicsDropShadowEffect()
    effect.setBlurRadius(blur)
    effect.setOffset(0, drop)
    effect.setColor(QColor(0, 0, 0, dark))
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    area = effect.boundingRectFor(QRectF(0, 0, side, side)).toAlignedRect()
    image = QImage(round(area.width() * ratio), round(area.height() * ratio), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    scene.render(painter, QRectF(0, 0, image.width(), image.height()), QRectF(area))
    painter.end()
    picture = QPixmap.fromImage(image)
    if len(_shadow_pictures) > 4:  # a screen scale and a theme or two: the oldest go
        _shadow_pictures.pop(next(iter(_shadow_pictures)))
    found = _shadow_pictures[key] = (picture, -area.left(), -area.top(), area.right() + 1 - side,
                                     area.bottom() + 1 - side)
    return found


def _no_shadows() -> bool:
    """No card shadows on a PC with little memory (core/pacing.py low_memory): each size is a picture kept in
    memory, and on a 4 GB PC pop-ups painting theirs were in 12.6 s and 7.5 s waits for the disk (Mikedog151,
    2026-11-25). The cards keep their edge."""
    from sprigcast.core import pacing

    return pacing.low_memory()


def warm_card_shadow(window) -> None:
    """Once, just after start: make the small shadow picture. The first pop-up with a card made it as it opened, and
    making it is Qt's graphics scene and blur for the first time in the run (their types and enums made on the spot):
    69 ms and a late frame on the first Garden check while live (PC 2026-11-19). The same one picture every pop-up
    uses, so nothing extra is kept."""
    try:
        if not _no_shadows():
            _shadow_picture(window.devicePixelRatioF(), PANEL)
    except Exception:  # noqa: BLE001 - a warm-up only: the first pop-up makes it then
        pass


def shadow_pieces(w: int, h: int, left: int, top: int, right: int, bottom: int) -> list[tuple]:
    """Nine (target, source) rectangles (x, y, w, h each; the target from the card's top left, the source in the
    small picture, both in the card's own units): corners copied as they are, edges and middle stretched."""
    corner = min(SHADOW_CORNER, w // 2, h // 2)
    side = _SHADOW_CARD
    xs = ((-left, left + corner, 0, left + corner),  # (target x, width, source x, source width)
          (corner, w - 2 * corner, left + corner, side - 2 * corner),
          (w - corner, corner + right, left + side - corner, corner + right))
    ys = ((-top, top + corner, 0, top + corner),
          (corner, h - 2 * corner, top + corner, side - 2 * corner),
          (h - corner, corner + bottom, top + side - corner, corner + bottom))
    return [((tx, ty, tw, th), (sx, sy, sw, sh)) for i, (ty, th, sy, sh) in enumerate(ys)
            for j, (tx, tw, sx, sw) in enumerate(xs) if tw > 0 and th > 0 and not (i == 1 and j == 1)]
    # (the middle piece is left out: the card covers it. Stretched over a big window's whole card, it was most of
    # the 380-647 ms Filters took to paint its shadow on the 2018 MacBook Pro, Dew row 216, build 36)


_shadows_put_together: dict[tuple, tuple] = {}
SHADOWS_KEPT = 6


def card_shadow(w: int, h: int, ratio: float, colour: str) -> tuple:
    """(picture, left, top): a w x h card's whole shadow, put together from the small picture's nine pieces (no
    blurring) the first time a size is asked for, and kept for the last few sizes. Painting the nine pieces each
    time was a dozen calls into Qt per paint, each handing Python's lock over and waiting for it back while live;
    this way a paint is one."""
    key = (w, h, ratio, colour)
    found = _shadows_put_together.get(key)
    if found is not None:
        return found
    from PySide6.QtGui import QPixmap

    picture, left, top, right, bottom = _shadow_picture(ratio, colour)
    whole = QPixmap(round((w + left + right) * ratio), round((h + top + bottom) * ratio))
    whole.fill(Qt.GlobalColor.transparent)
    painter = QPainter(whole)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for (tx, ty, tw, th), (sx, sy, sw, sh) in shadow_pieces(w, h, left, top, right, bottom):
        painter.drawPixmap(QRectF((left + tx) * ratio, (top + ty) * ratio, tw * ratio, th * ratio), picture,
                           QRectF(sx * ratio, sy * ratio, sw * ratio, sh * ratio))
    painter.end()
    whole.setDevicePixelRatio(ratio)
    if len(_shadows_put_together) >= SHADOWS_KEPT:  # pop-ups that grow: the oldest go
        _shadows_put_together.pop(next(iter(_shadows_put_together)))
    found = _shadows_put_together[key] = (whole, -left, -top)
    return found


# A card this big paints its shadow's edges straight on rather than putting a whole picture together for its size.
# Was 700 x 450: the Transitions pop-up (under that, and growing page by page) put a new whole picture together for
# each size and froze 412 ms on the 2018 MacBook Pro (Dew, build 38, SC-6L7MSM).
BIG_CARD = 360 * 300


def paint_card_shadow(window, card) -> None:
    """From a pop-up's paintEvent: the soft shadow under its card (see CARD_SHADOW). A big window's card paints the
    shadow's eight edge pieces from the small picture: putting a whole picture together for each size it took as it
    opened was 2400x1600 pixels a time at 2x, 380-647 ms on the 2018 MacBook Pro (Dew row 216, build 36). Its paints
    are few (it isn't redrawn with the canvases), so the handful of calls into Qt costs nothing that matters."""
    rect = card.geometry().getRect()
    x, y, w, h = rect
    if w <= 0 or h <= 0 or _no_shadows():
        return
    ratio = window.devicePixelRatioF()
    if w * h >= BIG_CARD:
        picture, left, top, right, bottom = _shadow_picture(ratio, PANEL)
        painter = QPainter(window)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for (tx, ty, tw, th), (sx, sy, sw, sh) in shadow_pieces(w, h, left, top, right, bottom):
            painter.drawPixmap(QRectF(x + tx, y + ty, tw, th), picture,
                               QRectF(sx * ratio, sy * ratio, sw * ratio, sh * ratio))
        painter.end()
        return
    picture, left, top = card_shadow(w, h, ratio, PANEL)
    painter = QPainter(window)
    painter.drawPixmap(x + left, y + top, picture)
    painter.end()


# A fixed-width font that this system has: asking a Mac for Consolas made Qt search every font and log "Populating
# font family aliases" (Dew row 173, 2026-12-02).
from sprigcast.core import system_fonts as _system_fonts  # noqa: E402

MONO_FAMILY = _system_fonts.mono()
MONO_CSS = f"font-family: '{MONO_FAMILY}', monospace;"



_spare_holder = None


def spare_holder():
    """A hidden widget that is never shown: where a widget waiting for deleteLater goes instead of having no parent
    (a parentless widget becomes its own window if anything shows it; Ubuntu stray window, Dew's V1 check row 15).
    Its children go with it when SprigCast closes."""
    global _spare_holder
    from PySide6.QtWidgets import QWidget

    try:
        if _spare_holder is not None:
            _spare_holder.objectName()  # still there (raises once Qt has deleted it)
            return _spare_holder
    except RuntimeError:
        pass
    _spare_holder = QWidget()
    _spare_holder.setObjectName("spareHolder")
    _spare_holder.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    _spare_holder.hide()
    return _spare_holder


# (restyle.py, user 2026-12-04) what each helper is asked for is kept, so a new theme can be painted in place
from sprigcast.app import style_calls as _style_calls  # noqa: E402

_style_calls.wrap_module(sys.modules[__name__])
