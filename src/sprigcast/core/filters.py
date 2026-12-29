"""Filters: effects added to a source, like OBS filters.

Video filters run on the GPU, inside the compositor's shader, so they cost almost nothing.
They always apply in a fixed order whatever their place in the list: scroll, blur or pixelate, background,
sharpen, chroma/color/luma key, color correction, color look (LUT), then shape. Shadow, glow and stroke are drawn
behind the source in one extra pass each, following its shape and transparency. A source has at most one
filter of each video kind.

Audio filters run on the mixer thread, one 1024-sample block at a time, in list order.
Plugins can add audio filters:

    from sprigcast.core.filters import AudioFilter, Field, register_filter

    @register_filter("my_echo", "Echo", "audio", [Field("mix", "Mix", 0.3, 0.0, 1.0, 0.01)])
    class Echo(AudioFilter):
        def process(self, block):          # float32 (N, 2), return the same shape
            return block * (1 - self.settings["mix"])
"""

from __future__ import annotations

import functools
import logging
import math
import sys
import time
from dataclasses import dataclass, field
from collections.abc import Callable
from typing import Any, Literal

import numpy as np

from sprigcast.core.lang import tr
from sprigcast.core.looks import FROM_FILE, LOOKS, SHAPE_IDS, SHAPES

SAMPLE_RATE = 48000
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Field:
    """One setting of a filter, shown as a slider (numbers), checkbox, color button or list."""

    key: str
    label: str
    default: Any
    minimum: float = 0.0
    maximum: float = 1.0
    step: float = 1.0
    suffix: str = ""
    choices: tuple[tuple[str, str], ...] = ()  # (value, label) for a drop-down
    file_types: str = ""  # a "...file" field: the file dialog's filter, like "LUT (*.cube)"
    show_when: tuple[str, tuple[str, ...]] | None = None  # (other key, its values) for the row to show
    hidden: bool = False  # kept with the filter but not shown (a VST plugin's own saved settings)

    @property
    def kind(self) -> str:
        if self.key.endswith("_action"):
            return "action"  # a button (FilterKind.act does what it says); nothing is saved
        if self.key.endswith("sound_id"):
            return "sound"  # one of SprigCast's sounds, picked from a list
        if self.choices:
            return "choice"
        if isinstance(self.default, bool):
            return "bool"
        if isinstance(self.default, str) and self.key.endswith("color"):
            return "color"
        if isinstance(self.default, str) and self.key.endswith("file"):
            return "file"
        if isinstance(self.default, int):
            return "int"
        if isinstance(self.default, float):
            return "float"
        return "text"


@dataclass
class FilterKind:
    kind: str
    label: str
    media: Literal["video", "audio"]
    fields: list[Field]
    processor: type | None = None  # audio: an AudioFilter subclass
    builtin: bool = True
    status: Callable[[str], str] | None = None  # a plugin's note for a source id, shown in the Filters window
    module: str = ""  # a plugin's module, for unregister_filters
    offered: bool = True  # False: only SprigCast switches it on (quick_looks.py), so no window or app lists it to add
    # Fields that depend on the filter's own settings (the settings of the shader file picked in Prism): called
    # with the saved settings, returns the fields to show after `fields`.
    more: Callable[[dict], list[Field]] | None = None
    # Called with the filter about twice a second while the Filters window shows it: a note for its title, and
    # settings that changed outside the window (turned in a VST plugin's own window), or None.
    watch: Callable[[Any], tuple[str, dict | None]] | None = None
    # An "..._action" field's button was pressed: called with the filter and the field's key; returns a note.
    act: Callable[[Any, str], str] | None = None

    def __post_init__(self) -> None:
        self.english = self.label  # what the Control API and old saves know it by
        self.label = tr(self.label)  # what the window shows (core/lang.py)

    @property
    def defaults(self) -> dict[str, Any]:
        return {f.key: f.default for f in self.fields}


_KINDS: dict[str, FilterKind] = {}


def register_filter(kind: str, label: str, media: Literal["video", "audio"], fields: list[Field],
                    status: Callable[[str], str] | None = None,
                    more: Callable[[dict], list[Field]] | None = None):
    """Register an audio filter class (used as a decorator).

    Video filters are drawn by the GPU, so a plugin can only switch on one the drawing already knows:
    "pixelate", "blackout", "barrel_roll" and "freeze" (see PLUGIN_VIDEO_KINDS). Register them with
    `register_filter(kind, label, "video", fields)(None)`; until a plugin does, they do nothing.
    status(source_id) can return a short note shown beside the filter's name ("Downloading 40%").
    """

    import sys

    module = sys._getframe(1).f_globals.get("__name__", "")  # the plugin, so removing it can take these away

    def wrap(cls):
        _KINDS[kind] = FilterKind(kind, label, media, list(fields), cls, builtin=False, module=module, status=status,
                                  more=more)
        return cls

    return wrap


def unregister_filters(module: str) -> list[str]:
    """Forget the filter kinds a plugin module registered (when it's removed)."""
    gone = [k for k, info in _KINDS.items() if module and info.module == module]
    for kind in gone:
        del _KINDS[kind]
    return gone


def filter_kind(kind: str) -> FilterKind | None:
    return _KINDS.get(kind)


def filter_kinds(media: str | None = None) -> list[FilterKind]:
    return [k for k in _KINDS.values() if k.offered and (media is None or k.media == media)]


def setting_problem(field: Field, value: Any, ranged: bool = True) -> str:
    """Why `value` can't be this setting, in a few words, or "" when it can. With ranged=False only its type is
    looked at (a saved number outside the slider's range still draws)."""
    kind = field.kind
    if kind == "bool":
        if isinstance(value, bool) or (not ranged and value in (0, 1)):  # older gardens saved 0 and 1
            return ""
        return "must be true or false"
    if kind in ("int", "float"):
        if not ranged and isinstance(value, str):  # a number saved as text still reads as one
            try:
                return "" if math.isfinite(float(value)) else "must be a number"
            except ValueError:
                return "must be a number"
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return "must be a number"
        if ranged and not field.minimum <= value <= field.maximum:
            return f"must be {field.minimum:g} to {field.maximum:g}"
        return ""
    if not isinstance(value, str):
        return "must be text"
    if kind == "choice" and ranged and value not in [choice for choice, _label in field.choices]:
        return "must be one of " + ", ".join(choice for choice, _label in field.choices)
    return ""


_told_bad: set[tuple[str, str]] = set()  # (filter kind, setting) already logged: once, not on every frame


def fields_for(kind: str, settings: dict[str, Any]) -> list[Field]:
    """A filter's fields for these settings: its own, then any that depend on the settings (FilterKind.more)."""
    info = _KINDS.get(kind)
    if info is None:
        return []
    if info.more is None:
        return info.fields
    try:
        return [*info.fields, *info.more(settings)]
    except Exception:  # noqa: BLE001 (a plugin's list of fields must never end the drawing or a window)
        if (kind, "more") not in _told_bad:
            _told_bad.add((kind, "more"))
            log.exception("filter %s: its extra settings couldn't be listed", kind)
        return info.fields


def settings_for(kind: str, settings: dict[str, Any]) -> dict[str, Any]:
    """The filter's defaults overlaid with its saved settings (unknown keys dropped). A saved value of the wrong
    type (a list where a number goes) is left for the default: one, sent through the Control API and saved,
    ended the drawing thread at every start until the garden file was edited by hand (sim PC, 2026-11-28)."""
    info = _KINDS.get(kind)
    if info is None:
        return dict(settings)
    out = {}
    for field in (info.fields if info.more is None else fields_for(kind, settings)):
        if field.kind == "action":
            continue
        value = settings.get(field.key, field.default)
        if value is not field.default and setting_problem(field, value, ranged=False):
            if (kind, field.key) not in _told_bad:
                _told_bad.add((kind, field.key))
                log.warning("filter %s: its %s setting is a %s, which it can't use: the usual value is used",
                            kind, field.key, type(value).__name__)
            value = field.default
        out[field.key] = value
    return out


# Names ----------------------------------------------------------------------------------------

# What each filter was called before the one-word names (user, 2026-11-21). Filters added before then keep
# their saved names; the Filters window shows them by today's name, and the Control API still finds a filter
# by either name (Streamer.bot actions and StreamBridge that say "Chroma Key" keep working).
OLD_LABELS = {
    "barrel_roll": "Barrel roll", "blackout": "Blackout", "blur": "Blur", "chroma_key": "Chroma Key",
    "color_correction": "Color Correction", "color_key": "Color Key", "lut": "Color look (LUT)",
    "luma_key": "Luma Key", "pixelate": "Pixelate", "scroll": "Scroll", "shape": "Shape", "sharpen": "Sharpen",
    "stroke": "Stroke",
    # (user 2026-12-27 "Filter renames are good") the filter plugins, built in under new names
    "hang": "Hang", "move": "Move", "move_value": "Move Value", "move_sound": "Sound Move",
    "move_camera": "Camera Move", "shader": "Prism",
}


# Filter kinds only the native engine draws (the Background filter's Backdrop). The Filters window's After
# picture for a source with one of these comes from the native engine, not Python's compositor.
NATIVE_DRAWN: set[str] = set()


