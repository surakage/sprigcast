"""What a viewer may type to change a light (user 2026-12-20: "a reward they type the color in and change the light
to that color"): a colour's name, a #hex colour, or a white (warm, cool, daylight, 4000K).

    words("hot pink")  -> ("color", "#ff69b4")
    words("#0f0")      -> ("color", "#00ff00")
    words("warm")      -> ("kelvin", 2900)        (kept in each light's own range later)
    words("4000k")     -> ("kelvin", 4000)
    words("black")     -> None                    (a light can't show black; nor anything unknown)

A colour is always shown at full strength: brightness stays the streamer's, so no one can make the light dark.
"""

from __future__ import annotations

import random
import re

from sprigcast.light_kinds.base import hex_hs, hs_hex

# Friendly names viewers are likely to type (CSS names plus a few streamers use). One word or two; spaces,
# dashes and case don't matter.
NAMES = {
    "red": "#ff0000", "crimson": "#dc143c", "scarlet": "#ff2400", "ruby": "#e0115f", "cherry": "#de3163",
    "orange": "#ff8000", "amber": "#ffbf00", "tangerine": "#f28500", "peach": "#ffcba4", "coral": "#ff7f50",
    "salmon": "#fa8072", "yellow": "#ffff00", "gold": "#ffd700", "lemon": "#fff44f", "lime": "#bfff00",
    "green": "#00ff00", "mint": "#3eb489", "emerald": "#50c878", "forest": "#228b22", "olive": "#808000",
    "teal": "#008080", "cyan": "#00ffff", "aqua": "#00ffff", "turquoise": "#40e0d0", "sky": "#87ceeb",
    "skyblue": "#87ceeb", "lightblue": "#add8e6", "blue": "#0000ff", "navy": "#000080", "royalblue": "#4169e1",
    "cobalt": "#0047ab", "indigo": "#4b0082", "violet": "#8f00ff", "purple": "#8000ff", "lavender": "#b57edc",
    "lilac": "#c8a2c8", "magenta": "#ff00ff", "fuchsia": "#ff00ff", "pink": "#ff6eb4", "hotpink": "#ff69b4",
    "rose": "#ff007f", "bubblegum": "#ffc1cc", "maroon": "#800000", "brown": "#a0522d", "chocolate": "#d2691e",
    "sunset": "#ff5e3a", "slime": "#7cfc00", "neon": "#39ff14", "ice": "#d6ecff", "blood": "#8a0303",
    "sprig": "#4fd88f", "sloth": "#c49a6c",
}
WHITES = {"white": 4800, "warm": 2900, "warmwhite": 2900, "candle": 2000, "soft": 3200, "neutral": 4500,
          "daylight": 5600, "cool": 6500, "coolwhite": 6500, "cold": 7000}
SAMPLE = ("red", "blue", "purple", "pink", "green", "#ff8800", "warm", "cool")  # what a reply suggests
_HEX = re.compile(r"^#?([0-9a-f]{6}|[0-9a-f]{3})$")
_KELVIN = re.compile(r"^(\d{4,5})\s*k?$")


def plain(text: str) -> str:
    return re.sub(r"[\s_\-']+", "", str(text or "").strip().lower())


def words(text: str) -> tuple[str, object] | None:
    """("color", "#rrggbb"), ("kelvin", K) or None when it isn't a light colour."""
    said = plain(text)[:40]
    if not said:
        return None
    if said in ("random", "surprise", "rainbow", "any"):
        return "color", hs_hex(random.randrange(360), 100)
    if said in NAMES:
        return "color", NAMES[said]
    if said in WHITES:
        return "kelvin", WHITES[said]
    match = _HEX.match(said)
    if match:
        digits = match.group(1)
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        return _shown("#" + digits)
    match = _KELVIN.match(said)
    if match and 1000 <= int(match.group(1)) <= 10000:
        return "kelvin", int(match.group(1))
    return None


def _shown(color: str) -> tuple[str, object] | None:
    """A typed #hex at full strength; a grey (no colour in it) is white light, and black is refused."""
    if color == "#000000":
        return None
    hue, saturation = hex_hs(color)
    if saturation < 8:
        return "kelvin", WHITES["white"]
    return "color", hs_hex(hue, saturation)
