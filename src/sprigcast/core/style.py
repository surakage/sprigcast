"""One look system for the cards plugins draw (Now playing, Chat, Local time, Countdown, Stream timer...).

Every styled plugin gets the same Style tab in its settings, filled from the keys it lists in its defaults:

    text_color, card_color, accent_color   colours ("#rrggbb" or "#rrggbbaa"; ending in 00 is see-through)
    font                                   a font family ("" = SprigCast's own, Nunito)
    text_scale                             text size in % of the plugin's own (50 to 200)
    corners                                "round", "leaf" (two big corners, two small) or "square"
    show_*                                 parts to show or hide (show_date, show_dot...)
    custom_look                            the power-user box, below

Custom look is a short list of `name: value` lines, like CSS. It only changes how a plugin looks: it is read,
never run, and a line it doesn't understand is skipped (and named under the box) so the plugin falls back to
its own look for that part. It can never crash or freeze a plugin.

    text: #fff8e7          card: #10201880         accent: pink
    font: Comic Sans MS    size: 120%              corners: leaf      (or a number: 0 to 60)
    border: 3 #ffffff      shadow: on              hide: date, dot    show: dot

More lines (user 2026-12-04: "allow streamers to edit the same extent so they can create their own unique
version", as far as the Night Canopy CSS went, and "not just for pixels": any look, round, glassy, neon, plain):

    corners: pixel 6       stepped corners, two 6 px steps, like pixel art
    inner: 6 #0b1a12       a second ring just inside the border
    glow: 10 #4fc3f7       a soft glow around the card in a colour (shadow stays the dark drop)
    label: #4fc3f7         the small words' colour (label, date, line)
    digits-shadow: pixel #0b1a12   a hard outline and drop under the big words (or soft, glow #ff3df2, or off)
    gradient: #2a1b3d #0b0614      the card's fill from top to bottom (instead of its colour lightened at the top)
    bar: blocks 18 6       the countdown bar: vine (with its leaf), solid, or blocks W px wide with G px gaps
    bar-track: #183526     the bar's empty part
    hide: leaf             keep the vine, drop its leaf tip

A font file (.ttf/.otf) can be used without installing it (font_file, Style tab "Add font file..."): it is
copied into SprigCast's Fonts folder and loaded for SprigCast only. Looks (LOOKS) are ready-made sets of these;
"Save as my look" keeps a streamer's own for every plugin (my_looks()).

A plugin reads its look once per settings change (resolve(settings, base) is cached), so styling costs
nothing per frame: the look is part of the key that decides when the card is drawn again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from sprigcast.core import system_fonts

CORNERS = (("round", "Round"), ("square", "Square"))  # (user 2026-12-09) Leaf dropped: a saved "leaf" is Round
CORNER_NAMES = {key for key, _ in CORNERS}

FONTS = ("Nunito", *system_fonts.choices())  # the Font box's short list: this system's own fonts
# Font names to Windows font files, for plugins that draw with Pillow (the chat box) rather than Qt.
FONT_FILES = {"arial": "arial.ttf", "bahnschrift": "bahnschrift.ttf", "calibri": "calibri.ttf",
              "cascadia code": "CascadiaCode.ttf", "comic sans ms": "comic.ttf", "consolas": "consola.ttf",
              "georgia": "georgia.ttf", "impact": "impact.ttf", "nunito": "", "segoe print": "segoepr.ttf",
              "segoe ui": "segoeui.ttf", "tahoma": "tahoma.ttf", "times new roman": "times.ttf",
              "trebuchet ms": "trebuc.ttf", "verdana": "verdana.ttf"}
OWN_FONT = ["Nunito", *system_fonts.sans()]  # SprigCast's, then this system's own (core/system_fonts.py)

# The keys that go on the Style tab of a plugin's settings (show_* ones too).
STYLE_KEYS = ("text_color", "card_color", "accent_color", "bubble_color", "background_color", "outline_color",
              "font", "font_file", "text_scale", "corners", "custom_look", "chat_look",
              # Live captions' look (store/live_captions.py CAPTION_STYLES)
              "caption_style", "word_color", "word_on", "word_fill", "text_outline", "text_shadow", "box_opacity",
              "font_weight", "corner_sizes", "bar_color", "text_scale_tall")

MOST_LOOK = 4000  # characters read from a custom look; the rest is ignored
MOST_RULES = 64
MOST_SKIPPED = 5  # problems named under the box

NAMED = {
    "black": "#000000", "white": "#ffffff", "red": "#e5484d", "pink": "#ff7eb6", "orange": "#ff9a3c",
    "yellow": "#ffd23f", "gold": "#f5c542", "green": "#4fd88f", "mint": "#9ff0c4", "teal": "#2ec4b6",
    "blue": "#4a9eff", "navy": "#1b2a4a", "purple": "#9b6bff", "violet": "#b48cff", "brown": "#8a5a3b",
    "grey": "#8b9a92", "gray": "#8b9a92", "cream": "#fff8e7", "transparent": "#00000000", "none": "#00000000",
}

# What a custom look's names mean (CSS's names work too).
ALIASES = {
    "text": "text", "color": "text", "colour": "text", "text-color": "text", "text-colour": "text",
    "card": "card", "background": "card", "background-color": "card", "bg": "card",
    "accent": "accent", "accent-color": "accent",
    "font": "font", "font-family": "font", "family": "font",
    "size": "size", "font-size": "size", "text-size": "size",
    "corners": "corners", "corner": "corners", "border-radius": "corners", "radius": "corners",
    "border": "border", "outline": "border",
    "shadow": "shadow", "box-shadow": "shadow",
    "hide": "hide", "show": "show",
    "inner": "inner", "inner-border": "inner", "ring": "inner",
    "glow": "glow",
    "label": "label", "label-color": "label", "label-colour": "label", "small-color": "label", "small-colour": "label",
    "big-color": "text", "big-colour": "text",
    "opacity": "opacity",
    "big-font": "big-font", "small-font": "small-font",
    "big-weight": "big-weight", "font-weight": "big-weight", "weight": "big-weight", "small-weight": "small-weight",
    "big-italic": "big-italic", "font-style": "big-italic", "italic": "big-italic", "small-italic": "small-italic",
    "big-spacing": "big-spacing", "small-spacing": "small-spacing", "letter-spacing": "spacing", "spacing": "spacing",
    "big-case": "big-case", "small-case": "small-case", "text-transform": "case", "case": "case",
    "align": "align", "text-align": "align",
    "big-outline": "big-outline", "text-stroke": "big-outline", "-webkit-text-stroke": "big-outline",
    "big-shadow": "digits", "big-glow": "big-glow", "text-glow": "big-glow",
    "badge-position": "badge-side", "badge-side": "badge-side",
    "small-position": "small-position", "label-position": "small-position",
    "bar-color": "bar-color", "bar-colour": "bar-color",
    "bar-ends": "bar-ends", "bar-position": "bar-position",
    "padding": "padding",
    "card-image": "card-image", "background-image": "card-image", "image": "card-image", "frame": "card-image",
    "digits-shadow": "digits", "text-shadow": "digits", "digits": "digits",
    "badge": "badge",
    "bar": "bar", "progress": "bar",
    "bar-track": "track", "track": "track",
    "eyebrow": "eyebrow", "top-line": "eyebrow", "eyebrow-color": "eyebrow", "eyebrow-colour": "eyebrow",
    "rivets": "rivets", "studs": "rivets",
    "season": "season", "holiday": "season", "theme": "season",
    "scene": "scene",
    "gradient": "gradient", "background-gradient": "gradient", "fill": "gradient",
}
BADGES = ("round", "square", "off")
BARS = ("vine", "solid", "line", "thick", "blocks", "dots", "ring")
WEIGHTS = {"thin": 100, "light": 300, "normal": 400, "regular": 400, "medium": 500, "semibold": 600, "bold": 700,
           "extrabold": 800, "black": 900, "heavy": 900}


@dataclass(frozen=True)
class Style:
    text: str = "#f2f7f3ff"
    card: str = "#151c19e0"
    accent: str = "#4fd88fff"
    font: str = ""  # "" = SprigCast's own
    scale: float = 1.0
    corners: str = "round"
    radius: float | None = None  # a custom look's exact corner size (box units); None = the plugin's own
    border_width: float = 0.0
    border_color: str = "#ffffff16"
    shadow: bool = False
    hidden: frozenset = field(default_factory=frozenset)  # parts a custom look hid
    shown: frozenset = field(default_factory=frozenset)  # parts a custom look showed
    problems: tuple = ()  # custom look lines that were skipped
    pixel: float = 0.0  # corners "pixel": each step's size
    inner_width: float = 0.0
    inner_color: str = "#00000000"
    glow_radius: float = 0.0
    glow_color: str = "#00000000"
    label: str | None = None  # the small words' colour; None = the plugin's own
    digits: str = "off"  # the big words' shadow: off, soft or pixel
    digits_color: str = "#000000ff"
    badge: str = "round"
    bar: str = "vine"
    bar_block: float = 18.0
    bar_gap: float = 6.0
    bar_track: str | None = None
    gradient: tuple | None = None  # (from, to, angle) card fill; angle as CSS: 180 = top to bottom
    font_file: str = ""  # a .ttf/.otf used without installing it
    corner_each: tuple | None = None  # (top left, top right, bottom right, bottom left) corner sizes
    border_style: str = "solid"  # solid, dashed, dotted or double
    border_gradient: tuple | None = None  # (from, to) along the border
    shadow_spec: tuple | None = None  # (x, y, blur, colour): "shadow: 0 6 12 #000000aa"
    opacity: float = 1.0
    big_gradient: tuple | None = None  # (from, to): the big words in a gradient
    big_font: str = ""
    small_font: str = ""
    big_weight: int | None = None
    small_weight: int | None = None
    big_italic: bool = False
    small_italic: bool = False
    big_spacing: float | None = None
    small_spacing: float | None = None
    big_case: str = ""  # upper, lower or "" (as typed)
    small_case: str = ""
    align: str = "center"
    big_outline: tuple | None = None  # (width, colour)
    badge_side: str = "left"
    small_position: str = ""  # top, bottom, or "" (the plugin's own)
    bar_color: str | None = None
    bar_gradient: tuple | None = None
    bar_ends: str = ""  # round, square, or "" (the bar's own)
    bar_position: str = "under"  # under the words, or top (above them)
    padding: float = 0.0  # extra room each side of the words
    card_image: str = ""  # a picture inside the card (a frame PNG, a texture)
    card_image_fit: str = "cover"  # cover, tile or stretch
    eyebrow: str | None = None  # the top line's colour ("AD BREAK"); None: the label colour, else the accent
    rivets: str | None = None  # (Village Post, from StreamBridge's noticeboard) brass studs in the corners
    season: str | None = None  # a seasonal or holiday look (core/seasons.py id, or "auto" by the calendar)
    scene: str = ""  # a built-in look's own ring and scene on the medallion card (core/medal_art.py): "canopy"
    # (cards have no icon: user 2026-12-04 "remove the icons", "dont switch remove")

    @property
    def key(self) -> tuple:
        """Everything that changes the picture, for a card's "draw again?" key."""
        return (self.text, self.card, self.accent, self.font, self.scale, self.corners, self.radius,
                self.border_width, self.border_color, self.shadow, self.hidden, self.shown, self.pixel,
                self.inner_width, self.inner_color, self.glow_radius, self.glow_color, self.label, self.digits,
                self.digits_color, self.badge, self.bar, self.bar_block, self.bar_gap, self.bar_track,
                self.gradient, self.font_file, self.corner_each, self.border_style, self.border_gradient,
                self.shadow_spec, self.opacity, self.big_gradient, self.big_font, self.small_font, self.big_weight,
                self.small_weight, self.big_italic, self.small_italic, self.big_spacing, self.small_spacing,
                self.big_case, self.small_case, self.align, self.big_outline, self.badge_side, self.small_position,
                self.bar_color, self.bar_gradient, self.bar_ends, self.bar_position, self.padding,
                self.card_image, self.card_image_fit, self.eyebrow, self.rivets, self.season, self.scene)

    def shows(self, part: str, settings: dict[str, Any] | None = None, default: bool = True) -> bool:
        """Whether a part (date, dot, label...) is drawn: the custom look wins, then show_<part>, then default."""
        if part in self.hidden:
            return False
        if part in self.shown:
            return True
        if settings is not None and f"show_{part}" in settings:
            return bool(settings[f"show_{part}"])
        return default

    def families(self, font: str | None = None) -> list[str]:  # noqa: C901
        """The fonts to draw with, first that's there wins: font (a part's own, big-font/small-font), the look's
        font file, the look's font, SprigCast's own."""
        if font:
            return [brand_font(font) or font, *self.families()]
        main = brand_font(self.font) or self.font
        own = [main, *OWN_FONT] if main and main != "Nunito" else list(OWN_FONT)
        asked = {(brand_font(f) or f).lower() for f in (self.font, self.big_font, self.small_font)}
        for name in asked & BUNDLED_FONTS.keys():  # a brand's title font can be a bundled one too
            bundled_family(name)  # ships with SprigCast (OFL): loaded the first time it's asked for
        loaded = file_family(self.font_file) if self.font_file else ""
        return [loaded, *own] if loaded else own

    def px(self, size: float) -> int:
        """A font size in pixels, at the chosen text size."""
        return max(4, round(size * self.scale))

    def corner(self, radius: float, height: float | None = None) -> float:
        """The plugin's corner size, or the custom look's (never more than half the card's height)."""
        r = radius if self.radius is None else self.radius
        if self.corners == "square" and self.radius is None:
            r = min(r, 4.0)
        return min(r, height / 2) if height else r