def kind_for_label(text: str) -> str | None:
    """The filter kind a name means, today's or the old one, any case ("chroma key" -> "chroma_key")."""
    wanted = text.strip().lower()
    for kind, info in _KINDS.items():
        if info.label.lower() == wanted or OLD_LABELS.get(kind, "").lower() == wanted:
            return kind
    return None


def shown_name(kind: str, name: str) -> str:
    """A filter's name as the Filters window shows it: an old default name ("Chroma Key", "Blur 2") reads as
    today's ("Greenscreen", "Mist 2"); a name someone chose stays as it is. Saved data is never changed."""
    old, info = OLD_LABELS.get(kind), _KINDS.get(kind)
    if not old or info is None or old == info.label:
        return name
    if name == old:
        return info.label
    head, _, tail = name.rpartition(" ")
    if head == old and tail.isdigit():
        return f"{info.label} {tail}"
    return name


# Video ----------------------------------------------------------------------------------------


def _video(kind: str, label: str, fields: list[Field]) -> None:
    _KINDS[kind] = FilterKind(kind, label, "video", fields)


_video("color_correction", "Tone", [
    Field("gamma", "Gamma", 0.0, -3.0, 3.0, 0.01),
    Field("contrast", "Contrast", 0.0, -4.0, 4.0, 0.01),
    Field("brightness", "Brightness", 0.0, -1.0, 1.0, 0.01),
    Field("saturation", "Saturation", 0.0, -1.0, 5.0, 0.01),
    Field("hue_shift", "Hue Shift", 0.0, -180.0, 180.0, 0.5, "°"),
    Field("opacity", "Opacity", 100, 0, 100, 1, "%"),
    Field("color", "Color Multiply", "#ffffff"),
])
_video("chroma_key", "Greenscreen", [
    Field("key_color", "Key Color", "#00ff00"),
    Field("similarity", "Similarity", 400, 1, 1000, 1),
    Field("smoothness", "Smoothness", 80, 1, 1000, 1),
    Field("spill", "Key Color Spill Reduction", 100, 1, 1000, 1),
])
_video("luma_key", "Lightcut", [
    Field("luma_min", "Luma Min", 0.0, 0.0, 1.0, 0.01),
    Field("luma_max", "Luma Max", 1.0, 0.0, 1.0, 0.01),
    Field("smoothness", "Smoothness", 0.0, 0.0, 1.0, 0.01),
])
_video("color_key", "Colorcut", [
    Field("key_color", "Key Color", "#000000"),
    Field("similarity", "Similarity", 80, 1, 1000, 1),
    Field("smoothness", "Smoothness", 50, 1, 1000, 1),
])
BLUR_KINDS = {"blur": 0, "motion": 1, "frosted": 2}  # the compositors' blur_kind
BLUR_AREAS = {"all": 0, "box": 1, "round": 2}  # the compositors' area shape; negative = everywhere but there
_IN_AREA = ("area", ("box", "round"))
_video("blur", "Mist", [
    Field("mode", "Type", "blur", choices=(("blur", "Blur"), ("frosted", "Frosted"), ("motion", "Motion"),
                                           ("pixelate", "Pixelate"))),
    Field("size", "Size", 8.0, 0.0, 64.0, 0.5, " px"),
    Field("angle", "Angle", 0, 0, 360, 1, "°", show_when=("mode", ("motion",))),
    Field("area", "Area", "all", choices=(("all", "Everything"), ("box", "Box"), ("round", "Round"))),
    Field("side", "Where", "inside", choices=(("inside", "Inside"), ("outside", "Outside")), show_when=_IN_AREA),
    Field("area_x", "X", 50, 0, 100, 1, "%", show_when=_IN_AREA),
    Field("area_y", "Y", 50, 0, 100, 1, "%", show_when=_IN_AREA),
    Field("area_width", "Width", 40, 1, 100, 1, "%", show_when=_IN_AREA),
    Field("area_height", "Height", 40, 1, 100, 1, "%", show_when=_IN_AREA),
    Field("area_edge", "Edge", 10, 0, 100, 1, "%", show_when=_IN_AREA),
])
_video("shadow", "Shadow", [
    Field("color", "Color", "#000000"),
    Field("opacity", "Opacity", 60, 0, 100, 1, "%"),
    Field("offset_x", "Offset X", 8.0, -100.0, 100.0, 1.0, " px"),
    Field("offset_y", "Offset Y", 8.0, -100.0, 100.0, 1.0, " px"),
    Field("blur", "Softness", 12.0, 0.0, 60.0, 0.5, " px"),
])
_video("glow", "Glow", [
    Field("color", "Color", "#4fd88f"),
    Field("strength", "Strength", 80, 0, 100, 1, "%"),
    Field("size", "Size", 16.0, 1.0, 60.0, 0.5, " px"),
])
_video("stroke", "Outline", [
    Field("color", "Color", "#ffffff"),
    Field("opacity", "Opacity", 100, 0, 100, 1, "%"),
    Field("width", "Width", 4.0, 0.5, 40.0, 0.5, " px"),
])
_video("sharpen", "Crisp", [Field("sharpness", "Sharpness", 0.08, 0.0, 1.0, 0.01)])
_video("scroll", "Drift", [
    Field("speed_x", "Horizontal Speed", 0.0, -500.0, 500.0, 1.0, " px/s"),
    Field("speed_y", "Vertical Speed", 0.0, -500.0, 500.0, 1.0, " px/s"),
])


_video("lut", "Mood", [
    Field("look", "Look", "canopy", choices=LOOKS + ((FROM_FILE, "From a .cube file…"),)),
    Field("file", "Cube file", "", file_types="LUT (*.cube)", show_when=("look", (FROM_FILE,))),
    Field("amount", "Strength", 100, 0, 100, 1, "%"),
])
_video("shape", "Frame", [
    Field("shape", "Shape", "rounded", choices=SHAPES),
    Field("mask_file", "Mask", "", file_types="Images (*.png *.webp *.jpg *.jpeg)",
          show_when=("shape", ("image",))),
    Field("roundness", "Roundness", 12, 0, 50, 1, "%", show_when=("shape", ("rounded",))),
    Field("stretch", "Stretch", False,
          show_when=("shape", tuple(name for name, _label in SHAPES if name not in ("rounded", "image")))),
    Field("feather", "Feather", 0.0, 0.0, 40.0, 0.5, " px"),
    Field("border", "Border", 0, 0, 40, 1, " px"),
    Field("border_color", "Border color", "#3ecf7f"),
])


BACKGROUND = "background_effect"  # not "background": that was the old store plugin's, dropped as gardens load
BACKGROUND_MODES = {"remove": 1, "blur": 2, "picture": 3}  # include/sprigcore.h SC_BACKGROUND_*


def _background_status(_source_id: str) -> str:
    """The Backdrop filter's note in the Filters window: how the person finder runs here."""
    from sprigcast import sprigcore

    if not sprigcore.use_native():
        return "Not on the old engine"
    status = sprigcore.background_status()
    if status is None:
        return ""
    card = sys.platform == "win32"  # elsewhere the person is found on the processor (native/core/src/person_finder.h)
    if status["state"] == "no_card":
        return "This graphics card can't run it" if card else "It can't run here"
    if status["state"] == "too_slow":
        return "Too slow on this graphics card" if card else "Too slow on this processor"
    if status["state"] == "running" and status["gpu_ms"] is not None:
        return f"{status['gpu_ms']:.1f} ms on the {'graphics card' if card else 'processor'}"
    return ""


# The person found by a small model (native/core/src/segmenter.h, person_finder.h): the room behind them
# blurred, swapped for a picture, or taken out.
_KINDS[BACKGROUND] = FilterKind(BACKGROUND, "Backdrop", "video", [
    Field("mode", "Mode", "blur", choices=(("blur", "Blur"), ("picture", "Picture"), ("remove", "Remove"))),
    Field("blur", "Blur", 60, 1, 100, 1, "%", show_when=("mode", ("blur",))),
    Field("picture_file", "Picture", "", file_types="Images (*.png *.webp *.jpg *.jpeg)",
          show_when=("mode", ("picture",))),
    Field("room_light", "Background Brightness", 0, -100, 100, 1, "%", show_when=("mode", ("blur", "picture"))),
    Field("light", "Person Brightness", 0, -100, 100, 1, "%"),
    Field("gamma", "Person Gamma", 0.0, -3.0, 3.0, 0.01),
    Field("edge_size", "Edge Size", 0, -100, 100, 1, "%"),
    Field("edge", "Soft Edges", 30, 0, 100, 1, "%"),
    Field("steady", "Steadiness", 30, 0, 100, 1, "%"),
], status=_background_status)
NATIVE_DRAWN.add(BACKGROUND)  # its After picture in the Filters window comes from the native engine


# Looks a Sprout, a hotkey or an app puts on for a few seconds (quick_looks.py), each its own kind so the streamer's own Mist
# or Tone on the same picture is never touched. Never offered in the Filters window.
LOOK_KINDS = {"look_flash": "Brightness", "look_shake": "Shake", "look_blur": "Blur", "look_tint": "Color Tint",
              "look_move": "Glide"}
for _kind, _label in LOOK_KINDS.items():
    _KINDS[_kind] = FilterKind(_kind, _label, "video", [], offered=False)
PLUGIN_VIDEO_KINDS = ("pixelate", "blackout", "barrel_roll", "freeze", "move", "move_sound", "shader", "tilt", "hang")  # drawn by the GPU, offered by plugins


def parse_color(text: str) -> tuple[float, float, float]:
    text = str(text).strip().lstrip("#")
    try:
        r, g, b = int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except (ValueError, IndexError):
        return 1.0, 1.0, 1.0
    return r / 255, g / 255, b / 255


@dataclass(frozen=True)
class Halo:
    """Something drawn behind a source in its own shape: a shadow, a glow or a stroke."""

    mode: int  # 1 soft (shadow, glow), 2 hard edge (stroke)
    color: tuple[float, float, float]
    alpha: float
    radius: float  # canvas pixels: softness, glow size or stroke width
    offset: tuple[float, float] = (0.0, 0.0)  # canvas pixels
    boost: float = 1.0  # a glow is brighter than an even blur of the edge


@dataclass
class VideoEffects:
    """Shader uniforms for one source. The defaults leave the image untouched."""

    scroll: tuple[float, float] = (0.0, 0.0)  # pixels per second
    sharpen: float = 0.0
    key_mode: int = 0  # 0 none, 1 chroma, 2 luma
    key_color: tuple[float, float, float] = (0.0, 1.0, 0.0)
    similarity: float = 0.4
    smoothness: float = 0.08
    spill: float = 0.1
    luma: tuple[float, float, float] = (0.0, 1.0, 0.0)  # min, max, smoothness
    gamma: float = 1.0  # exponent applied to the color
    contrast: float = 1.0
    brightness: float = 0.0
    saturation: float = 1.0
    hue: float = 0.0  # radians
    opacity: float = 1.0
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0)
    lut: str = ""  # "look:<name>" or a .cube path; "" = none
    lut_amount: float = 1.0
    shape: int = 0  # 0 none, else looks.SHAPE_IDS
    roundness: float = 0.0  # rounded rectangle: corner radius as a share of the short side (0 .. 0.5)
    stretch: bool = False
    feather: float = 0.0  # canvas pixels
    border: float = 0.0
    border_color: tuple[float, float, float] = (0.24, 0.81, 0.5)
    mask: str = ""  # shape "image": the picture's path
    blur: float = 0.0  # source pixels: a soft blur radius
    pixelate: float = 0.0  # source pixels: block size
    blur_kind: int = 0  # BLUR_KINDS: an even blur, a smear along blur_angle, or frosted glass
    blur_angle: float = 0.0  # degrees, counterclockwise from pointing right (motion)
    # Where blur or pixelate works: (BLUR_AREAS shape, negative = everywhere but there; center x, y; half width,
    # half height; soft edge), all as shares of the picture. Shape 0 = the whole picture.
    blur_area: tuple[float, float, float, float, float, float] = (0.0, 0.5, 0.5, 0.2, 0.2, 0.1)
    halos: tuple[Halo, ...] = ()  # shadow, glow and stroke, drawn behind in this order
    blackout: float = 0.0  # 0 .. 1 toward black (Hide it plugin)
    spin: tuple[float, float, int] = (0.0, 0.0, 0)  # (turns, seconds, run): a barrel roll (Barrel Roll plugin)
    # A move (Move plugin): the item is drawn from where it was to where it is now. (dx, dy, scale, turn, seconds,
    # run, easing): where it starts, as an offset from where it ends (canvas pixels, a size factor, radians).
    move: tuple[float, float, float, float, float, int, int] = (0.0, 0.0, 1.0, 0.0, 0.0, 0, 0)
    # Leaned back, turned and rolled in depth (the Tilt plugin): (tilt, turn, roll in degrees, depth 0..100,
    # turns a second it keeps turning). See tilted().
    tilt: tuple[float, float, float, float, float] = (0.0, 0.0, 0.0, 50.0, 0.0)
    # A shader of its own (the Shader plugin, core/shader_files.py): "look:<name>" or a file's path, and each
    # of its settings as (name, numbers). The picture goes through it first; the rest is applied to what it made.
    shader: str = ""
    shader_values: tuple[tuple[str, tuple[float, ...]], ...] = ()
    # A flash (quick_looks.py): (the white it reaches 0..1, fade in, whole length, fade out in seconds, run). See flash_share.
    flash: tuple[float, float, float, float, int] = (1.0, 0.0, 0.0, 0.0, 0)
    shake: tuple[float, float, int] = (0.0, 0.0, 0)  # (how far, a share of the short side; seconds; run). See shaken.
    veil_level: float = 0.0  # what blackout covers with, 0 black .. 1 white: set by Python's compositor (see veil)
    bg_mode: int = 0  # the Background filter: BACKGROUND_MODES, 0 off
    bg_blur: float = 0.6  # 0 .. 1
    bg_edge: float = 0.3  # 0 .. 1, how soft the person's edge is
    bg_picture: str = ""  # mode "picture": the picture's path ("" = see-through behind the person)
    bg_edge_size: float = 0.0  # -1 .. 1: the person's edge grown (+) or shrunk (-)
    bg_steady: float = 0.3  # 0 .. 1: how much of the last mask each new one keeps
    bg_gamma: float = 0.0  # the person's gamma, as Tone's slider (-3 .. 3)
    bg_light: float = 0.0  # the person's brightness, -1 .. 1
    bg_room_light: float = 0.0  # the blurred room's or picture's brightness, -1 .. 1
    active: bool = field(default=False, compare=False)


MOVE_EASINGS = ("smooth", "linear", "ease_in", "ease_out", "bounce", "elastic", "back")  # the engines' order


def move_of(settings: dict) -> tuple[float, float, float, float, float, int, int]:
    """A Move filter's last move as the engines draw it (see VideoEffects.move). Nothing to draw before it played."""
    start = settings.get("from") or ()
    if len(start) != 4:
        return VideoEffects.move
    try:
        dx, dy, scale, turn = (float(v) for v in start)
        seconds = max(0.05, float(settings.get("seconds", 1.0) or 1.0))
    except (TypeError, ValueError):
        return VideoEffects.move
    easing = str(settings.get("easing", "smooth"))
    return (dx, dy, max(0.001, scale), turn, seconds, int(settings.get("run", 0) or 0),
            MOVE_EASINGS.index(easing) if easing in MOVE_EASINGS else 0)


def ease(t: float, easing: int) -> float:
    """0..1 -> 0..1 along one of MOVE_EASINGS (native/core/src/compositor.cpp ease() is the same)."""
    t = min(1.0, max(0.0, t))
    if easing == 1:
        return t
    if easing == 2:
        return t * t * t
    if easing == 3:
        return 1 - (1 - t) ** 3
    if easing == 4:  # bounce, as it lands
        n, d = 7.5625, 2.75
        if t < 1 / d:
            return n * t * t
        if t < 2 / d:
            t -= 1.5 / d
            return n * t * t + 0.75
        if t < 2.5 / d:
            t -= 2.25 / d
            return n * t * t + 0.9375
        t -= 2.625 / d
        return n * t * t + 0.984375
    if easing == 5:  # elastic: overshoots and settles
        if t in (0.0, 1.0):
            return t
        return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi / 3)) + 1
    if easing == 6:  # back: a little past, then home
        c = 1.70158
        return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2
    return t * t * (3.0 - 2.0 * t)


def moved_quad(quad: list, move, elapsed: float) -> list:
    """The quad part way through a move: from its start (move's offset) to where it is, `elapsed` seconds in."""
    dx, dy, scale, turn, seconds, _run, easing = move
    e = ease(elapsed / seconds, easing) if seconds > 0 else 1.0
    k = scale + (1.0 - scale) * e
    a = turn * (1.0 - e)
    ox, oy = dx * (1.0 - e), dy * (1.0 - e)
    cx = sum(p[0] for p in quad) / 4
    cy = sum(p[1] for p in quad) / 4
    ca, sa = math.cos(a), math.sin(a)
    return [(cx + ox + k * ((x - cx) * ca - (y - cy) * sa), cy + oy + k * ((x - cx) * sa + (y - cy) * ca), u, v)
            for x, y, u, v in quad]


def flash_share(flash, t: float) -> float:
    """How much of its white a flash shows `t` seconds in, 0..1: it fades in, holds and fades out, and is over by its
    length whatever else is late. native/core/src/compose_math.h flash_share is the same."""
    _level, fade_in, seconds, fade_out, _run = flash
    if seconds <= 0 or t < 0 or t >= seconds:
        return 0.0
    s = min(1.0, t / fade_in if fade_in > 0 else 1.0, (seconds - t) / fade_out if fade_out > 0 else 1.0)
    return s * s * (3.0 - 2.0 * s)


def veil(flash: float, flash_level: float, blackout: float) -> tuple[float, float]:
    """(level, amount) the shader lays over a picture last. The flash first, then the blackout on top, so a flash
    never lights up what Hide It hides (compose_math.h veil)."""
    amount = 1.0 - (1.0 - flash) * (1.0 - blackout)
    return (flash_level * flash * (1.0 - blackout) / amount if amount > 0 else 0.0), amount