# Colours -------------------------------------------------------------------------------------------------

_HEX = re.compile(r"#?([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_RGB = re.compile(r"rgba?\(\s*([\d.]+%?)\s*,\s*([\d.]+%?)\s*,\s*([\d.]+%?)\s*(?:,\s*([\d.]+%?)\s*)?\)", re.I)


def colour(text: Any) -> str | None:
    """A colour as "#rrggbbaa" (lower case), or None if it isn't one. Never raises."""
    if not isinstance(text, str):
        return None
    text = text.strip().lower()
    if text in NAMED:
        text = NAMED[text]
    elif text.startswith("brand") or text in _brand_names():
        text = brand().get("colors", {}).get(text, text)  # the streamer's Brand kit colours, by name
    m = _HEX.fullmatch(text)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        return "#" + (h + "ff" if len(h) == 6 else h).lower()
    m = _RGB.fullmatch(text)
    if m:
        def part(v: str, top: float) -> int | None:
            n = float(v[:-1]) * top / 100 if v.endswith("%") else float(v)
            return round(n) if 0 <= n <= top else None

        try:
            rgb = [part(v, 255) for v in m.groups()[:3]]
            alpha = m.group(4)
            if alpha is None:
                a = 255
            elif alpha.endswith("%"):
                a = part(alpha, 255)
            else:
                a = round(float(alpha) * 255) if float(alpha) <= 1 else None
        except ValueError:
            return None
        if None in rgb or a is None:
            return None
        return "#{:02x}{:02x}{:02x}{:02x}".format(*rgb, a)
    return None


def _setting_colour(settings: dict[str, Any], key: str, fallback: str) -> str:
    return colour(settings.get(key)) or colour(fallback) or "#ffffffff"


# Custom look ---------------------------------------------------------------------------------------------

_FONT_NAME = re.compile(r"[A-Za-z0-9 ._'-]{1,64}")
_PART = re.compile(r"[a-z][a-z0-9_]{0,23}")


@lru_cache(maxsize=64)
def parse_look(text: str) -> tuple[dict[str, Any], tuple[str, ...]]:
    """A custom look's rules as {name: value}, and the lines it skipped (with why). Never raises."""
    rules: dict[str, Any] = {}
    skipped: list[str] = []
    try:
        text = str(text or "")[:MOST_LOOK]
        text = re.sub(r"/\*.*?(\*/|$)", " ", text, flags=re.S)  # /* comments */
        text = re.sub(r"[^{};:\n]*\{", "\n", text).replace("}", "\n")  # ".clock { ... }": just the lines inside
        lines = [part for line in text.splitlines() for part in line.split(";")]
        for raw in lines[: MOST_RULES * 4]:
            line = raw.split("//", 1)[0].strip()
            if not line:
                continue
            if len(rules) >= MOST_RULES:
                break
            if ":" not in line:
                skipped.append(f"{line[:30]}: needs a colon")
                continue
            name, value = (s.strip() for s in line.split(":", 1))
            what = ALIASES.get(name.lower())
            if what is None:
                skipped.append(f"{name[:30]}: not a look setting")
                continue
            value = value.removesuffix("!important").strip().strip("'\"")
            gradient_word = value.lower().startswith(("gradient", "linear-gradient"))
            if gradient_word and what in ("card", "text", "border", "bar-color"):
                what = {"card": "gradient", "text": "big-gradient", "border": "border-gradient",
                        "bar-color": "bar-gradient"}[what]
            got = _rule(what, value)
            if got is None:
                skipped.append(f"{name[:30]}: {value[:30] or 'empty'} isn't understood")
                continue
            if what in ("hide", "show"):
                rules[what] = rules.get(what, frozenset()) | got
            elif what in ("spacing", "case"):  # both texts at once
                rules[f"big-{what}"] = rules[f"small-{what}"] = got
            else:
                rules[what] = got
    except Exception as exc:  # noqa: BLE001 (a look can't break a plugin: use what was read)
        skipped.append(f"stopped reading: {exc.__class__.__name__}")
    return rules, tuple(skipped)


def _gradient(v: str, with_width: bool = False, with_angle: bool = False):
    """ "gradient #a #b [angle]" or CSS's linear-gradient(180deg, #a, #b): (a, b, angle), or (width, a, b) for a
    border ("gradient 3 #a #b"). None if it isn't one."""
    text = re.sub(r"linear-gradient\(|gradient|\)", " ", v.lower()).replace(",", " ")
    text = text.replace("to bottom", "180deg").replace("to right", "90deg").replace("to top", "0deg") \
        .replace("to left", "270deg")
    cols, nums = [], []
    for word in text.split():
        if colour(word):
            cols.append(colour(word))
        elif re.fullmatch(r"-?\d+(?:\.\d+)?(deg|px)?", word):
            nums.append(float(re.sub(r"(deg|px)$", "", word)))
        else:
            return None
    if len(cols) != 2:
        return None
    if with_width:
        return (min(12.0, nums[0]) if nums else 2.0, *cols)
    if with_angle:
        return (*cols, nums[0] % 360 if nums else 180.0)
    return tuple(cols) if not nums else None


def _rule(what: str, value: str) -> Any:
    v = value.strip()
    if what in ("text", "card", "accent"):
        return colour(v)
    if what == "font":
        name = v.split(",")[0].strip().strip("'\"")
        return name if _FONT_NAME.fullmatch(name) else None
    if what == "size":
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(%|x|em)?", v.lower())
        if not m:
            return None
        n = float(m.group(1))
        n = n / 100 if m.group(2) == "%" or (m.group(2) is None and n > 4) else n
        return n if 0.5 <= n <= 2.0 else None
    if what == "corners":
        low = v.lower()
        if low in CORNER_NAMES:
            return low
        m = re.fullmatch(r"(pixel(?:ated)?|cut|angled?)(?:\s+(\d+(?:\.\d+)?)\s*(?:px)?)?", low)
        if m:
            kind = "pixel" if m.group(1).startswith("pixel") else "cut"
            return (kind, min(24.0 if kind == "pixel" else 60.0, max(1.0, float(m.group(2) or (6 if kind == "pixel" else 16)))))
        words = low.replace("px", " ").split()
        if len(words) == 4 and all(re.fullmatch(r"\d+(?:\.\d+)?", w) for w in words):
            return ("each", tuple(min(60.0, float(w)) for w in words))
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(px)?", low)
        return min(60.0, float(m.group(1))) if m else None
    if what == "border":
        low = v.lower()
        if low in ("none", "off", "0", "no"):
            return (0.0, None, "solid")
        width, col, kind = None, None, "solid"
        for word in low.replace("px", " ").split():
            if word in ("solid", "dashed", "dotted", "double"):
                kind = word
                continue
            if re.fullmatch(r"\d+(?:\.\d+)?", word) and width is None:
                width = min(12.0, float(word))
            elif colour(word):
                col = colour(word)
            else:
                return None
        return (2.0 if width is None else width, col, kind)
    if what == "shadow":
        low = v.lower()
        words = low.replace("px", " ").split()
        if 3 <= len(words) <= 4 and all(re.fullmatch(r"-?\d+(?:\.\d+)?", w) for w in words[:-1]) \
                and colour(words[-1]):  # X Y [blur] colour
            nums = [max(-30.0, min(30.0, float(w))) for w in words[:-1]]
            return (nums[0], nums[1], abs(nums[2]) if len(nums) == 3 else 0.0, colour(words[-1]))
        if low in ("on", "yes", "true", "1"):
            return True
        if low in ("off", "no", "false", "0", "none"):
            return False
        return True if re.fullmatch(r"[\w\s#.,()%-]+", low) else None  # a CSS box-shadow: just "on"
    if what in ("inner", "glow"):
        low = v.lower()
        if low in ("none", "off", "0", "no"):
            return (0.0, None)
        width, col = None, None
        for word in low.replace("px", " ").split():
            if re.fullmatch(r"\d+(?:\.\d+)?", word) and width is None:
                width = min(12.0 if what == "inner" else 24.0, float(word))
            elif colour(word):
                col = colour(word)
            else:
                return None
        return (width if width is not None else (3.0 if what == "inner" else 10.0), col)
    if what in ("label", "track", "eyebrow", "rivets"):
        return colour(v)
    if what == "scene":
        low = v.strip().lower()
        return low if low in SCENES else None
    if what == "season":
        from sprigcast.core import seasons

        low = v.strip().lower().replace("'", "").replace(" ", "-")
        low = {"valentines-day": "valentines", "valentine": "valentines", "veterans-day": "veterans",
               "black-history-month": "black-history", "autumn": "fall", "seasonal": "auto"}.get(low, low)
        return low if low == seasons.AUTO or low in seasons.SEASONS else None
    if what == "digits":
        words = v.lower().replace("px", " ").split()
        if len(words) >= 2 and all(re.fullmatch(r"-?\d+(?:\.\d+)?", w) for w in words[:-1]) and colour(words[-1]) \
                and len(words) in (3, 4):  # CSS: X Y [blur] colour
            nums = [max(-20.0, min(20.0, float(w))) for w in words[:-1]]
            x, y, blur = nums[0], nums[1], abs(nums[2]) if len(nums) == 3 else 0.0
            return (f"drop {x:g} {y:g} {blur:g}", colour(words[-1]))
        if not words or words[0] not in ("off", "none", "soft", "pixel", "glow"):
            return None
        kind = "off" if words[0] == "none" else words[0]
        col = colour(words[1]) if len(words) > 1 else "#000000ff"
        return (kind, col) if col and len(words) <= 2 else None
    if what in ("gradient", "big-gradient", "border-gradient", "bar-gradient"):
        return _gradient(v, with_width=what == "border-gradient", with_angle=what == "gradient")
    if what == "padding":
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(px)?(\s.*)?", v.lower())  # CSS's "12px 20px": the first is used
        return min(80.0, float(m.group(1))) if m else None
    if what == "card-image":
        words = re.sub(r"url\(\s*['\"]?|['\"]?\s*\)", " ", v).split()
        if not words:
            return None
        fit = "cover"
        if words[-1].lower() in ("cover", "tile", "stretch", "repeat"):
            fit = "tile" if words[-1].lower() == "repeat" else words[-1].lower()
            words = words[:-1]
        name = " ".join(words)
        if name.lower() in ("brand-logo", "brand-frame", "brand-background"):
            return (name.lower(), fit)
        if "://" in name or not name.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")):
            return None  # files on this computer only, never the internet
        return (name, fit)
    if what == "opacity":
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(%)?", v)
        if not m:
            return None
        n = float(m.group(1)) / (100 if m.group(2) or float(m.group(1)) > 1 else 1)
        return n if 0.05 <= n <= 1.0 else None
    if what in ("big-font", "small-font"):
        name = v.split(",")[0].strip().strip("'\"")
        return name if _FONT_NAME.fullmatch(name) else None
    if what in ("big-weight", "small-weight"):
        low = v.lower().replace("-", "").replace(" ", "")
        if low in WEIGHTS:
            return WEIGHTS[low]
        return int(low) if re.fullmatch(r"[1-9]00", low) else None
    if what in ("big-italic", "small-italic"):
        low = v.lower()
        return True if low in ("on", "yes", "italic", "oblique", "true") else \
            False if low in ("off", "no", "normal", "false") else None
    if what in ("spacing", "big-spacing", "small-spacing"):
        m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(px|em)?", v.lower())
        if not m:
            return 0.0 if v.lower() == "normal" else None
        n = float(m.group(1)) * (20 if m.group(2) == "em" else 1)
        return n if -10 <= n <= 40 else None
    if what in ("case", "big-case", "small-case"):
        low = v.lower().replace(" ", "")
        return {"upper": "upper", "uppercase": "upper", "lower": "lower", "lowercase": "lower", "astyped": "",
                "none": "", "normal": ""}.get(low)
    if what == "align":
        low = v.lower()
        return {"left": "left", "start": "left", "center": "center", "centre": "center", "middle": "center",
                "right": "right", "end": "right"}.get(low)
    if what == "big-outline":
        if v.lower() in ("none", "off", "0"):
            return (0.0, None)
        width, col = None, None
        for word in v.lower().replace("px", " ").split():
            if re.fullmatch(r"\d+(?:\.\d+)?", word) and width is None:
                width = min(12.0, float(word))
            elif colour(word):
                col = colour(word)
            else:
                return None
        return (width or 2.0, col or "#000000ff")
    if what == "big-glow":
        col = colour(v)
        return ("glow", col) if col else (("off", "#000000ff") if v.lower() in ("off", "none") else None)
    if what == "badge-side":
        low = v.lower()
        return low if low in ("left", "right") else None
    if what == "small-position":
        low = {"above": "top", "below": "bottom", "under": "bottom"}.get(v.lower(), v.lower())
        return low if low in ("top", "bottom") else None
    if what == "bar-color":
        return colour(v)
    if what == "bar-ends":
        low = v.lower()
        return low if low in ("round", "square") else None
    if what == "bar-position":
        low = {"bottom": "under", "under-text": "under", "below": "under", "above": "top"}.get(v.lower(), v.lower())
        return low if low in ("under", "top") else None
    if what == "badge":
        low = v.lower()
        low = "off" if low in ("none", "hide", "hidden") else "round" if low == "circle" else low
        return low if low in BADGES else None
    if what == "bar":
        words = v.lower().replace("px", " ").split()
        if not words or words[0] not in BARS:
            return None
        nums = words[1:]
        if len(nums) > 2 or not all(re.fullmatch(r"\d+(?:\.\d+)?", n) for n in nums):
            return None
        block = min(200.0, max(2.0, float(nums[0]))) if nums else 18.0
        gap = min(100.0, float(nums[1])) if len(nums) > 1 else 6.0
        return (words[0], block, gap)
    if what in ("hide", "show"):
        parts = {p.strip().lower().replace(" ", "_").removeprefix("show_") for p in v.split(",")}
        parts.discard("")
        return frozenset(parts) if parts and all(_PART.fullmatch(p) for p in parts) else None
    return None


# Resolving -----------------------------------------------------------------------------------------------

def resolve(settings: dict[str, Any], base: dict[str, Any] | None = None, calendar: bool = False) -> Style:
    """The look these settings ask for. base: the plugin's own defaults (its colours, corners). Never raises:
    anything that isn't valid falls back to the plugin's own look. calendar: the cards (core/cards.py): with
    nothing set they follow the season. Chat, captions and the ticker have looks of their own and stay as
    they were."""
    base = base or {}
    try:
        if not calendar and not str(settings.get("custom_look") or "").strip():
            return _resolve(_items({**settings, "custom_look": _CANOPY_GLASS}, base), _items(base, {}))
        return _resolve(_items(_today(settings, base), base), _items(base, {}))
    except Exception:  # noqa: BLE001
        return Style()


def _today(settings: dict[str, Any], base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Nothing set at all (every plugin's own look, "Seasonal (Auto)" in the list; user 2026-12-24 "seasonal
    variants and holidays ... as the default"): the season the calendar says, in its colours. A card colour
    picked by hand stays that colour. An older "season: auto" look is read by the calendar too."""
    look = str(settings.get("custom_look") or "")
    if not look.strip():
        card = str(settings.get("card_color") or "").strip().lower()
        own = colour(str((base or {}).get("card_color") or ""))
        full = colour(card) if card and card not in _OWN_CARDS else None
        full = None if full == own else full
        if full:  # a card colour picked by hand tints the card
            return {**settings, "custom_look": glass("#ffffff40", full, _darker(full))}
        from sprigcast.core import seasons

        now = seasons.resolve(seasons.AUTO)
        if now is None:
            return {**settings, "custom_look": NIGHT_CANOPY}
        picked = _season_look(now.id, now.card, now.edge, now.accent)
        return {**settings, **{k: picked[k] for k in ("card_color", "accent_color", "custom_look")}}
    if look.strip() in _NO_SCENE:  # a built-in look saved before the medallion card: its ring and scene
        return {**settings, "custom_look": _NO_SCENE[look.strip()]}
    if "season: auto" not in look:
        return settings
    from sprigcast.core import seasons

    now = seasons.resolve(seasons.AUTO)
    if now is None:
        return settings
    picked = _season_look(now.id, now.card, now.edge, now.accent)
    if look.strip() not in _AUTO_LOOKS:
        return settings  # changed by hand: kept as written
    return {**settings, **{k: picked[k] for k in ("card_color", "accent_color", "custom_look")}}


# the plugins' own card colours (their defaults): left as they are, the card is the Night Canopy glass
_OWN_CARDS = {"#151c19e0", "#151c19e8", "#151c19", "#0b1a12", "#0b1a12e6"}  # the plugins' own card colours


def accent_shows(settings: dict[str, Any], base: dict[str, Any] | None = None) -> bool:
    """Whether a card's own accent colour changes anything in these settings: in the seasonal look it doesn't (the
    season brings its own), so its row in the settings hides (Petal 12-31)."""
    one, other = (resolve({**settings, "accent_color": c}, base, calendar=True) for c in ("#ff0000", "#0000ff"))
    return one != other


def _darker(rgba: str) -> str:
    """The glass's lower half: the same colour a third darker."""
    r, g, b = (int(rgba[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{int(c * 0.66):02x}" for c in (r, g, b)) + rgba[7:9]


def _items(settings: dict[str, Any], base: dict[str, Any]) -> tuple:
    keys = ("text_color", "card_color", "accent_color", "font", "font_file", "text_scale", "corners", "custom_look")
    return tuple((k, _hashable(settings.get(k, base.get(k)))) for k in keys)


def _hashable(value: Any) -> Any:
    return value if isinstance(value, (str, int, float, bool, type(None))) else str(value)


@lru_cache(maxsize=128)
def _resolve(items: tuple, base_items: tuple) -> Style:
    s, b = dict(items), dict(base_items)
    own = Style()
    text = _setting_colour(s, "text_color", b.get("text_color") or own.text)
    card = _setting_colour(s, "card_color", b.get("card_color") or own.card)
    accent = _setting_colour(s, "accent_color", b.get("accent_color") or own.accent)
    font = str(s.get("font") or "").strip()
    font = font if _FONT_NAME.fullmatch(font or "-") and not font.lower().endswith((".ttf", ".otf")) else ""
    try:
        scale = min(2.0, max(0.5, float(s.get("text_scale") or 100) / 100))
    except (TypeError, ValueError):
        scale = 1.0
    corners = str(s.get("corners") or b.get("corners") or "round").lower()
    corners = corners if corners in CORNER_NAMES or corners in ("pixel", "cut") else "round"
    radius, border_w, border_c, shadow = None, 0.0, own.border_color, False
    hidden: frozenset = frozenset()
    shown: frozenset = frozenset()
    rules, problems = parse_look(str(s.get("custom_look") or ""))
    text = rules.get("text", text)
    card = rules.get("card", card)
    accent = rules.get("accent", accent)
    font = rules.get("font", font)
    scale = rules.get("size", scale)
    pixel, corner_each = 0.0, None
    if corners == "pixel":  # a Looks preset's corners setting, before any custom look line
        corners, pixel = "pixel", 6.0
    if corners == "square" and isinstance(rules.get("corners"), (int, float)):
        rules.pop("corners")  # (2026-12-09) Square on the Text tab wins over a look's round "corners: 32"
    if "corners" in rules:
        if isinstance(rules["corners"], str):
            corners = rules["corners"]
        elif isinstance(rules["corners"], tuple):
            corners, pixel = rules["corners"]
            if corners == "each":
                corner_each, pixel = pixel, 0.0
        else:
            radius = rules["corners"]
            corners = "square" if radius == 0 else "round"
    border_style = "solid"
    if "border" in rules:
        border_w, col, border_style = rules["border"]
        border_c = col or text
    border_gradient = None
    if "border-gradient" in rules:
        border_w, *border_gradient = rules["border-gradient"]
        border_gradient = tuple(border_gradient)
    shadow = rules.get("shadow", shadow)
    shadow_spec = shadow if isinstance(shadow, tuple) else None
    shadow = bool(shadow) and shadow_spec is None
    hidden = rules.get("hide", hidden)
    badge = rules.get("badge", "round")
    if badge == "off":
        hidden, badge = hidden | {"badge"}, "round"
    shown = rules.get("show", shown) - hidden
    inner_w, inner_c = rules.get("inner", (0.0, None))
    glow_r, glow_c = rules.get("glow", (0.0, None))
    digits, digits_c = rules.get("digits", rules.get("big-glow", ("off", "#000000ff")))
    bar, block, gap = rules.get("bar", ("vine", 18.0, 6.0))
    font_file = str(s.get("font_file") or "").strip()
    font_file = font_file if font_file.lower().endswith((".ttf", ".otf")) else ""
    return Style(text=text, card=card, accent=accent, font=font, scale=scale, corners=corners, radius=radius,
                 border_width=border_w, border_color=border_c, shadow=shadow, hidden=hidden, shown=shown,
                 problems=problems, pixel=pixel, inner_width=inner_w, inner_color=inner_c or card,
                 glow_radius=glow_r, glow_color=glow_c or accent, label=rules.get("label"), digits=digits,
                 digits_color=digits_c, badge=badge, bar=bar, bar_block=block, bar_gap=gap,
                 bar_track=rules.get("track"), gradient=rules.get("gradient"), font_file=font_file,
                 corner_each=corner_each if corners == "each" else None, border_style=border_style,
                 border_gradient=border_gradient, shadow_spec=shadow_spec, opacity=rules.get("opacity", 1.0),
                 big_gradient=rules.get("big-gradient"), big_font=rules.get("big-font", ""),
                 small_font=rules.get("small-font", ""), big_weight=rules.get("big-weight"),
                 small_weight=rules.get("small-weight"), big_italic=rules.get("big-italic", False),
                 small_italic=rules.get("small-italic", False), big_spacing=rules.get("big-spacing"),
                 small_spacing=rules.get("small-spacing"), big_case=rules.get("big-case", ""),
                 small_case=rules.get("small-case", ""), align=rules.get("align", "center"),
                 big_outline=(rules["big-outline"] if rules.get("big-outline", (0, None))[0] else None),
                 badge_side=rules.get("badge-side", "left"), small_position=rules.get("small-position", ""),
                 bar_color=rules.get("bar-color"), bar_gradient=rules.get("bar-gradient"),
                 bar_ends=rules.get("bar-ends", ""), bar_position=rules.get("bar-position", "under"),
                 padding=rules.get("padding", 0.0),
                 card_image=brand_file(rules.get("card-image", ("", ""))[0]),
                 card_image_fit=rules.get("card-image", ("", "cover"))[1] or "cover",
                 eyebrow=rules.get("eyebrow"), rivets=rules.get("rivets"), season=rules.get("season"),
                 scene=rules.get("scene") or "")


def look_problems(text: str) -> list[str]:
    """What's wrong in a custom look, for the line under its box (empty: all of it is used)."""
    _, problems = parse_look(str(text or ""))
    out = list(problems[:MOST_SKIPPED])
    if len(problems) > MOST_SKIPPED:
        out.append(f"and {len(problems) - MOST_SKIPPED} more")
    return out


def is_style_key(key: str) -> bool:
    return key in STYLE_KEYS or key.startswith("show_")


def style_keys(defaults: Iterable[str]) -> list[str]:
    return [k for k in defaults if is_style_key(k)]


# Drawing (Qt, imported only when a card is drawn) -----------------------------------------------------------

def qcolor(hex_rgba: str):
    from PySide6.QtGui import QColor

    c = QColor(hex_rgba[:7])
    if len(hex_rgba) == 9:
        c.setAlpha(int(hex_rgba[7:], 16))
    return c


def qfont(style: Style, size: float, weight=None):
    from PySide6.QtGui import QFont

    font = QFont()
    font.setFamilies(style.families())
    font.setPixelSize(style.px(size))
    font.setWeight(weight if weight is not None else QFont.Weight.Bold)
    return font


def card_path(rect, radius: float, style: Style):
    """The card's outline: round corners, leaf (big top-left and bottom-right, small others) or square."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QPainterPath

    if style.corners == "pixel":
        return pixel_path(rect, style.pixel)
    if style.corners == "cut":
        return cut_path(rect, style.pixel)
    if style.corners == "each" and style.corner_each:
        return each_path(rect, style.corner_each)
    r = style.corner(radius, rect.height())
    path = QPainterPath()
    if style.corners != "leaf" or r <= 0:
        path.addRoundedRect(QRectF(rect), r, r)
        return path
    big, small = r * 1.5, max(2.0, r * 0.25)
    big = min(big, rect.height() / 2, rect.width() / 2)
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
    path.moveTo(QPointF(x0 + big, y0))
    path.lineTo(QPointF(x1 - small, y0))
    path.quadTo(QPointF(x1, y0), QPointF(x1, y0 + small))
    path.lineTo(QPointF(x1, y1 - big))
    path.quadTo(QPointF(x1, y1), QPointF(x1 - big, y1))
    path.lineTo(QPointF(x0 + small, y1))
    path.quadTo(QPointF(x0, y1), QPointF(x0, y1 - small))
    path.lineTo(QPointF(x0, y0 + big))
    path.quadTo(QPointF(x0, y0), QPointF(x0 + big, y0))
    path.closeSubpath()
    return path


def draw_card(p, rect, radius: float, style: Style, card=None):
    """Fill the card (with its shadow and border, if the look has them). Returns its outline, for clipping."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    path = card_path(rect, radius, style)
    fill = card if card is not None else qcolor(style.card)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    if style.shadow and fill.alpha():
        for i, a in ((10, 18), (6, 26), (3, 34)):  # a soft drop shadow, a few layers (no blur pass)
            p.setBrush(QColor(0, 0, 0, int(a * fill.alphaF())))
            p.drawPath(path.translated(0, i))
    if fill.alpha():
        p.setBrush(fill)
        p.drawPath(path)
    if style.border_width > 0:
        pen = QPen(qcolor(style.border_color), style.border_width)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        w = style.border_width / 2
        p.drawPath(card_path(rect.adjusted(w, w, -w, -w), max(0.0, radius - w), style))
    p.restore()
    return path


def pixel_path(rect, step: float):
    """A card with stepped corners, two `step` px steps each, like pixel art (the Night Canopy frame's clip-path)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPolygonF

    x0, y0, x1, y1 = rect.left(), rect.top(), rect.left() + rect.width(), rect.top() + rect.height()
    s = max(0.0, min(step, rect.width() / 4, rect.height() / 4))
    d = 2 * s
    pts = [(x0, y0 + d), (x0 + s, y0 + d), (x0 + s, y0 + s), (x0 + d, y0 + s), (x0 + d, y0),
           (x1 - d, y0), (x1 - d, y0 + s), (x1 - s, y0 + s), (x1 - s, y0 + d), (x1, y0 + d),
           (x1, y1 - d), (x1 - s, y1 - d), (x1 - s, y1 - s), (x1 - d, y1 - s), (x1 - d, y1),
           (x0 + d, y1), (x0 + d, y1 - s), (x0 + s, y1 - s), (x0 + s, y1 - d), (x0, y1 - d)]
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(px, py) for px, py in pts]))
    path.closeSubpath()
    return path


def cut_path(rect, size: float):
    """A card with its corners cut off at 45 degrees (corners: cut N)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPolygonF

    x0, y0, x1, y1 = rect.left(), rect.top(), rect.left() + rect.width(), rect.top() + rect.height()
    c = max(0.0, min(size, rect.width() / 2, rect.height() / 2))
    pts = [(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c),
           (x0, y0 + c)]
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(px, py) for px, py in pts]))
    path.closeSubpath()
    return path


def each_path(rect, sizes: tuple):
    """A card with each corner its own size: top left, top right, bottom right, bottom left (like CSS)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath

    x0, y0, w, h = rect.left(), rect.top(), rect.width(), rect.height()
    tl, tr, br, bl = (max(0.0, min(r, w / 2, h / 2)) for r in sizes)
    path = QPainterPath()
    path.moveTo(x0 + tl, y0)
    path.lineTo(x0 + w - tr, y0)
    if tr:
        path.arcTo(QRectF(x0 + w - 2 * tr, y0, 2 * tr, 2 * tr), 90, -90)
    path.lineTo(x0 + w, y0 + h - br)
    if br:
        path.arcTo(QRectF(x0 + w - 2 * br, y0 + h - 2 * br, 2 * br, 2 * br), 0, -90)
    path.lineTo(x0 + bl, y0 + h)
    if bl:
        path.arcTo(QRectF(x0, y0 + h - 2 * bl, 2 * bl, 2 * bl), 270, -90)
    path.lineTo(x0, y0 + tl)
    if tl:
        path.arcTo(QRectF(x0, y0, 2 * tl, 2 * tl), 180, -90)
    path.closeSubpath()
    return path


# Font files ----------------------------------------------------------------------------------------------


def fonts_folder() -> Path:
    """Where font files a streamer adds are kept: Documents/SprigCast/Fonts (Linux: ~/.local/state/SprigCast/Fonts)."""
    import sys

    if sys.platform.startswith("linux"):
        from sprigcast.core import systems

        return systems.state_dir() / "Fonts"
    try:
        from PySide6.QtCore import QStandardPaths

        docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    except Exception:  # noqa: BLE001
        docs = ""
    return Path(docs or Path.home() / "Documents") / "SprigCast" / "Fonts"


def add_font_file(picked: Path | str, folder: Path | None = None) -> Path:
    """Copy a .ttf/.otf into the Fonts folder (so it's there after the original moves) and return the copy, which
    goes in the plugin's font_file. Raises ValueError for anything that isn't a font file Qt can read."""
    import shutil

    picked = Path(picked)
    if picked.suffix.lower() not in (".ttf", ".otf"):
        raise ValueError("pick a .ttf or .otf font file")
    folder = folder or fonts_folder()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / picked.name
    if picked.resolve() != target.resolve():
        shutil.copyfile(picked, target)
    if not file_family(str(target)):
        target.unlink(missing_ok=True)
        raise ValueError("that font file can't be read")
    return target


BUNDLED_FONTS = {"pixelify sans": "PixelifySans-Bold.ttf",  # data/fonts, SIL Open Font License (unmodified files)
                 "press start 2p": "PressStart2P-Regular.ttf",
                 "pacifico": "Pacifico-Regular.ttf"}  # (user 2026-12-20) the alert scenes' titles


@lru_cache(maxsize=4)
def bundled_family(name: str) -> str:
    """A font SprigCast carries for its Looks (Night Canopy pixel's Pixelify Sans), loaded for SprigCast only."""
    try:
        from importlib import resources

        from PySide6.QtCore import QByteArray
        from PySide6.QtGui import QFontDatabase

        data = resources.files("sprigcast.data").joinpath("fonts", BUNDLED_FONTS[name]).read_bytes()
        found = QFontDatabase.addApplicationFontFromData(QByteArray(data))
        families = QFontDatabase.applicationFontFamilies(found) if found >= 0 else []
        return families[0] if families else ""
    except Exception:  # noqa: BLE001
        return ""


@lru_cache(maxsize=16)
def file_family(path: str) -> str:
    """The family name of a font file, loaded for SprigCast only (never installed). "" if it can't be."""
    try:
        from PySide6.QtGui import QFontDatabase

        candidate = Path(path)
        if not candidate.is_file():
            candidate = fonts_folder() / candidate.name  # a garden from another PC: the same file in our Fonts
            if not candidate.is_file():
                return ""
        found = QFontDatabase.addApplicationFont(str(candidate))
        families = QFontDatabase.applicationFontFamilies(found) if found >= 0 else []
        return families[0] if families else ""
    except Exception:  # noqa: BLE001
        return ""


# Looks: ready-made sets, and the streamer's own ------------------------------------------------------------

_LOOK_KEYS = ("text_color", "card_color", "accent_color", "font", "font_file", "corners", "custom_look")
# (user 2026-12-09, the first Goal Tracker picture: "i like how the original goal style was before") every Look is
# the soft glass card: a top-to-bottom wash, a thin light edge, a soft shadow and thin bars; only its colours, its
# fonts and its corners (Round or Square) change
def glass(edge: str, top: str, bottom: str, *, label: str = "#ffffffd9", eyebrow: str = "#ffffffc0",
          track: str = "#ffffff33", square: bool = False, extra: str = "") -> str:
    lines = ([] if square else ["corners: 32"]) + [
        f"border: 1.5 {edge}", "shadow: on", f"gradient: {top} {bottom}", f"label: {label}", f"eyebrow: {eyebrow}",
        "digits-shadow: soft #00000066", "bar: solid", f"bar-track: {track}"]
    return "\n".join(lines + ([extra] if extra else []))


# (user 2026-12-24 "update all overlays to match the new design") the flat look on the stream's cards: one plain
# pane with a firm line round it, no wash, no shadow, no glow
def flat(line: str, pane: str, *, label: str = "#ffffffd9", eyebrow: str = "#ffffffc0", track: str = "#ffffff33",
         extra: str = "") -> str:
    lines = ["corners: 18", f"border: 2 {line}", "shadow: off", f"gradient: {pane} {pane}", f"label: {label}",
             f"eyebrow: {eyebrow}", "bar: solid", f"bar-track: {track}"]
    return "\n".join(lines + ([extra] if extra else []))


# The built-in looks' own ring and scene on the medallion card (the seasons have theirs by their id)
SCENES = ("canopy", "glass", "plain", "clean", "neon", "cozy", "village-post", "pixel")
LOOK_GROUPS: dict[str, tuple[str, ...]] = {}  # (user 2026-12-09) the Looks list in groups: Basic, Styles, Seasonal


def _look(group: str, name: str, text: str, card: str, accent: str, custom: str, corners: str = "round",
          font: str = "") -> None:
    LOOKS[name] = {"text_color": text, "card_color": card, "accent_color": accent, "font": font, "font_file": "",
                   "corners": corners, "custom_look": custom}
    LOOK_GROUPS[group] = LOOK_GROUPS.get(group, ()) + (name,)


LOOKS: dict[str, dict[str, str]] = {}
# Night Canopy is every plugin's own look: blank, so a new card matches it; its glass is NIGHT_CANOPY (resolve)
# the glass every other overlay (chat, captions, ticker, Instant Replay's wipe) has with nothing set
_CANOPY_GLASS = glass("#d8b24c80", "#2a5a40b3", "#0e1411d9", label="#d8b24c", eyebrow="#4fc3f7", track="#ffffff26")
NIGHT_CANOPY = flat("#43554b", "#1a2520f5", label="#d8b24c", eyebrow="#4fc3f7", track="#ffffff26",
                    extra="scene: canopy")
_look("Basic", "Night Canopy", "", "", "", NIGHT_CANOPY, corners="")
_look("Basic", "Glass", "#ffffff", "#ffffff2e", "#ffffff", glass("#ffffff80", "#ffffff40", "#ffffff14", extra="scene: glass"))
_look("Basic", "Plain", "#ffffff", "#000000b3", "#ffffff",
      glass("#ffffff40", "#1a1a1acc", "#000000cc", square=True, extra="scene: plain"), corners="square")
_look("Basic", "Clean", "#1b1f1d", "#ffffffeb", "#2f9e6a",
      glass("#00000014", "#ffffffff", "#eef3f0eb", label="#4c5852", eyebrow="#1f7145", track="#00000014",
            extra="scene: clean"))
# The numbers by themselves (user 2026-12-05): no card, no bar, no small words; a soft shadow keeps them readable.
_look("Basic", "Just Numbers", "#ffffff", "#00000000", "",
      "border: none\nshadow: off\nhide: vine, label, date, line, eyebrow\ndigits-shadow: 0 3 8 #000000b3\npadding: 8",
      corners="square")
_look("Styles", "Neon", "#ffffff", "#0a0014cc", "#ff3df2",
      glass("#ff3df2", "#2a0040cc", "#0a0014e6", label="#7df9ff", eyebrow="#7df9ff", extra="glow: 8 #ff3df2\nscene: neon"))
_look("Styles", "Cozy", "#fff3e0", "#5a3a2acc", "#f2a65a",
      glass("#f2a65a99", "#7a4e36e6", "#4a2f22e6", label="#ffd8a8", eyebrow="#f2a65a", extra="scene: cozy"))
# (user 2026-12-06, from StreamBridge's Village noticeboard overlays) brass colours and serif numbers
_look("Styles", "Village Post", "#e0c47e", "#101b15e6", "#d8b24c",
      glass("#8b713a", "#302719e6", "#101b15f2", label="#f3ead5", eyebrow="#b9a475", track="#0d1712",
            extra="big-font: Georgia\nscene: village-post"))
# The numbers in Press Start 2P: Pixelify's 5 read as an S or an 8 (user, V1 build 7 on the PC, 2026-12-05)
_look("Styles", "Night Canopy Pixel", "#ffd866", "#0b1a12cc", "#d8b24c",
      glass("#d8b24c", "#183526cc", "#0b1a12e6", label="#4fc3f7", eyebrow="#4fc3f7", track="#183526",
            square=True, extra="big-font: Press Start 2P\nsmall-font: Pixelify Sans\nscene: pixel"),
      corners="square", font="Pixelify Sans")


def _season_look(season: str, card: str, edge: str, accent: str) -> dict[str, str]:
    """A seasonal or holiday Look (user 2026-12-08), flat since 2026-12-24: the pane in the season's dark shade
    with the season's line round it; its ring and scene come from the season (core/medal_art.py). Generic, so any
    streamer can use it."""
    wash = card[:7]
    return {"text_color": "#ffffff", "card_color": wash + "f5", "accent_color": accent, "font": "", "font_file": "",
            "corners": "round", "custom_look": f"season: {season}\n" + flat(
                edge[:7], wash + "f5", eyebrow=_lift(accent[:7], 0.25), label=_lift(edge[:7], 0.3))}


def _old_season_look(season: str, card: str, edge: str, accent: str) -> str:
    """A season's look as it was written before 2026-12-24 (cards saved with it are still read by the calendar)."""
    wash = card[:7]
    return f"season: {season}\n" + glass(edge + "b3" if len(edge) == 7 else edge, _lift(wash) + "d9", wash + "e6",
                                         eyebrow=accent)


def _lift(rgb: str, by: float = 0.22) -> str:
    """#rrggbb a little lighter: the top of a season's wash."""
    r, g, b = (int(rgb[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c + (255 - c) * by):02x}" for c in (r, g, b))


def _add_season_looks() -> None:
    from sprigcast.core import seasons

    # Seasonal (Auto) is every plugin's own look: blank, so a new card follows the calendar (_today)
    LOOKS[seasons.LOOK_NAMES[seasons.AUTO]] = {**{key: "" for key in _LOOK_KEYS}}
    _AUTO_LOOKS.update((_season_look(seasons.AUTO, "#0c1828f2", "#cfe9ff", "#7cc4ff")["custom_look"].strip(),
                        _old_season_look(seasons.AUTO, "#0c1828f2", "#cfe9ff", "#7cc4ff").strip()))
    names = [seasons.LOOK_NAMES[seasons.AUTO]]
    holidays = []
    for s in seasons.SEASONS.values():
        LOOKS[s.name] = _season_look(s.id, s.card, s.edge, s.accent)
        (names if s.id in SEASON_IDS else holidays).append(s.name)
    LOOK_GROUPS["Seasons"] = tuple(names)  # (Dew's pass, user "the looks are good") seasons, then holidays
    LOOK_GROUPS["Holidays"] = tuple(holidays)


SEASON_IDS = ("winter", "spring", "summer", "fall")
_AUTO_LOOKS: set[str] = set()  # "season: auto" as the app has written it: read by the calendar unless changed by hand
# a built-in look as it was saved before it had a scene: read as it is now
_NO_SCENE = {"\n".join(line for line in look["custom_look"].split("\n") if not line.startswith("scene:")).strip():
             look["custom_look"] for look in LOOKS.values() if "scene:" in look["custom_look"]}


_add_season_looks()


MY_LOOKS_KEY = "style/my_looks"
MOST_MY_LOOKS = 30


def look_settings(settings: dict[str, Any]) -> dict[str, str]:
    """The parts of a plugin's settings a Look is made of."""
    out = {k: str(settings.get(k) or "") for k in _LOOK_KEYS}
    if out["corners"] == "leaf":  # (2026-12-09) Leaf is gone: the plugins' own "leaf" reads as Round
        out["corners"] = "round"
    return out


def apply_look(settings: dict[str, Any], look: dict[str, str], base: dict[str, Any] | None = None) -> dict[str, Any]:
    """These settings with a Look put on (a blank value = the plugin's own, from base)."""
    out = dict(settings)
    for key in _LOOK_KEYS:
        if key not in look:
            continue
        value = look[key]
        out[key] = value if value else (base or {}).get(key, "")
    return out


def _qsettings(store=None):
    if store is not None:
        return store
    from PySide6.QtCore import QSettings

    return QSettings()


def my_looks(store=None) -> dict[str, dict[str, str]]:
    """The streamer's own Looks ("Save as my look"), by name, for every plugin's Looks drop-down."""
    import json

    try:
        data = json.loads(str(_qsettings(store).value(MY_LOOKS_KEY, "") or "{}"))
    except (ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(name)[:40]: {k: str(v) for k, v in look.items() if k in _LOOK_KEYS}
            for name, look in data.items() if isinstance(look, dict)}


def save_my_look(name: str, settings: dict[str, Any], store=None) -> dict[str, dict[str, str]]:
    """Keep this plugin's look under a name (the same name replaces it). Returns the Looks now kept."""
    import json

    name = " ".join(str(name).split())[:40]
    if not name or name in LOOKS:
        raise ValueError("pick a name that isn't a ready-made look")
    looks = my_looks(store)
    if name not in looks and len(looks) >= MOST_MY_LOOKS:
        raise ValueError(f"up to {MOST_MY_LOOKS} looks can be kept")
    looks[name] = look_settings(settings)
    _qsettings(store).setValue(MY_LOOKS_KEY, json.dumps(looks))
    return looks


def forget_my_look(name: str, store=None) -> dict[str, dict[str, str]]:
    import json

    looks = my_looks(store)
    looks.pop(name, None)
    _qsettings(store).setValue(MY_LOOKS_KEY, json.dumps(looks))
    return looks


@lru_cache(maxsize=16)
def _picture(path: str, stamp: float):
    from PySide6.QtGui import QImage

    image = QImage(path)
    if image.isNull():
        return None
    if max(image.width(), image.height()) > 2048:  # a frame or logo never needs more; keeps memory small
        from PySide6.QtCore import Qt

        image = image.scaled(2048, 2048, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return image.convertToFormat(image.Format.Format_ARGB32_Premultiplied)


def picture(path: str):
    """A card picture (card-image, a logo), read once and kept while the file is unchanged. None if unreadable."""
    try:
        file = Path(path)
        return _picture(str(file), file.stat().st_mtime) if file.is_file() else None
    except OSError:
        return None


# Brand kit (user 2026-12-04: "something to bring in their own brand") ------------------------------------------
# Set once (Tools → Brand kit), used by every card by name: "card: brand-2", "big-font: brand-title",
# "logo: brand-logo", "card-image: brand-frame". Change the kit and every card follows (their looks are worked out
# again: the caches are cleared).

BRAND_KEY = "style/brand_kit"
MOST_BRAND_COLOURS = 6
_brand: dict | None = None


def _clean_brand(kit: Any) -> dict:
    """A kit with only what it may hold: up to 6 named colours, title/body fonts (a name or a .ttf/.otf), and
    logo/frame/background pictures on this computer."""
    if not isinstance(kit, dict):
        return {}
    out: dict[str, Any] = {"colors": {}}
    colours = kit.get("colors") if isinstance(kit.get("colors"), dict) else {}
    for name, value in list(colours.items())[:MOST_BRAND_COLOURS]:
        name = re.sub(r"[^a-z0-9-]", "-", str(name).strip().lower())[:24].strip("-")
        hexed = colour(value) if not str(value).lower().startswith("brand") else None
        if name in NAMED:  # "gold" would read as the colour gold in a look: kept as "gold-brand"
            name = f"{name}-brand"
        if name and hexed:
            out["colors"][name] = hexed
    for key in ("title_font", "body_font"):
        value = str(kit.get(key) or "").strip()
        if value and (_FONT_NAME.fullmatch(value) or value.lower().endswith((".ttf", ".otf"))):
            out[key] = value
    for key in ("logo", "frame", "background"):
        value = str(kit.get(key) or "").strip()
        if value and "://" not in value and value.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")):
            out[key] = value
    if isinstance(kit.get("name"), str):
        out["name"] = kit["name"].strip()[:40]
    return out


def brand(store=None) -> dict:
    """The streamer's Brand kit ({} until one is set)."""
    global _brand
    if _brand is None or store is not None:
        import json

        try:
            _brand = _clean_brand(json.loads(str(_qsettings(store).value(BRAND_KEY, "") or "{}")))
        except Exception:  # noqa: BLE001 (no settings yet, or a broken kit: no brand)
            _brand = {}
    return _brand


def _brand_names() -> frozenset:
    return frozenset(brand().get("colors", {}))


def set_brand(kit: dict, store=None) -> dict:
    """Keep a Brand kit; every card's look is worked out again with it."""
    import json

    global _brand
    _brand = _clean_brand(kit)
    _qsettings(store).setValue(BRAND_KEY, json.dumps(_brand))
    parse_look.cache_clear()
    _resolve.cache_clear()
    return _brand


def brand_font(name: str) -> str:
    """brand-title / brand-body as a family name (a font file is loaded); "" for anything else."""
    key = {"brand-title": "title_font", "brand-body": "body_font"}.get((name or "").strip().lower())
    if not key:
        return ""
    value = brand().get(key, "")
    return file_family(value) if value.lower().endswith((".ttf", ".otf")) else value


def brand_file(name: str) -> str:
    """brand-logo / brand-frame / brand-background as the kit's file; any other name as it is."""
    key = {"brand-logo": "logo", "brand-frame": "frame", "brand-background": "background"}.get((name or "").lower())
    return brand().get(key, "") if key else (name or "")


def export_brand(path: Path | str, kit: dict | None = None) -> Path:
    """The kit as one small file (.sprigcast-brand) to share; its pictures and font files go inside it."""
    return _export(Path(path), "brand", _clean_brand(kit if kit is not None else brand()))


def import_brand(path: Path | str, folder: Path | None = None) -> dict:
    """A shared kit, its pictures and fonts unpacked into SprigCast's Fonts/Brand folders. Raises ValueError."""
    return _clean_brand(_import(Path(path), "brand", folder))


def colours_from_image(path: Path | str, count: int = MOST_BRAND_COLOURS) -> list[str]:
    """The main colours of a picture (a logo), most used first, for a kit: "#rrggbb" each. See-through, near-white
    and near-black pixels are skipped unless that's all there is."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    image = QImage(str(path))
    if image.isNull():
        return []
    image = image.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation) \
        .convertToFormat(QImage.Format.Format_ARGB32)
    counts: dict[tuple, int] = {}
    plain: dict[tuple, int] = {}
    for yy in range(image.height()):
        for xx in range(image.width()):
            c = image.pixelColor(xx, yy)
            if c.alpha() < 128:
                continue
            key = (c.red() // 32, c.green() // 32, c.blue() // 32)
            light = (c.red() + c.green() + c.blue()) / 3
            (plain if light > 235 or light < 20 else counts)[key] = \
                (plain if light > 235 or light < 20 else counts).get(key, 0) + 1
    ranked = sorted(counts or plain, key=lambda k: -(counts or plain)[k])
    return ["#{:02x}{:02x}{:02x}".format(*(v * 32 + 16 for v in key)) for key in ranked[:count]]


# Sharing Looks and kits as files -------------------------------------------------------------------------------

_FILES_IN = {"brand": ("title_font", "body_font", "logo", "frame", "background"), "look": ("font_file",)}
MOST_SHARED_BYTES = 8 * 2**20


def _export(path: Path, kind: str, data: dict) -> Path:
    """A zip: what.json plus the files it names (by name only), so it works on another computer."""
    import json
    import zipfile

    data = dict(data)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for key in _FILES_IN[kind]:
            file = Path(str(data.get(key) or ""))
            if data.get(key) and file.is_file():
                z.write(file, f"files/{file.name}")
                data[key] = file.name
        z.writestr(f"{kind}.json", json.dumps({"sprigcast": kind, "version": 1, kind: data}, indent=2))
    return path


def _import(path: Path, kind: str, folder: Path | None = None) -> dict:
    import json
    import zipfile

    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > MOST_SHARED_BYTES:
                raise ValueError("that file is too big to be a look")
            wrapper = json.loads(z.read(f"{kind}.json").decode("utf-8"))
            data = wrapper.get(kind) if isinstance(wrapper, dict) and wrapper.get("sprigcast") == kind else None
            if not isinstance(data, dict):
                raise ValueError(f"that isn't a SprigCast {kind} file")
            target = folder or fonts_folder().parent / ("Brand" if kind == "brand" else "Looks")
            for key in _FILES_IN[kind]:
                name = Path(str(data.get(key) or "")).name  # a name only: never a path out of the folder
                if not name:
                    continue
                if f"files/{name}" in z.namelist():
                    target.mkdir(parents=True, exist_ok=True)
                    (target / name).write_bytes(z.read(f"files/{name}"))
                    data[key] = str(target / name)
                elif key in ("title_font", "body_font") and _FONT_NAME.fullmatch(str(data[key])):
                    continue  # an installed font's name
                else:
                    data.pop(key, None)
            return data
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
        raise ValueError(f"that isn't a SprigCast {kind} file") from exc


def export_look(path: Path | str, name: str, look: dict[str, Any]) -> Path:
    """A Look as a small file (.sprigcast-look) to share; a font file it uses goes inside."""
    return _export(Path(path), "look", {"name": " ".join(str(name).split())[:40], **look_settings(look)})


def import_look(path: Path | str, folder: Path | None = None) -> tuple[str, dict[str, str]]:
    """A shared Look: (its name, its settings). Raises ValueError for anything else."""
    data = _import(Path(path), "look", folder)
    name = " ".join(str(data.get("name") or "Shared look").split())[:40]
    look = look_settings(data)
    look["custom_look"] = look["custom_look"][:MOST_LOOK]
    return name, look


def brand_look() -> dict[str, str]:
    """The "Brand" entry in the Looks list: a card made from the kit (its first colours, fonts, logo, frame)."""
    kit = brand()
    names = list(kit.get("colors", {}))
    lines = []
    if len(names) > 2:
        lines.append(f"label: {names[2]}")
    if kit.get("title_font"):
        lines.append("big-font: brand-title")
    if kit.get("body_font"):
        lines.append("small-font: brand-body")
    if kit.get("frame"):
        lines.append("card-image: brand-frame stretch")
    return {"text_color": "#ffffff", "card_color": names[0] if names else "", "accent_color": names[1] if len(names) > 1
            else "", "font": "", "font_file": "", "corners": "", "custom_look": "\n".join(lines)}