def shaken(quad: list, shake, t: float) -> list:
    """The quad `t` seconds into a shake: it jitters about its place, made as much bigger as it moves so its edges
    don't show what is behind, and ends exactly where it was (compose_math.h shake_quad)."""
    size, seconds, _run = shake
    if seconds <= 0 or t < 0 or t >= seconds:
        return quad
    fade = min(1.0, t / 0.1, (seconds - t) / min(0.4, seconds * 0.5))
    w = math.hypot(quad[1][0] - quad[0][0], quad[1][1] - quad[0][1])
    h = math.hypot(quad[2][0] - quad[0][0], quad[2][1] - quad[0][1])
    far, k = size * min(w, h) * fade, 1.0 + 2.0 * size * fade
    dx = far * (0.6 * math.sin(math.tau * 7.3 * t) + 0.4 * math.sin(math.tau * 11.9 * t + 1.3))
    dy = far * (0.6 * math.sin(math.tau * 8.7 * t + 2.1) + 0.4 * math.sin(math.tau * 13.1 * t))
    cx = sum(p[0] for p in quad) / 4
    cy = sum(p[1] for p in quad) / 4
    return [(cx + dx + k * (x - cx), cy + dy + k * (y - cy), u, v) for x, y, u, v in quad]


def _look(fx: VideoEffects, kind: str, s: dict[str, Any]) -> bool:
    """One of LOOK_KINDS onto `fx`. False when its time is long up: SprigCast closed, or an undo, while it was on."""
    if time.time() >= float(s.get("until", 0) or 0):
        return False
    run = int(s.get("run", 0) or 0)
    if kind == "look_flash":
        fx.flash = (_unit(s.get("level", 0.8)), max(0.0, float(s.get("fade_in", 0.3))),
                    max(0.0, float(s.get("seconds", 3.0))), max(0.0, float(s.get("fade_out", 1.0))), run)
    elif kind == "look_shake":
        fx.shake = (max(0.0, min(0.2, float(s.get("size", 0.02)))), max(0.0, float(s.get("seconds", 1.0))), run)
    elif kind == "look_blur":  # the whole picture, over any Mist on part of it
        fx.blur = max(fx.blur, 0.5, min(64.0, float(s.get("size", 16.0))))
        fx.blur_kind, fx.blur_area = 0, VideoEffects.blur_area
    elif kind == "look_move":  # a Sprout's trip (glides.py), over the streamer's own Glide while it lasts
        fx.move = move_of(s)
    else:
        share = _unit(s.get("strength", 1.0))
        fx.tint = tuple(was * (1.0 - share + share * c) for was, c in
                        zip(fx.tint, parse_color(str(s.get("color", "#ffffff"))), strict=True))
    return True


def _unit(value) -> float:
    return max(0.0, min(1.0, float(value)))


def leans(tilt) -> bool:
    """True when a Tilt changes anything: some lean, turn or roll, or it keeps turning."""
    return bool(tilt[0] or tilt[1] or tilt[2] or tilt[4])


def tilted(points, center: tuple[float, float], size: float, tilt, seconds: float) -> list[tuple[float, float, float]]:
    """Canvas points (x, y) of a flat picture leaned back (tilt), turned (turn) and rolled about `center`, seen
    in depth: each as (x, y, w), where it lands on the canvas and how far it sits (w = 1 on the canvas's own
    plane, more behind it, less in front). `size` is the picture's longer side: with depth 100 the eye sits that
    far away, with 0 there is no depth at all. Drawing with w keeps the picture straight across the lean. Both
    engines do exactly this (native/core/src/compositor.cpp tilt_point)."""
    lean, turn, roll, depth, spin = tilt
    ax, ay, az = math.radians(lean), math.radians(turn) + math.tau * spin * seconds, math.radians(roll)
    away = max(1.0, size) * 100.0 / depth if depth > 0.01 else 0.0
    cx, cy = center
    out = []
    for x, y in points:
        x, y = x - cx, y - cy
        y, z = y * math.cos(ax), y * math.sin(ax)
        x, z = x * math.cos(ay) + z * math.sin(ay), z * math.cos(ay) - x * math.sin(ay)
        x, y = x * math.cos(az) - y * math.sin(az), x * math.sin(az) + y * math.cos(az)
        w = max(0.1, 1.0 + z / away) if away else 1.0
        out.append((cx + x / w, cy + y / w, w))
    return out


def freeze_of(filters) -> tuple[int, float] | None:
    """A source's Freeze filter while it's on and its plugin is added: (run, until). run goes up each time it's
    switched on (a new freeze catches a new picture); until is the time.time() it ends by, 0 for no end. A
    freeze saved on and found long after (SprigCast closed mid-freeze) has run out, so it never sticks."""
    flt = next((f for f in filters if f.kind == "freeze" and f.enabled), None)
    if flt is None or "freeze" not in _KINDS:  # only with the Freeze plugin (user, 2026-11-20)
        return None
    until = float(flt.settings.get("until", 0) or 0)
    return int(flt.settings.get("run", 0) or 0), until


def with_item(base: VideoEffects, item: VideoEffects) -> VideoEffects:
    """A source's effects with an item's own on top (Pixelate, Blackout, Barrel roll on that item only)."""
    import dataclasses

    if item.blur:  # a Blur look on the item: over the whole picture, whatever the source's own Mist does
        base = dataclasses.replace(base, blur=max(base.blur, item.blur), blur_kind=item.blur_kind,
                                   blur_area=item.blur_area)
    return dataclasses.replace(base, pixelate=item.pixelate or base.pixelate,
                               flash=item.flash if item.flash[2] else base.flash,
                               shake=item.shake if item.shake[1] else base.shake,
                               tint=tuple(a * b for a, b in zip(base.tint, item.tint, strict=True)),
                               blackout=max(item.blackout, base.blackout),
                               spin=item.spin if item.spin[0] else base.spin,
                               move=item.move if item.move[4] else base.move,
                               tilt=item.tilt if leans(item.tilt) else base.tilt, active=True)


def with_flips(fx: VideoEffects, flip_x: bool, flip_y: bool) -> VideoEffects:
    """An item's Flip (Place: Horizontal, Vertical) on top of its effects, as Hang draws a flip (_hung): a half turn
    about the upright line mirrors it, a half lean turns it upside down. A Hang or Tilt on it still adds on."""
    import dataclasses

    if not (flip_x or flip_y):
        return fx
    how = "both" if flip_x and flip_y else "sideways" if flip_x else "upside_down"
    return dataclasses.replace(fx, tilt=_hung(fx.tilt, how), active=True)


def active(flt: Filter) -> bool:
    """On, and doing something: a Freeze whose time ran out counts as off (switching it on freezes again)."""
    if not flt.enabled:
        return False
    if flt.kind == "freeze":
        import time

        until = float(flt.settings.get("until", 0) or 0)
        return not until or time.time() < until
    return True


def switch(flt: Filter, on: bool) -> None:
    """Switch a filter on or off. A barrel roll plays once, so switching it on (from off) plays it again:
    the engines time a roll by its `run`, and the same run again would sit still. A Freeze switched on (from
    off, or after its time ran out) catches the picture showing now and holds it for its time."""
    if on and not active(flt) and flt.kind in ("barrel_roll", "freeze"):
        settings = {k: v for k, v in flt.settings.items() if flt.kind != "barrel_roll" or k not in ("for_s", "turns")}
        settings["run"] = int(settings.get("run", 0) or 0) + 1  # (by hand: its own Spin For, not the last trigger's)
        if flt.kind == "freeze":
            import time

            seconds = float(settings.get("seconds", 5.0) or 0)
            settings["until"] = time.time() + seconds if seconds > 0 else 0
        flt.settings = settings
    if on and not flt.enabled and flt.kind == "hang" and "until" in flt.settings:  # (its own Flip Back After, not the
        flt.settings = {k: v for k, v in flt.settings.items() if k != "until"}  # last trigger's time, long up)
    flt.enabled = on


def video_effects(filters) -> VideoEffects:
    """Fold a source's enabled video filters into shader uniforms. Filters that can't be folded (a setting
    nothing here expected) leave the source drawn plain, with one log line: the drawing thread goes on."""
    try:
        return _video_effects(filters)
    except Exception as exc:  # noqa: BLE001 (one source's filters must never end the drawing)
        kinds = ", ".join(sorted({str(getattr(flt, "kind", "?")) for flt in filters}))
        if ("fold", kinds) not in _told_bad:
            _told_bad.add(("fold", kinds))
            log.error("filters (%s) couldn't be used (%s: %s): drawn without them", kinds, type(exc).__name__, exc)
        return VideoEffects()


def _share(percent) -> float:
    """A 0..100 slider as 0..1."""
    return max(0.0, min(1.0, float(percent) / 100.0))


def _video_effects(filters) -> VideoEffects:
    fx = VideoEffects()
    hung = ""  # the Hang plugin: "sideways", "upside_down" or "both"
    halos: dict[str, Halo] = {}
    looks = []
    for flt in filters:
        if not flt.enabled:
            if flt.kind == "hang":
                _hand_hung.pop(id(flt), None)  # switched off: switched on again, its time starts again
            continue
        if flt.kind in LOOK_KINDS:  # on top of the streamer's own Tone and Mist, wherever they are in the list
            looks.append(flt)
            continue
        s = settings_for(flt.kind, flt.settings)
        if flt.kind == "color_correction":
            g = float(s["gamma"])
            fx.gamma = 1.0 / (1.0 + g) if g >= 0 else 1.0 - g
            fx.contrast = max(0.0, 1.0 + float(s["contrast"]))
            fx.brightness = float(s["brightness"])
            fx.saturation = max(0.0, 1.0 + float(s["saturation"]))
            fx.hue = math.radians(float(s["hue_shift"]))
            fx.opacity = max(0.0, min(1.0, float(s["opacity"]) / 100))
            fx.tint = parse_color(s["color"])
        elif flt.kind == "chroma_key":
            fx.key_mode = 1
            fx.key_color = parse_color(s["key_color"])
            fx.similarity = float(s["similarity"]) / 1000
            fx.smoothness = max(0.001, float(s["smoothness"]) / 1000)
            fx.spill = max(0.001, float(s["spill"]) / 1000)
        elif flt.kind == "color_key" and fx.key_mode == 0:
            fx.key_mode = 3
            fx.key_color = parse_color(s["key_color"])
            fx.similarity = float(s["similarity"]) / 1000
            fx.smoothness = max(0.001, float(s["smoothness"]) / 1000)
        elif flt.kind == "blur":
            size = max(0.0, float(s["size"]))
            if size <= 0:
                continue
            if s["mode"] == "pixelate":
                fx.pixelate = max(1.0, size)
            else:
                fx.blur = size
                fx.blur_kind = BLUR_KINDS.get(s["mode"], 0)
                fx.blur_angle = float(s["angle"]) % 360.0
            shape = BLUR_AREAS.get(s["area"], 0)
            fx.blur_area = (float(-shape if s["side"] == "outside" else shape),
                            _share(s["area_x"]), _share(s["area_y"]),
                            max(0.005, _share(s["area_width"]) / 2), max(0.005, _share(s["area_height"]) / 2),
                            _share(s["area_edge"]))
        elif flt.kind in ("shadow", "glow", "stroke"):
            halo = _halo(flt.kind, s)
            if halo is None:
                continue
            halos[flt.kind] = halo
        elif flt.kind == "luma_key" and fx.key_mode == 0:
            fx.key_mode = 2
            fx.luma = (float(s["luma_min"]), float(s["luma_max"]), float(s["smoothness"]))
        elif flt.kind == "sharpen":
            fx.sharpen = float(s["sharpness"])
        elif flt.kind == "scroll":
            fx.scroll = (float(s["speed_x"]), float(s["speed_y"]))
        elif flt.kind == "lut":
            source = str(s["file"]).strip() if s["look"] == FROM_FILE else f"look:{s['look']}"
            if not source or float(s["amount"]) <= 0:
                continue
            fx.lut, fx.lut_amount = source, max(0.0, min(1.0, float(s["amount"]) / 100))
        elif flt.kind in PLUGIN_VIDEO_KINDS:
            if flt.kind not in _KINDS:  # its plugin isn't added (any more): leave the picture alone
                continue
            if flt.kind == "freeze":  # nothing for the shader: the engine holds the picture (freeze_of)
                continue
            if flt.kind == "pixelate":
                fx.pixelate = max(1.0, float(s.get("size", 24)))
            elif flt.kind == "blackout":
                fx.blackout = max(0.0, min(1.0, float(s.get("amount", 100)) / 100))
            elif flt.kind == "shader":
                from sprigcast.core import shader_files

                key = str(s.get("file", "")).strip() if s.get("look") == FROM_FILE else f"look:{s.get('look')}"
                shader = shader_files.load(key)[0] if key else None
                if shader is None:  # nothing picked yet, or a file that isn't a shader: the picture as it is
                    continue
                fx.shader, fx.shader_values = key, shader_files.values(shader, s)
            elif flt.kind == "tilt":
                fx.tilt = (float(s.get("tilt", 0.0)), float(s.get("turn", 0.0)), float(s.get("roll", 0.0)),
                           max(0.0, min(100.0, float(s.get("depth", 50.0)))), float(s.get("spin", 0.0)))
                if not leans(fx.tilt):
                    continue
            elif flt.kind == "hang":  # folded in after the rest, onto any Tilt: see _hung
                until = float(flt.settings.get("until", 0) or 0)
                if not until and "until" not in flt.settings:
                    until = _hang_by_hand(flt)
                if until and time.time() >= until:
                    continue  # saved hanging when SprigCast closed, and its time is long up
                hung = str(s.get("how", "upside_down"))
            elif flt.kind in ("move", "move_sound"):  # a sound move's bounce is drawn as a short move
                if flt.settings.get("from"):
                    fx.move = move_of(flt.settings)
            else:
                seconds = max(0.1, float(flt.settings.get("for_s") or s.get("seconds", 2.0)))  # (a trigger's own time)
                turns = flt.settings.get("turns")  # a trigger's own turns; else whole turns at the Speed set
                turns = float(turns) if turns else max(1.0, float(round(seconds * float(s.get("speed", 0.5)))))
                turns *= -1.0 if s.get("direction") == "anticlockwise" else 1.0
                fx.spin = (turns, seconds, int(flt.settings.get("run", 0)))  # run isn't a field: each trigger bumps it
        elif flt.kind == BACKGROUND:
            mode = str(s["mode"])
            fx.bg_mode = BACKGROUND_MODES.get(mode, BACKGROUND_MODES["blur"])
            fx.bg_blur = max(0.0, min(1.0, float(s["blur"]) / 100))
            fx.bg_edge = max(0.0, min(1.0, float(s["edge"]) / 100))
            fx.bg_picture = str(s["picture_file"]).strip() if mode == "picture" else ""
            fx.bg_edge_size = max(-1.0, min(1.0, float(s["edge_size"]) / 100))
            fx.bg_steady = max(0.0, min(1.0, float(s["steady"]) / 100))
            fx.bg_gamma = max(-3.0, min(3.0, float(s["gamma"])))
            fx.bg_light = max(-1.0, min(1.0, float(s["light"]) / 100))
            fx.bg_room_light = max(-1.0, min(1.0, float(s["room_light"]) / 100)) if mode != "remove" else 0.0
        elif flt.kind == "shape":
            shape = str(s["shape"])
            if shape not in SHAPE_IDS or (shape == "image" and not str(s["mask_file"]).strip()):
                continue
            fx.shape = SHAPE_IDS[shape]
            fx.roundness = max(0.0, min(0.5, float(s["roundness"]) / 100))
            fx.stretch = bool(s["stretch"])
            fx.feather = max(0.0, float(s["feather"]))
            fx.border = max(0.0, float(s["border"]))
            fx.border_color = parse_color(s["border_color"])
            fx.mask = str(s["mask_file"]).strip() if shape == "image" else ""
        else:
            continue
        fx.active = True
    for flt in looks:
        fx.active = _look(fx, flt.kind, flt.settings) or fx.active
    fx.halos = tuple(halos[k] for k in ("shadow", "glow", "stroke") if k in halos)
    if hung in HANG_WAYS:
        fx.tilt = _hung(fx.tilt, hung)
    return fx


HANG_WAYS = ("sideways", "upside_down", "both")


_hand_hung: dict[int, tuple[object, float]] = {}  # id(filter) -> (the filter, when it flips back)


def _hang_by_hand(flt) -> float:
    """A Hang switched on in the Filters window (never started by a redeem, a hotkey or hang.start) flips back
    after its "Flip back after" too: it stayed upside down for good, through two restarts (Dew's row 105).
    The time runs from the first frame it's drawn; 0 seconds hangs until it's switched off. 0 when it never ends."""
    secs = float(flt.settings.get("seconds", 30.0) or 0)
    if secs <= 0:
        return 0.0
    known = _hand_hung.get(id(flt))
    if known is None or known[0] is not flt:
        if len(_hand_hung) > 256:
            _hand_hung.clear()
        known = _hand_hung[id(flt)] = (flt, time.time() + secs)
    return known[1]


def hand_hangs_due(now: float | None = None) -> list:
    """Hangs switched on by hand whose "Flip back after" is up: the window switches them off. The picture only
    changes when the engine is handed new filters, so a Hang added in the Filters window was still upside down at
    37 s of 30 (Ubuntu test PC, build 25, row 105). Each is handed out once. Cheap when there are none."""
    if not _hand_hung:
        return []
    now = time.time() if now is None else now
    due = []
    for key, (flt, until) in list(_hand_hung.items()):
        if now >= until:
            _hand_hung.pop(key, None)
            due.append(flt)
    return due


def _hung(tilt, how: str) -> tuple[float, float, float, float, float]:
    """The Hang plugin's flip, as half a turn in depth (the engines' Tilt, so neither engine needs anything new):
    turned 180° about the upright line is the mirror image, leaned 180° is upside down, both is turned round.
    Seen flat (depth 0) unless a Tilt says otherwise; a Tilt on the same picture still leans it."""
    lean, turn, roll, depth, spin = tilt if leans(tilt) else (0.0, 0.0, 0.0, 0.0, 0.0)
    if how != "sideways":
        lean += 180.0
    if how != "upside_down":
        turn += 180.0
    return lean, turn, roll, depth, spin


def _halo(kind: str, s: dict[str, Any]) -> Halo | None:
    color = parse_color(s["color"])
    if kind == "shadow":
        alpha = float(s["opacity"]) / 100
        return Halo(1, color, alpha, max(0.0, float(s["blur"])), (float(s["offset_x"]), float(s["offset_y"]))) \
            if alpha > 0 else None
    if kind == "glow":
        alpha = float(s["strength"]) / 100
        return Halo(1, color, alpha, max(1.0, float(s["size"])), boost=2.5) if alpha > 0 else None
    alpha = float(s["opacity"]) / 100
    return Halo(2, color, alpha, max(0.5, float(s["width"]))) if alpha > 0 else None


# Audio ----------------------------------------------------------------------------------------


def db_to_gain(db: float) -> float:
    return 10 ** (db / 20)


class AudioFilter:
    """Processes one source's audio, one block at a time. Keeps its own state between blocks."""

    def __init__(self, settings: dict[str, Any]):
        self.settings = settings

    def process(self, block: np.ndarray) -> np.ndarray:
        return block


def _audio(kind: str, label: str, fields: list[Field]):
    def wrap(cls):
        _KINDS[kind] = FilterKind(kind, label, "audio", fields, cls)
        return cls

    return wrap


def _coeff(ms: float) -> float:
    """Per-sample smoothing factor for an attack/release time."""
    return math.exp(-1.0 / max(1.0, ms / 1000 * SAMPLE_RATE))


def _envelope(level: np.ndarray, start: float, attack: float, release: float) -> tuple[np.ndarray, float]:
    """Peak follower over one block (level >= 0). Returns the envelope and its last value."""
    out = np.empty_like(level)
    env = start
    for i, x in enumerate(level):
        c = attack if x > env else release
        env = c * env + (1 - c) * x
        out[i] = env
    return out, env


def _blockwise(n: int, step: int = 32):
    """Process audio in small chunks so per-sample loops stay cheap in Python."""
    return range(0, n, step)


@_audio("gain", "Gain", [Field("db", "Gain", 0.0, -30.0, 30.0, 0.1, " dB")])
class GainFilter(AudioFilter):
    def process(self, block):
        return block * db_to_gain(float(self.settings["db"]))


@_audio("noise_gate", "Noise Gate", [
    Field("close_db", "Close Threshold", -32.0, -96.0, 0.0, 0.5, " dB"),
    Field("open_db", "Open Threshold", -26.0, -96.0, 0.0, 0.5, " dB"),
    Field("attack_ms", "Attack Time", 25, 1, 1000, 1, " ms"),
    Field("hold_ms", "Hold Time", 200, 0, 5000, 1, " ms"),
    Field("release_ms", "Release Time", 150, 1, 5000, 1, " ms"),
])
class NoiseGate(AudioFilter):
    """Mutes the source while it is quieter than the close threshold (like OBS's noise gate)."""

    STEP = 32

    def __init__(self, settings):
        super().__init__(settings)
        self.open = False
        self.held = 0.0  # seconds left before closing
        self.level = 0.0  # gate gain, 0 closed .. 1 open

    def process(self, block):
        s = self.settings
        # Close above Open would close the gate while you talk: Close is never above Open (PC 2026-11-26).
        open_at = db_to_gain(float(s["open_db"]))
        close_at = min(open_at, db_to_gain(float(s["close_db"])))
        step_s = self.STEP / SAMPLE_RATE
        attack = step_s / max(0.001, float(s["attack_ms"]) / 1000)
        release = step_s / max(0.001, float(s["release_ms"]) / 1000)
        hold = float(s["hold_ms"]) / 1000
        out = np.empty_like(block)
        for i in _blockwise(len(block), self.STEP):
            chunk = block[i:i + self.STEP]
            peak = float(np.max(np.abs(chunk))) if len(chunk) else 0.0
            if peak >= open_at:
                self.open, self.held = True, hold
            elif self.open and peak < close_at:
                self.held -= step_s
                if self.held <= 0:
                    self.open = False
            start = self.level
            if self.open:  # (not "below 1": fully open, it stayed and didn't flutter by a release step)
                self.level = min(1.0, self.level + attack)
            else:
                self.level = max(0.0, self.level - release)
            ramp = np.linspace(start, self.level, len(chunk), dtype=np.float32)[:, None]
            out[i:i + self.STEP] = chunk * ramp
        return out


@_audio("compressor", "Compressor", [
    Field("ratio", "Ratio", 10.0, 1.0, 32.0, 0.5, ":1"),
    Field("threshold_db", "Threshold", -18.0, -60.0, 0.0, 0.5, " dB"),
    Field("attack_ms", "Attack", 6, 1, 500, 1, " ms"),
    Field("release_ms", "Release", 60, 1, 1000, 1, " ms"),
    Field("output_db", "Output Gain", 0.0, -32.0, 32.0, 0.1, " dB"),
])
class Compressor(AudioFilter):
    """Turns loud parts down by `ratio` above the threshold, then applies makeup gain."""

    STEP = 32

    def __init__(self, settings):
        super().__init__(settings)
        self.env = 0.0

    def _params(self) -> tuple[float, float, float, float, float]:
        s = self.settings
        return (max(1.0, float(s["ratio"])), float(s["threshold_db"]), float(s["attack_ms"]),
                float(s["release_ms"]), float(s["output_db"]))

    def process(self, block):
        ratio, threshold, attack_ms, release_ms, output_db = self._params()
        makeup = db_to_gain(output_db)
        attack = _coeff(attack_ms / self.STEP)
        release = _coeff(release_ms / self.STEP)
        n = len(block)
        if not n:
            return block
        peaks = np.array([np.max(np.abs(block[i:i + self.STEP])) for i in _blockwise(n, self.STEP)])
        env, self.env = _envelope(peaks, self.env, attack, release)
        env_db = 20 * np.log10(np.maximum(env, 1e-6))
        over = np.maximum(0.0, env_db - threshold)
        gains = db_to_gain(-over * (1 - 1 / ratio)) * makeup
        per_sample = np.repeat(gains, self.STEP)[:n].astype(np.float32)[:, None]
        return block * per_sample


@_audio("limiter", "Limiter", [
    Field("threshold_db", "Threshold", -6.0, -60.0, 0.0, 0.5, " dB"),
    Field("release_ms", "Release", 60, 1, 1000, 1, " ms"),
])
class Limiter(Compressor):
    """Never louder than the threshold: a compressor with an infinite ratio, plus a hard clip for peaks."""

    def _params(self):
        return 1000.0, float(self.settings["threshold_db"]), 0.0, float(self.settings["release_ms"]), 0.0

    def process(self, block):
        out = super().process(block)
        ceiling = db_to_gain(float(self.settings["threshold_db"]))
        return np.clip(out, -ceiling, ceiling)


@_audio("invert_polarity", "Invert Polarity", [])
class InvertPolarity(AudioFilter):
    """Flips the wave upside down: fixes a mic that cancels out against another copy of itself."""

    def process(self, block):
        return -block


# Each sound's loudness (peak, after its filters and volume), refreshed by the mixer every block,
# so a filter can follow another sound (Ducking). Keyed by source id.
SOUND_LEVELS: dict[str, float] = {}


@_audio("ducking", "Ducking", [
    Field("sound_id", "When this plays", ""),
    Field("amount_db", "Lower by", -15.0, -60.0, 0.0, 0.5, " dB"),
    Field("threshold_db", "Starts at", -35.0, -60.0, 0.0, 0.5, " dB"),
    Field("attack_ms", "Fade down", 60, 1, 2000, 1, " ms"),
    Field("hold_ms", "Hold", 300, 0, 5000, 1, " ms"),
    Field("release_ms", "Fade up", 500, 1, 5000, 1, " ms"),
])
class Ducking(AudioFilter):
    """Lowers this sound while another one is playing (music under your mic, game under alerts)."""

    def __init__(self, settings):
        super().__init__(settings)
        self.gain = 1.0
        self.held = 0.0

    def process(self, block):
        s = self.settings
        n = len(block)
        if not n:
            return block
        block_s = n / SAMPLE_RATE
        level = SOUND_LEVELS.get(str(s["sound_id"]), 0.0)
        if s["sound_id"] and level > db_to_gain(float(s["threshold_db"])):
            self.held = float(s["hold_ms"]) / 1000
        else:
            self.held = max(0.0, self.held - block_s)
        target = db_to_gain(float(s["amount_db"])) if self.held > 0 else 1.0
        start = self.gain
        if abs(target - start) < 1e-4:
            self.gain = target
            return block if target == 1.0 else block * np.float32(target)
        tau = float(s["attack_ms"] if target < start else s["release_ms"]) / 1000
        self.gain = start + (target - start) * (1 - math.exp(-block_s / max(tau, 1e-3)))
        return block * np.linspace(start, self.gain, n, dtype=np.float32)[:, None]


class FFmpegAudioFilter(AudioFilter):
    """Runs one of FFmpeg's audio filters (fast C code) through PyAV, one block at a time.

    Some FFmpeg filters hold a few ms of audio back; the first blocks are padded with silence so
    every call still returns exactly as many samples as it was given."""

    def graph_spec(self) -> list[tuple[str, str | dict]]:  # [(filter name, its arguments, or options by name)]
        raise NotImplementedError

    def __init__(self, settings):
        super().__init__(settings)
        self._graph = None
        self._built_for: tuple | None = None
        self._pts = 0
        self._pending = np.zeros((0, 2), dtype=np.float32)

    def _build(self, spec: list[tuple[str, str]]) -> None:
        import av

        self._graph = None  # the old one goes now, not whenever Python's cycle collector gets to it
        graph = av.filter.Graph()
        # One thread: left to choose, FFmpeg starts a pool per graph (15 on the user's PC), kept until the graph
        # is collected; every settings change made a new graph. A block of sound is far too small to share out.
        graph.threads = 1
        last = graph.add_abuffer(format="fltp", sample_rate=SAMPLE_RATE, layout="stereo")
        for name, args in [*spec, ("aformat", "sample_fmts=fltp:channel_layouts=stereo")]:  # same shape out
            node = graph.add(name, **args) if isinstance(args, dict) else graph.add(name, args)
            last.link_to(node)
            last = node
        sink = graph.add("abuffersink")
        last.link_to(sink)
        graph.configure()
        self._graph, self._built_for, self._pts = graph, tuple(spec), 0

    def engine_text(self) -> str:
        """The chain as the engine's mixer runs it (sprigcore.SoundMixer.set_filters FILTER_GRAPH): a filter a line,
        "name<TAB>args", options given by name quoted (a Windows path's "C:" would end the argument)."""
        lines = []
        for name, args in self.graph_spec():
            if isinstance(args, dict):
                args = ":".join(f"{k}='" + str(v).replace("\\", "/").replace("'", "'\\''") + "'"
                                for k, v in args.items())
            lines.append(f"{name}\t{args}" if args else name)
        return "\n".join(lines)

    def process(self, block):
        import av

        spec = self.graph_spec()
        if tuple(spec) != self._built_for:
            self._build(spec)  # settings changed: a fresh graph (FFmpeg filters are fixed once set up)
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(block.T, dtype=np.float32), format="fltp",
                                           layout="stereo")
        frame.sample_rate, frame.pts = SAMPLE_RATE, self._pts
        self._pts += len(block)
        self._graph.push(frame)
        pulled = [self._pending]
        while True:
            try:
                out = self._graph.pull()
            except (av.BlockingIOError, av.EOFError):
                break
            pulled.append(out.to_ndarray().T.astype(np.float32, copy=False))
        joined = np.concatenate(pulled) if len(pulled) > 1 else self._pending
        n = len(block)
        if len(joined) < n:
            joined = np.concatenate([np.zeros((n - len(joined), 2), np.float32), joined])
        self._pending = joined[n:]
        return joined[:n]


def _lin(db: float) -> float:
    return float(db_to_gain(float(db)))


@_audio("eq3", "Equalizer", [
    Field("low_db", "Low (250 Hz)", 0.0, -20.0, 20.0, 0.1, " dB"),
    Field("mid_db", "Mid (1.5 kHz)", 0.0, -20.0, 20.0, 0.1, " dB"),
    Field("high_db", "High (5 kHz)", 0.0, -20.0, 20.0, 0.1, " dB"),
])
class Equalizer3(FFmpegAudioFilter):
    """Bass below ~250 Hz, mids around 1.5 kHz, treble above ~5 kHz."""

    def graph_spec(self):
        s = self.settings
        return [("bass", f"g={float(s['low_db']):.2f}:f=250"),
                ("equalizer", f"f=1500:t=q:w=0.8:g={float(s['mid_db']):.2f}"),
                ("treble", f"g={float(s['high_db']):.2f}:f=5000")]


@_audio("expander", "Expander", [
    Field("ratio", "Ratio", 2.0, 1.0, 20.0, 0.1, ":1"),
    Field("threshold_db", "Threshold", -40.0, -60.0, 0.0, 0.5, " dB"),
    Field("attack_ms", "Attack", 10, 1, 100, 1, " ms"),
    Field("release_ms", "Release", 50, 1, 1000, 1, " ms"),
])
class Expander(FFmpegAudioFilter):
    """The gentle cousin of the noise gate: quiet sounds (room noise, breaths) get quieter still."""

    def graph_spec(self):
        s = self.settings
        return [("agate", f"mode=downward:threshold={_lin(s['threshold_db']):.6f}:ratio={float(s['ratio']):.2f}"
                          f":attack={float(s['attack_ms']):.1f}:release={float(s['release_ms']):.1f}:range=0.001:detection=peak:knee=1")]


@_audio("upward_compressor", "Upward Compressor", [
    Field("ratio", "Ratio", 1.5, 1.0, 20.0, 0.1, ":1"),
    Field("threshold_db", "Threshold", -20.0, -60.0, 0.0, 0.5, " dB"),
    Field("attack_ms", "Attack", 10, 1, 100, 1, " ms"),
    Field("release_ms", "Release", 50, 1, 1000, 1, " ms"),
])
class UpwardCompressor(FFmpegAudioFilter):
    """Lifts quiet parts toward the threshold: soft voices come forward without loud ones getting louder."""

    def graph_spec(self):
        s = self.settings
        return [("acompressor", f"mode=upward:threshold={_lin(s['threshold_db']):.6f}:ratio={float(s['ratio']):.2f}"
                                f":attack={float(s['attack_ms']):.1f}:release={float(s['release_ms']):.1f}"
                                ":detection=peak:knee=1")]


NOISE_METHODS = (("standard", "Standard"), ("rnnoise", "RNNoise"))


@functools.cache
def rnnoise_model() -> str:
    """The voice model RNNoise runs with (data/rnnoise), or "" when this FFmpeg can't run RNNoise. Looked up once:
    it was asked on the sound thread, and the file check waited on a busy hard drive (AMD E2 laptop, 0.6 build 5:
    the sound thread was caught in it 17 times in one session)."""
    from importlib import resources

    try:
        import av

        if "arnndn" not in av.filter.filters_available:
            return ""
        path = resources.files("sprigcast.data").joinpath("rnnoise", "voice.rnnn")
        return str(path) if path.is_file() else ""
    except Exception:  # noqa: BLE001 (Standard runs instead)
        return ""


@_audio("noise_suppression", "Noise Suppression", [
    Field("method", "Method", "standard", choices=NOISE_METHODS),
    Field("amount_db", "Suppression", 12.0, 1.0, 97.0, 1.0, " dB", show_when=("method", ("standard",))),
    Field("mix", "Amount", 100, 0, 100, 1, "%", show_when=("method", ("rnnoise",))),
])
class NoiseSuppression(FFmpegAudioFilter):
    """Takes out background noise while you talk, not just between words. Standard (FFT) takes out steady noise
    (fans, hum, hiss) and is light on any PC. RNNoise is a small neural network trained on speech: it also takes
    out keyboard clicks and other sudden noise, for about the same CPU (measured: 1.7% of one core vs 1.1%)."""

    def graph_spec(self):
        s = self.settings
        if s.get("method") == "rnnoise":
            model = rnnoise_model()
            if model:  # a path as an option, not in the text: Windows paths' "C:" would end the argument
                return [("arnndn", {"m": model, "mix": f"{max(0, min(100, int(s.get('mix', 100)))) / 100:.2f}"})]
        return [("afftdn", f"nr={float(s['amount_db']):.1f}:nf=-50:tn=1")]


@_audio("low_cut", "Low Cut", [
    Field("hz", "Cut below", 100, 20, 400, 5, " Hz"),
])
class LowCut(FFmpegAudioFilter):
    """Takes out rumble below a pitch: desk bumps, fans, a boomy mic. Voices keep their body."""

    def graph_spec(self):
        return [("highpass", f"f={int(self.settings['hz'])}:p=2")]


@_audio("de_esser", "De-esser", [
    Field("amount", "Amount", 0.5, 0.0, 1.0, 0.05),
    Field("hz", "Around", 6000, 3000, 12000, 100, " Hz"),
])
class DeEsser(FFmpegAudioFilter):
    """Softens sharp "s" and "sh" sounds that hiss on a bright mic."""

    def graph_spec(self):
        s = self.settings
        return [("deesser", f"i={float(s['amount']):.2f}:m=0.5:f={int(s['hz']) / SAMPLE_RATE * 2:.4f}:s=o")]


@_audio("echo_reducer", "Echo Reducer", [
    Field("amount", "Amount", 70, 0, 100, 1, "%"),
    Field("room_s", "Room echo", 0.5, 0.2, 2.0, 0.05, " s"),
    Field("most_db", "Most reduction", 12.0, 3.0, 30.0, 0.5, " dB"),
])
class EchoReducer(AudioFilter):
    """Takes the room's echo off a voice (user 2026-11-26: a phone mic across the room). The echo heard now is
    what was said a moment ago, fading at the room's pace ("Room echo": how long a clap takes to die away). So
    for each pitch, what the room still holds of the last 50 ms is worked out from what came in then, and that
    much is taken out, never more than "Most reduction". Your own words, louder than their echo, pass. Light:
    two small FFTs per 5 ms, the same gain for both ears; about 10 ms of delay."""

    SIZE = 512  # frame: 10.7 ms at 48 kHz
    HOP = SIZE // 2
    LATE_S = 0.05  # sound older than this counts as the room's, not your voice's

    def __init__(self, settings):
        super().__init__(settings)
        n = self.SIZE
        self.window = np.sqrt(0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)).astype(np.float32)  # sqrt-Hann: whole again at 50%
        self.late = max(1, round(self.LATE_S * SAMPLE_RATE / self.HOP))
        self.inbox = np.zeros((n, 2), np.float32)  # the last frame's worth of input
        self.got = 0  # input since the last frame
        self.tail = np.zeros((n, 2), np.float32)  # overlap-add still to finish
        self.ready = np.zeros((self.HOP, 2), np.float32)  # finished output not given out yet (a hop of delay)
        self.history = np.zeros((self.late, n // 2 + 1), np.float32)  # the last few frames' power, oldest first
        self.at = 0
        self.gain = np.ones(n // 2 + 1, np.float32)
        self.smooth = np.zeros(n // 2 + 1, np.float32)

    def _frame(self) -> np.ndarray:
        s = self.settings
        spec = np.fft.rfft(self.inbox * self.window[:, None], axis=0)
        now = (np.abs(spec) ** 2).mean(axis=1).astype(np.float32)
        self.smooth = 0.5 * self.smooth + 0.5 * now  # steadier than one frame's power: fewer wrong guesses
        power = self.smooth
        old = self.history[self.at].copy()  # self.late frames ago (a copy: the row is written next)
        self.history[self.at] = power
        self.at = (self.at + 1) % self.late
        decay = 3 * math.log(10) / max(0.05, float(s["room_s"]))  # energy falls 60 dB in room_s
        held = old * math.exp(-2 * decay * self.late * self.HOP / SAMPLE_RATE)
        amount = 1.5 * max(0.0, min(1.0, float(s["amount"]) / 100))  # 100%: a little more than the guess
        floor = db_to_gain(-abs(float(s["most_db"])))
        wanted = np.clip(1.0 - amount * held / (power + 1e-10), floor * floor, 1.0)  # in power
        wanted = np.sqrt(wanted)
        wanted[1:-1] = (wanted[:-2] + 2 * wanted[1:-1] + wanted[2:]) / 4  # neighbors agree: no warbling tones
        # Down fast (the echo goes as soon as it starts), back up a little slower (no pumping).
        self.gain = np.where(wanted < self.gain, wanted, 0.3 * self.gain + 0.7 * wanted).astype(np.float32)
        out = np.fft.irfft(spec * self.gain[:, None], n=self.SIZE, axis=0).astype(np.float32)
        return out * self.window[:, None]

    def process(self, block: np.ndarray) -> np.ndarray:
        block = np.asarray(block, np.float32)
        n = len(block)
        done = [self.ready]
        at = 0
        while at < n:
            take = min(self.HOP - self.got, n - at)
            self.inbox[:-take] = self.inbox[take:]
            self.inbox[-take:] = block[at:at + take]
            at += take
            self.got += take
            if self.got == self.HOP:  # a frame: its first hop is finished
                self.got = 0
                self.tail += self._frame()
                done.append(self.tail[:self.HOP].copy())
                self.tail[:-self.HOP] = self.tail[self.HOP:]
                self.tail[-self.HOP:] = 0
        out = np.concatenate(done)
        self.ready = out[n:]
        return out[:n]


# Filters made for speech, skipped on a sound in Music Mode (audio/mixer.is_music_mode): they cut quiet notes, pump
# sustained ones, dull cymbals or duck the music itself. Gain, EQ, compressor, limiter and polarity still run.
MUSIC_SKIPS = frozenset({"noise_gate", "noise_suppression", "ducking", "de_esser", "echo_reducer", "low_cut",
                         "expander", "upward_compressor"})


def music_filters(filters: list, music: bool) -> list:
    """The filters a sound runs: all of them, or in Music Mode those that aren't made for speech."""
    return [f for f in filters if f.kind not in MUSIC_SKIPS] if music else filters


class AudioChain:
    """A source's enabled audio filters, run in list order. Rebuilt by the engine when they change."""

    def __init__(self, filters, role: str = "live"):
        """role: "live" for the sound itself, "draft" for the Filters window's preview (a VST filter runs its own
        copy of the plugin for each)."""
        self.signature = _signature(filters)
        self.role = role
        self.processors: list[AudioFilter] = []
        for flt in filters:
            info = _KINDS.get(flt.kind)
            if not flt.enabled or info is None or info.media != "audio" or info.processor is None:
                continue
            proc = info.processor(settings_for(flt.kind, flt.settings))
            proc.filter_id, proc.role = flt.id, role
            self.processors.append(proc)

    def matches(self, filters) -> bool:
        return self.signature == _signature(filters)

    def update(self, filters) -> bool:
        """Push new settings into the existing processors (keeps their state). False if the chain changed shape."""
        wanted = [f for f in filters if f.enabled and _KINDS.get(f.kind) and _KINDS[f.kind].media == "audio"
                  and _KINDS[f.kind].processor is not None]
        if len(wanted) != len(self.processors) or any(
            type(p) is not _KINDS[f.kind].processor for p, f in zip(self.processors, wanted)
        ):
            return False
        for proc, flt in zip(self.processors, wanted):
            proc.settings = settings_for(flt.kind, flt.settings)
            proc.filter_id = flt.id
        self.signature = _signature(filters)
        return True

    def process(self, block: np.ndarray) -> np.ndarray:
        for proc in self.processors:
            block = proc.process(block)
        return block


def _signature(filters) -> tuple:
    return tuple((f.id, f.kind, f.enabled, tuple(sorted(f.settings.items()))) for f in filters)


from sprigcast.core import vst as _vst  # noqa: E402 (VST plugins: a filter of their own, run by a helper)

_vst.register()


# Voices (core/voices.py): the voice changer -------------------------------------------------------------------------

from sprigcast.core import voices as _voices  # noqa: E402


class VoiceFilter(FFmpegAudioFilter):
    """A voice from core/voices.py. The engine runs it as its own voice step (pitch and formant, the blocks, the
    original mixed back in: audio/native_mixer.py); this Python copy runs the blocks and moves the pitch the old way.
    A streamer's own voice rests while a viewer's (voice_timed) is on: "resting_until" in its settings."""

    def voice(self):
        now = time.time()
        if float(self.settings.get("resting_until") or 0) > now:
            return None
        until = float(self.settings.get("until") or 0)
        if until and until < now:  # a viewer's voice whose time is up (in case nothing took it off)
            return None
        return _voices.voice_for(self.settings)

    def graph_spec(self):
        voice = self.voice()
        if voice is None:
            return []
        return [*_voices.fallback_pitch(voice.pitch), *voice.graph()]

    def engine_step(self) -> tuple[tuple[float, float, float], str]:
        """(pitch, formant, mix) and the blocks' graph text, as sprigcore's FILTER_VOICE takes them. No voice:
        (0, 0, 0) and "", so the step stays in place and the next voice starts without a gap."""
        voice = self.voice()
        if voice is None:
            return (0.0, 0.0, 0.0), ""
        lines = []
        for name, args in voice.graph():
            lines.append(f"{name}\t{args}" if args else name)
        return (voice.pitch, voice.formant, voice.mix), "\n".join(lines)


def _voice_choices() -> tuple[tuple[str, str], ...]:
    return (("", "None"), *((v.id, v.name) for v in sorted(_voices.BUILT_IN, key=lambda v: v.name.casefold())),
            (_voices.CUSTOM, "My Own Voice"))


def _voice_status(source_id: str) -> str:
    return tr("About {ms} ms later with a pitch change. With Monitor on you hear it in your headphones too.",
              ms=str(_voices.LATENCY_MS))


_VOICE_FIELDS = [
    Field("voice", "Voice", "", choices=_voice_choices()),
    Field("recipe", "Recipe", "", hidden=True),  # My Own Voice's recipe (Make a Voice), as JSON
    Field("resting_until", "Resting until", 0.0, 0.0, 1e12, hidden=True),
]
_KINDS["voice"] = FilterKind("voice", "Voice", "audio", list(_VOICE_FIELDS), VoiceFilter, status=_voice_status)
# A voice a viewer or a Sprout puts on for a while (voice_actions.py): never offered, never saved for long.
_KINDS["voice_timed"] = FilterKind("voice_timed", "Viewer Voice", "audio",
                                   [*_VOICE_FIELDS, Field("until", "Until", 0.0, 0.0, 1e12, hidden=True)],
                                   VoiceFilter, offered=False)
