"""Scene collection: canvases, sources, scenes, outputs. Saved as JSON."""

from __future__ import annotations

import copy
import json
import logging
import math
import operator
import re
import threading
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator

log = logging.getLogger(__name__)

FORMAT_VERSION = 2


DOWNSCALE_FILTERS = ("bilinear", "area", "bicubic", "lanczos")
# A video, image or colour can change by bloom: settings["per_bloom_on"] turns it on and settings["per_bloom"]
# holds {bloom id: {"path": ...} or {"color": ...}}. A bloom with nothing set shows the source's own setting.
PER_BLOOM_ON, PER_BLOOM = "per_bloom_on", "per_bloom"
PER_BLOOM_KEYS = {"media": "path", "image": "path", "color": "color"}


class Canvas(BaseModel):
    """A canvas: the base size you build on. Viewers and recordings get the output size (scaled down if set)."""

    id: str  # "horizontal", "vertical"
    width: int
    height: int
    fps: int = 60
    enabled: bool = True
    output_short_side: int | None = None  # what's sent out: short side scaled to this (720: 1280x720); None = base
    downscale: Literal["bilinear", "area", "bicubic", "lanczos"] = "bicubic"  # how the output is scaled down

    def output_size(self) -> tuple[int, int]:
        """The size streams and recordings get by default: the base size, or scaled to output_short_side."""
        short = min(self.width, self.height)
        if not self.output_short_side or short <= self.output_short_side:
            return self.width, self.height
        k = self.output_short_side / short
        return max(2, round(self.width * k / 2) * 2), max(2, round(self.height * k / 2) * 2)


def new_filter_id(taken=()) -> str:
    """An id for a new filter that no filter has had: random, so one taken off never hands its id to the next
    (a new Backdrop came out as "filter-2", the id a removed Pixelate on another source had; an app that keeps
    ids would have taken one for the other. PC, 2026-11-21)."""
    import uuid

    while True:
        fid = f"filter-{uuid.uuid4().hex[:8]}"
        if fid not in taken:
            return fid


CANVAS_SHARED_KINDS = ("background_effect", "freeze")  # change the source itself: one for both canvases


SHAREABLE_KINDS = ("browser", "image", "camera")  # set up twice the same way, they can be one (shareable_copies)
_SETUP_LOOSE = ("keep_running", "never_rest")  # differences that don't stop two copies being one


def _same_setup(a: SourceConfig, b: SourceConfig) -> bool:
    """Two sources that would show the same picture: the same settings (but for staying awake), and the same
    filters of the kinds that change the source itself or its sound (those can't differ by canvas)."""
    def setup(s: SourceConfig) -> dict:
        return {k: v for k, v in s.settings.items() if k not in _SETUP_LOOSE}

    def fixed(s: SourceConfig) -> list:
        return [(f.kind, f.enabled, f.settings) for f in s.filters if canvas_shared(f.kind)]

    return setup(a) == setup(b) and fixed(a) == fixed(b)


def canvas_shared(kind: str) -> bool:
    """A filter kind that stays the same on both canvases: sound filters, and the ones that change the source
    itself (a Background cut-out is worked out once per picture; a Freeze holds the source's picture)."""
    if kind in CANVAS_SHARED_KINDS:
        return True
    from sprigcast.core.filters import filter_kind

    info = filter_kind(kind)
    return info is not None and info.media == "audio"


class Filter(BaseModel):
    """An effect on a source (color correction, chroma key, noise gate...). See core/filters.py."""

    id: str
    kind: str
    name: str
    enabled: bool = True
    settings: dict[str, Any] = Field(default_factory=dict)


# plugins that gained a vertical twin (tall_twin) after gardens already held them (kind -> the twin's size): see
# SceneCollection.tall_twins, run on every garden as it opens
TALL_TWINS: dict[str, tuple[int, int]] = {"acorn_toss": (1080, 1920)}
# plugins the engine once laid over every bloom by itself (Acorn Toss's Show on Every Bloom and Shows In), now a sprig
# the streamer places: see SceneCollection.place_by_hand, run once on every garden as it opens
# kind -> its picture's size, kept here so the move needs no plugin loaded (a start in Safe Mode loads none: Alder)
LAID_OVER: dict[str, tuple[int, int]] = {"acorn_toss": (1920, 1080)}
# plugins that were a leaf and became a tool (kept in Tools > Plugins, with no leaf): see SceneCollection.retire_leaves,
# run on every garden as it opens. Critter Faces (user 2026-12-27: "do not add it as a sprig, if installed it goes into
# tools, plugin"): its filter is drawn on the camera itself now (core/worn.py)
RETIRED_LEAVES: tuple[str, ...] = ("critter_faces",)


class SourceConfig(BaseModel):
    """A source defined once and referenced by id from any number of scenes."""

    id: str
    kind: str  # "color", "image", later "display_capture", "camera", ...
    name: str
    settings: dict[str, Any] = Field(default_factory=dict)
    filters: list[Filter] = Field(default_factory=list)  # applied top to bottom
    # A canvas's own picture filters (Filters → "Same on both canvases" off): canvas id -> the list its placements
    # there are drawn with, in place of `filters`. One source still runs once; only the drawing differs. Sound
    # filters and the ones that change the source itself (CANVAS_SHARED_KINDS) stay in `filters`, for both.
    canvas_filters: dict[str, list[Filter]] = Field(default_factory=dict)
    # Copies it took the place of (Garden check → Share): their names and ids, each for the one canvas the copy
    # was on. An app that names the copy reaches this source there only (show, hide, filters).
    canvas_names: dict[str, str] = Field(default_factory=dict)  # copy's name -> canvas id
    # A sprig's placement that shares its filters with its other canvas's (share_filters): each filter kind's
    # [on, settings] at the last sync, so only what changed since carries over. Empty: all of it carries.
    filters_synced: dict[str, list] = Field(default_factory=dict)
    former_ids: dict[str, str] = Field(default_factory=dict)  # copy's id -> canvas id
    _was_gradient: bool = PrivateAttr(default=False)  # it was read as a Gradient plugin's (see adopt_gradients)

    @model_validator(mode="after")
    def _gradient_is_color(self) -> "SourceConfig":
        """(user 2026-12-28) the Gradient plugin is part of Color now: one saved, pasted or imported from before
        becomes a Color with the same picture, keeping its id, name, places and filters."""
        if self.kind == "gradient":
            from sprigcast.sources.color import from_gradient

            self.settings = from_gradient(self.settings)
            self.kind = "color"
            self._was_gradient = True
        return self

    @field_validator("filters", mode="before")
    @classmethod
    def _drop_retired_filters(cls, value):
        """Filters of features taken out of SprigCast (docs/REVISIT.md) leave older gardens as they load."""
        if isinstance(value, list):
            return [f for f in value if not (isinstance(f, dict) and _retired_filter(f))]
        return value


# Each kind's id prefixes: the first is what a new source gets, the rest are spellings ids had before (the kind's
# own name, or its first word), which still find the source (SceneCollection.source_by_id).
SOURCE_ID_PREFIXES: dict[str, tuple[str, ...]] = {
    "camera": ("capture", "camera"),
    "display_capture": ("display", "display_capture", "display-capture"),
    "window_capture": ("window", "window_capture", "window-capture"),
    "game_capture": ("game", "game_capture", "game-capture"),
    "audio_input": ("audio-in", "audio_input", "audio-input", "audio"),
    "audio_output": ("audio-out", "audio_output", "audio-output", "audio"),
    "app_audio": ("app-audio", "app_audio", "app"),
}


def source_id_prefix(kind: str) -> str:
    """What a new source's id starts with: capture for a camera or capture card, audio-in... (a plugin's kind: its
    own name, with dashes)."""
    known = SOURCE_ID_PREFIXES.get(kind)
    return known[0] if known else kind.replace("_", "-")


RETIRED_FILTER_KINDS = ("background",)  # Background remover (removed 2026-11-17)


def _retired_filter(flt: dict) -> bool:
    """A filter of a feature taken out: the Background remover's, or a VST filter from before 2026-11-17 (it ran
    plugins inside SprigCast, saved as "plugin_file"; today's runs them in a helper, saved as "plugin")."""
    if flt.get("kind") in RETIRED_FILTER_KINDS:
        return True
    settings = flt.get("settings")
    return flt.get("kind") == "vst" and isinstance(settings, dict) and "plugin_file" in settings

ALIGNS = ("top_left", "top", "top_right", "left", "center", "right", "bottom_left", "bottom", "bottom_right")
BOUNDS = ("off", "fit", "fill", "stretch", "fill_same")  # off: drawn at its scale; else squeezed into a box of
# bounds_size. fill_same: fills a box of its own shape (landscape in landscape) and fits one turned the other way
# (a phone turned portrait on a landscape canvas), decided for each picture as it comes


def align_share(align: str) -> tuple[float, float]:
    """How far across and down a box the pin point sits: top_left (0, 0), center (0.5, 0.5)..."""
    i = ALIGNS.index(align) if align in ALIGNS else 4
    return (i % 3) / 2, (i // 3) / 2


HUG = "hug"  # a plugin sprig's placement: the crop SprigCast last set so its box hugs the card (hug_cards)
HUG_OFF = "hug_off"  # ...the user uncropped it by hand: its box stays the whole canvas (fit_box)
HUG_THING = "hug_thing"  # ...it holds a thing or a group, not a plugin's card: its hug never moves anything
HUG_SLACK = 24  # canvas pixels such a hug may be too big before it shrinks: a clock's box doesn't change every second
HUG_PAD = 2  # canvas pixels kept round the card, so an edge's soft shadow isn't cut
CARD_H = "card_h"  # the same for its height, for a box that is each picture's own (box_follows)
CARD_PUSHED = "card_pushed"  # a corner card's settings: how far each place was pushed left to stay on the canvas
CARD_W = "card_w"  # a clock card's settings: the box width its places are laid out for (keep_cards_put)


def item_key(scene_id: str, source_id: str) -> str:
    """How an item is told apart from its source in the engines' effect tables: the bloom or sprig it sits in
    and its source (a scene shows a source once)."""
    return f"{scene_id}/{source_id}"


LEAF_TRANSITIONS = ("none", "fade", "slide", "swipe")  # (user 2026-12-09 "basic transitions, no need for stingers")
LEAF_DIRECTIONS = ("left", "right", "up", "down")


class LeafTransition(BaseModel):
    """How a leaf shows or hides (Show Transition / Hide Transition, user 2026-12-09): played whenever its eye,
    a hotkey, a Seed, the Control API or a sprig's state shows or hides it. "none": it pops, as before.
    slide: in from (or out to) that side of the canvas; swipe: revealed (or wiped away) from that side."""

    kind: Literal["none", "fade", "slide", "swipe"] = "none"
    direction: Literal["left", "right", "up", "down"] = "left"
    duration_ms: int = 300

    @field_validator("duration_ms")
    @classmethod
    def _sane(cls, value: int) -> int:
        return max(0, min(5000, int(value)))

    @property
    def plays(self) -> bool:
        return self.kind != "none" and self.duration_ms > 0


class SceneItem(BaseModel):
    source: str
    x: float = 0.0  # top-left corner of its box (unrotated), canvas pixels
    y: float = 0.0
    scale: float = 1.0
    # Height scale when the item is stretched (aspect unlocked); None keeps the shape (= scale).
    scale_y: float | None = None
    rotation: float = 0.0  # degrees, clockwise, around the pin point
    # (user 2026-12-06 "transforms should have the option to flip horizontal axis or vertical") mirrored left to
    # right / upside down, for good. Drawn as Hang's half turn (filters.with_flips), so neither engine needs more.
    flip_x: bool = False
    flip_y: bool = False
    align: str = "center"  # the pin point: rotation turns around it and Place's X and Y are where it is
    crop: tuple[int, int, int, int] = (0, 0, 0, 0)  # left, top, right, bottom in source pixels
    bounds: str = "off"  # see BOUNDS
    bounds_size: tuple[float, float] = (0.0, 0.0)  # the box, canvas pixels (bounds on)
    bounds_align: str = "center"  # where the picture sits in its box when it doesn't fill it
    visible: bool = True
    locked: bool = False
    show_transition: LeafTransition | None = None  # None / kind "none": it pops in, as before
    hide_transition: LeafTransition | None = None
    # Effects on this item only (Pixelate, Blackout, Barrel roll, Freeze), not on its source wherever else it
    # shows (user 2026-11-20). Plugin kinds; they do nothing while their plugin isn't added.
    effects: list[Filter] = Field(default_factory=list)

    @property
    def sy(self) -> float:
        """The height scale: scale_y when stretched, else the same as the width scale."""
        return self.scale if self.scale_y is None else self.scale_y

    @property
    def bounded(self) -> bool:
        return self.bounds in BOUNDS[1:] and self.bounds_size[0] > 0 and self.bounds_size[1] > 0

    def drawn_size(self, source_size: tuple[int, int]) -> tuple[float, float]:
        """Width and height of its box on the canvas, in canvas pixels (crop and both scales, or the bounds)."""
        if self.bounded:
            return self.bounds_size
        w, h = self.cropped_size(source_size)
        return w * self.scale, h * self.sy

    def cropped_size(self, source_size: tuple[int, int]) -> tuple[int, int]:
        w, h = source_size
        left, top, right, bottom = self.crop
        return max(0, w - left - right), max(0, h - top - bottom)

    def picture_scale(self, source_size: tuple[int, int]) -> tuple[float, float]:
        """The scales the picture is actually drawn at (the bounds decide them when on)."""
        if not self.bounded:
            return self.scale, self.sy
        cw, ch = self.cropped_size(source_size)
        if not cw or not ch:
            return self.scale, self.sy
        bw, bh = self.bounds_size
        if self.bounds == "stretch":
            return bw / cw, bh / ch
        fill = self.bounds == "fill" or (self.bounds == "fill_same" and (cw >= ch) == (bw >= bh))
        k = (max if fill else min)(bw / cw, bh / ch)
        return k, k

    def picture_rect(self, source_size: tuple[int, int]) -> tuple[float, float, float, float]:
        """The whole (cropped) picture inside its box: left, top, width, height; may spill out with "fill"."""
        cw, ch = self.cropped_size(source_size)
        sx, sy = self.picture_scale(source_size)
        pw, ph = cw * sx, ch * sy
        if not self.bounded:
            return 0.0, 0.0, pw, ph
        bw, bh = self.bounds_size
        bx, by = align_share(self.bounds_align)
        return (bw - pw) * bx, (bh - ph) * by, pw, ph

    def pin(self, source_size: tuple[int, int]) -> tuple[float, float]:
        """Where the pin point is on the canvas (rotation never moves it)."""
        w, h = self.drawn_size(source_size)
        ax, ay = align_share(self.align)
        return self.x + w * ax, self.y + h * ay

    def set_pin(self, source_size: tuple[int, int], x: float, y: float) -> None:
        w, h = self.drawn_size(source_size)
        ax, ay = align_share(self.align)
        self.x, self.y = x - w * ax, y - h * ay

    def set_align(self, source_size: tuple[int, int], align: str) -> None:
        """A new pin point, keeping the picture exactly where it is on the canvas."""
        before = self.quad(source_size)
        self.align = align
        after = self.quad(source_size)
        if before and after:
            self.x += before[0][0] - after[0][0]
            self.y += before[0][1] - after[0][1]

    def box(self, source_size: tuple[int, int]) -> list[tuple[float, float]]:
        """Its box's corners on the canvas (top-left, top-right, bottom-left, bottom-right), rotation applied.

        The same as quad()'s corners unless bounds leave room around the picture. Empty while the size is unknown."""
        if not self.quad(source_size):
            return []
        bw, bh = self.drawn_size(source_size)
        ax, ay = align_share(self.align)
        cx, cy = self.x + bw * ax, self.y + bh * ay
        rad = math.radians(self.rotation)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        ox, oy = -bw * ax, -bh * ay
        return [(cx + dx * cos_r - dy * sin_r, cy + dx * sin_r + dy * cos_r)
                for dx, dy in ((ox, oy), (ox + bw, oy), (ox, oy + bh), (ox + bw, oy + bh))]

    def quad(self, source_size: tuple[int, int]) -> list[tuple[float, float, float, float]]:
        """Corners as (x, y, u, v) in draw order top-left, top-right, bottom-left, bottom-right.

        x and y are canvas pixels; u and v are texture coordinates (0..1, v=0 is the image's top row).
        With bounds, the picture sits in its box (bounds_align) and "fill" cuts off what spills out.
        """
        sw, sh = source_size
        cw, ch = self.cropped_size(source_size)
        if sw == 0 or sh == 0 or cw == 0 or ch == 0:
            return []
        left, top, right, bottom = self.crop
        bw, bh = self.drawn_size(source_size)
        sx, sy = self.picture_scale(source_size)
        px, py, pw, ph = self.picture_rect(source_size)
        x0, y0, x1, y1 = max(0.0, px), max(0.0, py), min(bw, px + pw), min(bh, py + ph)  # the part inside the box
        if x1 <= x0 or y1 <= y0:
            return []
        u0, v0 = (left + (x0 - px) / sx) / sw, (top + (y0 - py) / sy) / sh
        u1, v1 = (left + (x1 - px) / sx) / sw, (top + (y1 - py) / sy) / sh
        ax, ay = align_share(self.align)
        cx, cy = self.x + bw * ax, self.y + bh * ay  # the pin point: everything turns around it
        rad = math.radians(self.rotation)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        ox, oy = -bw * ax, -bh * ay
        corners = [(ox + x0, oy + y0, u0, v0), (ox + x1, oy + y0, u1, v0), (ox + x0, oy + y1, u0, v1),
                   (ox + x1, oy + y1, u1, v1)]
        return [(cx + dx * cos_r - dy * sin_r, cy + dx * sin_r + dy * cos_r, u, v) for dx, dy, u, v in corners]


class SprigState(BaseModel):
    """A named look of a sprig for Live, like "Alert showing": the items it hides."""

    name: str
    hide: list[str] = Field(default_factory=list)  # source ids of the sprig's items hidden in this state


STATE_FADE_S = 0.3  # how long items take to fade in or out when a sprig changes state


class Scene(BaseModel):
    """A show (a main scene you switch to on air) or a part (a reusable piece placed inside other scenes).

    A part is laid out on its canvas's size and appears in other scenes through a source of kind
    "scene" whose settings name it ({"scene": part id}). Parts are never shown on air by themselves.

    A part can have one layout per canvas shape: its other shapes are scenes with `shape_of` set to
    the main part's id. A show on the vertical canvas then gets the part's vertical layout, and falls
    back to the main layout when there is none.
    """

    id: str
    name: str
    canvas: str
    kind: Literal["show", "part"] = "show"
    linked_to: str | None = None  # switching to that scene also switches to this one
    shape_of: str | None = None  # parts only: this is the layout of that part for another canvas
    own_name: str | None = None  # a linked vertical sprig: its name before linking, given back on unlink
    folder: str | None = None  # shows and main parts: the SceneFolder it's listed under (just for tidiness)
    states: list[SprigState] = Field(default_factory=list)  # main parts only: looks to switch between in Live
    state: str | None = None  # main parts only: the current state's name; None shows the sprig as built
    overlay: bool = True  # shows only: the garden's Overlay (SceneCollection.overlay) is drawn on top of this one
    show_on_live: bool = True  # shows only: a button in Live mode (see live_scenes)
    items: list[SceneItem] = Field(default_factory=list)  # index 0 draws first (bottom)


FOLDER_COLOURS = ("#ff5fa2", "#3ddc84", "#4cc9f0", "#ffd23f", "#ff8c42", "#b388ff")


class SceneFolder(BaseModel):
    """A named group of shows on one canvas, like "Main Scenes", or of parts, like "Browser Scenes".

    Folders only organise the lists; they never change what's on air. Part folders hold parts of
    every shape, so their canvas is just where they were made.
    """

    id: str
    name: str
    canvas: str
    colour: str = FOLDER_COLOURS[0]
    collapsed: bool = False
    live: bool = False  # its shows are the buttons in Live mode (see live_scenes)
    holds: Literal["show", "part"] = "show"


# Shares of a portrait canvas's height that TikTok, Shorts and Reels cover with their own tabs (top) and
# captions (bottom), from app/safe_zones.py: corner cards and bands start inside the rest.
PORTRAIT_TOP, PORTRAIT_BOTTOM = 0.12, 0.225
CARD_ROW = 0.14  # a corner card's height, as a share of the canvas's short side (Stream timer, Now playing)
# (user 2026-12-08, Dew's PC pass: "the scaling you did make that the base size from now on, shape that is") the
# overlay family's cards (Goal Tracker, Ad Break, Break & End Guard, Roll Call, Fan Crown, First Five...) start one
# width: 480 on a 1920 x 1080 canvas, 508 on a 1080 x 1920 one, their height following each card's own shape. A
# class asks for it with own_sprig_height = CARD_START.
CARD_START = "card"
CARD_START_W, CARD_START_W_TALL = 480 / 1080, 508 / 1080  # shares of the canvas's short side
# On a whole portrait canvas, plugin cards, boards and the ticker start this much bigger than on a landscape one with
# the same short side, still clear of the phone apps' buttons (user 2026-12-25, 0.7 test build 4: "on vertical it
# seem the overlays are sized too small now"; at the short side's size a card was half as tall a share of the
# picture as on the horizontal canvas). Chat Walkers' vertical twin grows its walkers by the same.
PORTRAIT_GROW = 1.3
PART_KIND = "scene"  # source kind that places a part inside another scene
NESTED_FOLDER = "Nested Blooms"  # the folder of each bloom's own sprigs (Petal, build 16 row 31)
OLD_NESTED = "Nested Scenes"  # its name before: renamed as a garden loads
OVERLAY_SOURCE = "overlay~on~top"  # the Overlay's placement, only in the engine's copy (with_overlay)
SOUND_KINDS = ("audio_input", "audio_output", "app_audio")  # sounds: global, in no bloom, both shapes


def _bounds(items: list[SceneItem], sizes: dict[str, tuple[int, int]]) -> tuple[float, float, float, float] | None:
    """Left, top, right, bottom around the visible items whose size is known (rotation ignored)."""
    boxes = []
    for item in items:
        size = sizes.get(item.source)
        if not item.visible or not size:
            continue
        w, h = item.drawn_size(size)
        if w and h:
            boxes.append((item.x, item.y, item.x + w, item.y + h))
    if not boxes:
        return None
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _keep_between_edges(pos: float, length: float, extent: float, new_length: float, new_extent: float) -> float:
    """Where an item of new_length goes so it sits the same share of the way between the edges."""
    room, new_room = extent - length, new_extent - new_length
    if room <= 0 or new_room <= 0:
        return (pos + length / 2) * new_extent / extent - new_length / 2  # fills the axis: keep the centre
    return pos / room * new_room


class Output(BaseModel):
    id: str
    type: Literal["stream", "recording"]
    service: str | None = None
    account: str = ""  # YouTube channel or Kick username after Sign in ("" = not signed in): shown, never used to sign in
    name: str = ""  # a Custom RTMP place's own name (Dew, build 18, B3); "" = the service's label
    canvas: str
    bitrate_kbps: int = 6000
    key_ref: str | None = None  # name of the secret in the OS keyring, never the key itself
    server: str = ""  # ingest URL for services without a fixed one (TikTok, Kick, custom)
    # TikTok seems to give a new Stream Key for each live: when a live last went out on this place's key (0 = not yet);
    # a new key puts it back to 0. Going live again on a used key says to get a fresh one (never the key itself)
    key_used_at: float = 0.0
    enabled: bool = False  # included when you press Go live
    size: tuple[int, int] | None = None  # encoded size, e.g. (1280, 720); None = the canvas size
    fps: int | None = None  # None = the canvas fps
    bandwidth_test: bool = False  # Twitch only: stream reaches Twitch but viewers never see it
    twitch_account: bool = False  # Twitch only: fetch the key from the connected account at Go live
    enhanced: bool = False  # Twitch only: Enhanced Broadcasting (several qualities, chosen by Twitch)
    enhanced_vertical: bool = False  # with enhanced: also send the vertical canvas (Twitch dual format)
    enhanced_max_tracks: int = 0  # with enhanced: most qualities to send; 0 = let Twitch decide
    enhanced_max_kbps: int = 0  # with enhanced: most bandwidth for all qualities together; 0 = let Twitch decide
    ignore_recommendations: bool = False  # allow a bitrate above what the service accepts
    auto_bitrate: bool = True  # lower the bitrate when the upload struggles, climb back after (not with enhanced)
    # The sound it sends (user 2026-12-08, Game Awards co-stream): "stream" = everything you hear on stream, "vod" =
    # VOD-safe (the same less every sound kept out of VODs: Audio > a sound's VOD-safe switch, music by default),
    # so YouTube's live Content ID never hears the show while Twitch live does.
    audio: Literal["stream", "vod"] = "stream"
    # What Optimize lowered this place from, so it can give it back when fewer places are on or the upload tested
    # higher (Zoosie, build 15: cut from 1080p60 6000 to 2400 for four places, then streamed to two, never raised):
    # {"was": [width, height, fps, kbps] as you had it, "set": the same, as Optimize left it}. Changed by hand
    # since (not "set" any more): forgotten.
    optimize_cut: dict | None = None


class EncoderSettings(BaseModel):
    """How video is encoded (Settings › Going Live › Destinations → Quality), like OBS's NVENC options. x264 gets the closest match."""

    encoder: str = "auto"  # an FFmpeg encoder name (h264_nvenc, hevc_amf, libx264...); auto = best on this PC
    x264_preset: str = "veryfast"  # x264 (CPU) only: ultrafast .. slow
    x264_tune: str = ""  # x264 only: "", film, animation, grain, stillimage, zerolatency
    rate_control: Literal["cbr", "vbr", "cqp"] = "cbr"
    cq_level: int = 20  # with cqp: lower is better quality and bigger files
    keyint_sec: int = 2  # seconds between keyframes; 0 = auto (2)
    preset: Literal["p1", "p2", "p3", "p4", "p5", "p6", "p7"] = "p5"
    tuning: Literal["hq", "ll", "ull"] = "hq"
    multipass: Literal["disabled", "qres", "fullres"] = "disabled"
    profile: Literal["high", "main", "baseline"] = "high"
    lookahead: bool = False
    adaptive_quant: bool = True
    # With cbr: pad still pictures up to the full bitrate (filler data). Off sends only what the picture
    # needs, so a still screen uses far less upload; the stream link is then watched by output/link_watch.py.
    steady_bitrate: bool = True
    b_frames: int = 0  # none: SprigCast's own lighter NVENC path needs none (2 was the old default)
    audio_kbps: int = 160


# Sound tracks 1-5 a recording can keep, by the mixer track each one is (audio/mixer.py):
# 1 everything, 2 everything except sounds kept out of VODs (music), 3 voice, 4 and 5 your own picks.
AUDIO_TRACKS = ("recording", "vod", "voice", "track4", "track5")
TRACK_NAMES = ("Track 1", "Track 2", "Track 3", "Track 4", "Track 5")  # plain to start; renamed by you (user 2026-12-02)
OLD_TRACK_NAMES = ("Everything", "VOD-safe", "Voice")  # the names tracks 1-3 started with before: read as unnamed
AUDIO_DEVICE_KINDS = ("audio_input", "audio_output")


class RecordingSettings(BaseModel):
    folder: str = ""  # empty: Videos/SprigCast
    canvases: list[str] = Field(default_factory=lambda: ["horizontal", "vertical"])  # which canvases to record
    bitrate_kbps: int = 12000
    container: Literal["mkv", "mp4", "mov"] = "mkv"  # MOV: a Mac's own (QuickTime), offered there only
    # Clip length: 15, 30, 45 or 60 in Settings, or your own (Custom, 5 to 600 s: user 2026-12-14 "type in your own
    # seconds right now the max default to 60s")
    replay_seconds: int = 30
    clips_folder: str = ""  # where saved clips go; empty: the recordings folder's Clips (user 2026-12-14)
    clip_shapes: Literal["horizontal", "vertical", "both"] = "both"  # which canvases a clip saves
    clips_on_start: bool = False  # keep clips ready from the moment SprigCast opens
    # Clips kept ready with nothing streamed or recorded pause after this many minutes without a clip
    # saved (0: never). The buffer is an encoder running all the time: ~175 MB and ~11% of the GPU's
    # encoder for a whole idle hour on the user's PC.
    clips_idle_minutes: int = 15
    keep_screenshots: int = 0  # keep only the newest this many screenshots (0: keep all)
    keep_clips: int = 0  # keep only the newest this many clip files (0: keep all)
    voice_track: bool = True  # old setting, read once: now track 3 in audio_tracks (kept in step with it)
    audio_tracks: list[int] = Field(default_factory=lambda: [1, 3])  # which of sound tracks 1-5 recordings keep
    # Which sound tracks a saved clip keeps, each its own track in the file so an editor shows them apart (user
    # 2026-12-14: "if I want my game and mic only to be in the clip, so I set those tracks"): 1-5 as in Settings →
    # Audio → Tracks, and 0 the one Clips mix (what clips kept before, and still the start).
    clip_tracks: list[int] = Field(default_factory=lambda: [0])
    # Old "copy without" (a second file per canvas without some sources), replaced by Leaf Record (user 2026-12-15):
    # each leaf's own settings["leaf_record"] (output/source_record.py). Read once and dropped.
    source_record: bool = False
    source_record_hide: list[str] = Field(default_factory=list)
    short_side: int | None = None  # record shrunk so the short side is this (720: 1280x720); None = canvas size
    # Same as stream: while live, a canvas being streamed is recorded from the stream's own encoder (its size,
    # bitrate and stream sound) instead of a second encoder. Lighter on the PC, like OBS's "Same as stream".
    same_as_stream: bool = True  # on for everyone since the Settings review (2026-11-17): one encoder, not two
    # Split long recordings into several files, with nothing lost between them (0: one file). FAT32 drives
    # can't hold a file over 4 GB.
    record_when_live: bool = False  # going live starts a recording too, and ending the stream stops that one
    # Sound only (P1): the recording is just the sound, to "wav", "flac" or "mp3" (output/sound_record.py), with no
    # picture and no video encoder. "off": a normal recording.
    sound_only: Literal["off", "wav", "flac", "mp3"] = "off"
    # Each mic also as its own WAV beside the recording (P2), after its filters and volume, for editing.
    mic_files: bool = False
    split_minutes: int = 0
    split_gb: float = 0.0
    encoder: EncoderSettings = Field(default_factory=lambda: EncoderSettings(rate_control="vbr", audio_kbps=192, b_frames=0))
    # No B-frames for recordings: NVENC needs ~50 MB of extra GPU-mapped buffers per encoder for them,
    # and at recording bitrates the quality difference is invisible. Streams skip them too since 2026-11.

    @model_validator(mode="before")
    @classmethod
    def _tracks_from_voice(cls, data):
        """Files from before tracks 1-5: "voice_track" on means tracks 1 and 3, off means track 1."""
        if isinstance(data, dict) and "audio_tracks" not in data and "voice_track" in data:
            data = {**data, "audio_tracks": [1, 3] if data["voice_track"] else [1]}
        return data

    @model_validator(mode="after")
    def _tidy_tracks(self) -> "RecordingSettings":
        tracks = sorted({t for t in self.audio_tracks if 1 <= t <= len(AUDIO_TRACKS)})
        self.audio_tracks = tracks or [1]  # a recording always has sound
        self.voice_track = 3 in self.audio_tracks
        self.clip_tracks = sorted({t for t in self.clip_tracks if 0 <= t <= len(AUDIO_TRACKS)}) or [0]
        return self

    def track_ids(self) -> tuple[str, ...]:
        """The mixer tracks a recording keeps, in track order (see AUDIO_TRACKS)."""
        return tuple(AUDIO_TRACKS[t - 1] for t in self.audio_tracks)

    def clip_track_ids(self) -> tuple[str, ...]:
        """The mixer tracks a saved clip keeps, in order: "clips" (the Clips mix, 0) first, then tracks 1-5."""
        return tuple("clips" if t == 0 else AUDIO_TRACKS[t - 1] for t in self.clip_tracks)


# A to Z (user 2026-11-20: Voice, Game, TTS, SFX, Music, Browser and Other, alphabetical). SFX keeps the color the
# old Alerts type had, since most of its sounds go there.
# (user 2026-12-15) Browser is "Web Pages" now, like the leaf, still teal.
SOUND_TYPES = ({"name": "Game", "color": "blue"},
               {"name": "Music", "color": "violet"}, {"name": "Other", "color": "gray"},
               {"name": "Plugins", "color": "brown"}, {"name": "SFX", "color": "yellow"}, {"name": "TTS", "color": "orange"},
               {"name": "Voice", "color": "green"}, {"name": "Web Pages", "color": "teal"})
WEB_PAGES, OLD_WEB_PAGES = "Web Pages", "Browser"
# (user 2026-12-13 "when i add a plugin that uses sounds to appear in the sound section under a plugin type") added
# to every garden once; removing it after is yours to keep
PLUGINS_TYPE = {"name": "Plugins", "color": "brown"}
_OLD_TYPES = ("Voice", "Game", "Alerts", "Music", "Other")  # the first five (#755), before 2026-11-20
_TTS = re.compile(r"tts|text to speech|speech|speaker\.?bot", re.IGNORECASE)


def alerts_type_now(kind: str, name: str) -> str:
    """Where a sound that was in the old Alerts type goes: web pages to Web Pages, speech to TTS, the rest SFX."""
    if _TTS.search(name or ""):
        return "TTS"
    return WEB_PAGES if kind == "browser" else "SFX"


def _new_sound_types(types: list[dict]) -> list[dict]:
    """The old five become the new seven; types you made yourself stay, with their colors."""
    names = [str(t.get("name", "")) for t in types]
    if not all(n in names for n in _OLD_TYPES):
        return types  # renamed or removed some of them: yours to keep as they are
    yours = [t for t in types if t.get("name") not in _OLD_TYPES and t.get("name") not in {d["name"] for d in SOUND_TYPES}]
    return [dict(t) for t in SOUND_TYPES] + yours


class AudioSettings(BaseModel):
    """Mixer-wide audio options. Per-source ones (volume, mute, monitor, hidden, duck_voice) live in
    each audio source's settings."""

    ducking: bool = False  # lower everything else while a voice source (your mic) is talking
    duck_amount_db: float = -14.0
    duck_threshold_db: float = -38.0
    duck_attack_ms: float = 250.0
    duck_release_ms: float = 900.0
    duck_hold_ms: float = 400.0
    track_names: list[str] = Field(default_factory=lambda: list(TRACK_NAMES))  # names of tracks 1-5 in files
    # Sound types, in order: the Sound card's groups and Build's Type filter. Each sound's settings["group"]
    # names one; a sound whose type is gone shows under the last. Five to start; you add, rename and remove them.
    sound_types: list[dict[str, str]] = Field(default_factory=lambda: [dict(t) for t in SOUND_TYPES])
    plugins_type_added: bool = False  # the Plugins type was given to this garden once (PLUGINS_TYPE)
    # App Split channels switched off: a sound added to one later starts off too, an empty one included (user
    # 2026-12-14: "if an individual one is disabled, it starts disabled")
    split_off: list[str] = Field(default_factory=list)
    # App Split's channels were emptied once (user 2026-12-15: "start all sounds in the splitter blank ... so
    # that the user can set up what they want"): an Application sound of a type catches only the apps put in it.
    split_blank: bool = False
    # App Split's one switch (user 2026-12-15: "one universal toggle to disable the splitter entirely and enable
    # it"): off, its apps go back into desktop sound and their own sounds are silent (audio/split.py set_split_on)
    split_on: bool = True
    web_pages_named: bool = False  # the Browser type was renamed Web Pages once (user 2026-12-15)
    # Global devices: the Desktop audio and Mic set in Tools → Sound. Off: they are not opened at all
    # and leave the Sound list, so only the mics and desktop sounds you add yourself play.
    global_devices: bool = True
    global_sources: list[str] | None = None  # their source ids; None (older files): the first desktop and mic
    # Hearing it yourself: the device monitoring plays on ("Listen through"); "" = the Windows default.
    monitor_device: str = ""
    # Ask Windows not to turn other apps down when SprigCast opens a mic (communications ducking).
    windows_ducking_off: bool = True
    # Push to talk on the mic: "talk" (heard only while the key is held), "mute" (silent while held) or "off".
    push_mode: Literal["off", "talk", "mute"] = "off"
    push_key: str = ""  # the key, as hotkeys are written ("F13", "Ctrl+Alt+T")
    push_release_ms: int = 250  # "Let go after": letting go counts this much later (0, 100, 250 or 500)

    def push_mic(self, collection: "SceneCollection") -> str:
        """The mic push to talk holds: the global mic, else the first mic (its source id, "" for none)."""
        ids = collection.global_device_ids()
        mics = [s for s in collection.sources if s.kind == "audio_input" and not s.settings.get("capture_of")]
        return next((s.id for s in mics if s.id in ids), mics[0].id if mics else "")

    def track_name(self, number: int) -> str:
        names = [*self.track_names, *TRACK_NAMES[len(self.track_names):]]
        name = names[number - 1].strip()
        if number <= len(OLD_TRACK_NAMES) and name == OLD_TRACK_NAMES[number - 1]:
            return TRACK_NAMES[number - 1]  # never renamed: the plain name it starts with now
        return name or TRACK_NAMES[number - 1]


TRANSITION_KINDS = ("cut", "fade", "move", "slide", "swipe", "wipe", "leaf", "bloom", "stinger")
MOVE_EASINGS = ("smooth", "ease_out", "ease_in", "linear", "spring")  # render/move.py ease()
MOVE_UNMATCHED = ("fade", "scale", "slide")  # what is only in one of the two blooms


class Stinger(BaseModel):
    """A short video played over the change, usually with see-through parts (WebM VP9 or MOV ProRes 4444).

    The scenes swap at cut_ms, while the video covers the screen. A track matte video holds the picture
    in one half and a black and white matte in the other: white shows the new scene, black the old one.
    """

    path: str = ""
    vertical_path: str = ""  # its own video for vertical canvases; empty = the main one, filled and centred
    cut_ms: int = 500
    matte: Literal["none", "right", "below"] = "none"  # where the matte sits in a track matte video
    matte_only: bool = False  # use the matte to swap scenes, but do not show the picture half
    volume_db: float = 0.0
    muted: bool = False


class Transition(BaseModel):
    """How a canvas changes scenes.

    cut swaps at once; fade crossfades; slide pushes the old scene out; swipe slides the new one over
    the old; wipe sweeps a soft edge across (or follows a black and white image: a luma wipe); leaf and
    bloom open the new scene through a growing leaf or flower; stinger plays a video over the swap; move
    glides what both blooms show from its old spot to its new one (render/move.py).
    """

    kind: Literal["cut", "fade", "move", "slide", "swipe", "wipe", "leaf", "bloom", "stinger"] = "fade"
    duration_ms: int = 300
    direction: Literal["left", "right", "up", "down"] = "left"  # slide, swipe and wipe: where it moves to
    softness: float = 0.15  # wipe, leaf and bloom: how soft the edge is, 0 sharp .. 1 very soft
    wipe_image: str = ""  # wipe: a black and white image, dark parts change first
    easing: Literal["smooth", "ease_out", "ease_in", "linear", "spring"] = "smooth"  # how it speeds up and settles (all but cut, stinger)
    unmatched: Literal["fade", "scale", "slide"] = "fade"  # move: what only one bloom shows fades, scales or slides
    stinger: Stinger = Field(default_factory=Stinger)


ANY = ""  # a TransitionRule end that matches every bloom


class TransitionRule(BaseModel):
    """Use `transition` when going from one bloom to another, instead of the usual one.

    Ends are scene ids of main blooms; ANY matches every bloom. A rule set on a bloom also covers
    its linked twins on other canvases, so the horizontal and vertical change together.
    """

    from_scene: str = ANY
    to_scene: str = ANY
    transition: Transition = Field(default_factory=lambda: Transition(kind="stinger"))


# SceneCollection._by_id's answers, by id(collection): (the sources and scenes they were made from, sources by id,
# scenes by id, a weak link that takes the entry out as the collection goes). Without the link, up to 17 whole gardens
# no one used any more stayed (each edit sends the engine a copy, and its answers held on to it). Kept here, not on the model: a field or private attribute would count when two collections are
# compared.
_BY_ID: dict[int, tuple] = {}
_SHAPES: dict[int, tuple] = {}  # collection -> (the scenes-by-id dict it was made for, main part id -> its other shapes)


# (user 2026-12-22 "let it show the size it supposed to or what you set it, do not let it auto set to size anymore";
# like OBS, a new leaf comes in at its real size: a window, screen or game at its pixels, a web page at the Width and
# Height it was given, a picture at its file's size. Ours: centred, and shrunk only when it's bigger than the canvas.
# Only a slide show is drawn to cover the canvas.)
START_FILL_KINDS = ("slide_show",)
# (user 2026-12-25, 0.7 build 4: "video captures, webcam, and others seem to scale weird now ... make sure on both
# they are scaled properly to the canvas when placed"; card: cameras and captures fit) live video comes in as big as
# fits the canvas, its shape kept: a 640x480 webcam or a 1280x720 capture card at its own pixels sat small on a
# 1920x1080 canvas. Pictures, videos and web pages keep their own size (2026-12-22).
START_FIT_KINDS = ("camera", "display_capture", "game_capture", "window_capture", "android_screen")
START_OWN_KINDS = ("image", "media", "browser")


def start_how(kind: str, settings: dict) -> str | None:
    """How a new leaf of this kind starts (user 2026-12-16): "fill" the canvas, "fit" (as big as fits, shape kept:
    live video), "own" (its own size, shrunk only to fit), or None (the caller's own rule). A web page from a file
    (an alert) is built for its own size; a phone's camera or screen (a web page leaf) is live video."""
    if kind == "browser" and settings.get("phone"):
        return "fit"
    if kind == "browser" and str(settings.get("file", "") or "").strip():
        return "own"
    if kind in START_FILL_KINDS:
        return "fill"
    if kind in START_FIT_KINDS:
        return "fit"
    if kind in START_OWN_KINDS:
        return "own"
    return None


def _settings_size(kind: str, settings: dict) -> tuple[int, int] | None:
    """A new leaf's picture size known before it draws: a page's or colour's width and height, a picture's file."""
    if kind == "image":
        from sprigcast.sources.image import image_size, resolve

        path = str(settings.get("path", "") or "").strip()
        return image_size(resolve(path)) if path else None
    try:
        w, h = int(settings.get("width") or 0), int(settings.get("height") or 0)
    except (TypeError, ValueError):
        return None
    return (w, h) if kind in ("browser", "color") and w > 0 and h > 0 else None


def _hugged_edge(at: float, scale: float, canvas_len: int, sprig_len: int, lo0: int, hi0: int, lo1: int,
                 hi1: int) -> float:
    """Where a hugged plugin sprig's place goes along one side (x or y) when its crop changes from (lo0, hi0) to
    (lo1, hi1), in sprig pixels. A card that only moved in its sprig moves on the canvas too. A card that grew or
    shrank keeps the edge nearest where it shows on the canvas: one on the left keeps its left edge, one on the right
    its right edge, one in the middle its centre (and stays on the canvas). Before, the place followed where the card
    sat in its sprig: Chat Word Counter sits in the top right of its own sprig, so when T Plugins first drew it 56 px
    wider, a card the user had put on the left moved from x 320 to 198 (Maple, builds 16 and 18)."""
    old_len, new_len = sprig_len - lo0 - hi0, sprig_len - lo1 - hi1
    if abs(old_len - new_len) <= 1 or canvas_len <= 0:  # (a move rounds the hug's edges: 1 px either way)
        return at + (lo1 - lo0) * scale
    grow = (new_len - old_len) * scale
    middle = at + old_len * scale / 2
    if middle < canvas_len / 3:
        moved = at
    elif middle > canvas_len * 2 / 3:
        moved = at - grow
    else:
        moved = at - grow / 2
    if moved + new_len * scale > canvas_len and moved > 0:  # never past the canvas's right (or bottom) edge...
        moved = max(0.0, canvas_len - new_len * scale)
    if moved < 0 <= at:  # ...nor past its left (or top) one, if it wasn't already
        moved = 0.0
    return moved


def _keeps_card_put(cls) -> bool:
    """A plugin card whose places keep it put as its width changes (keep_cards_put): clock cards (card_box) and
    every card in a sprig of its own set in a corner. A Hydration card set bottom right is wider than its
    own_sprig shape (its words), so it ran past the canvas's right edge (sweep 2026-12-16)."""
    return bool(getattr(cls, "card_box", None) or (getattr(cls, "own_sprig_corner", None) and getattr(cls, "own_sprig", None)))

def _box_follows(cls) -> bool:
    """A plugin whose box is as big as what it shows now, another for each (Alerts: its picture, GIF or video)."""
    return bool(getattr(cls, "box_follows", False))


@dataclass
class _Spot:
    """Where a place whose box keeps changing is held along one side: `share` of the box (0 its near edge, 0.5 its
    middle, 1 its far edge) sits at `anchor` on the canvas."""
    at: float
    length: float
    share: float
    anchor: float


class SceneCollection(BaseModel):
    version: int = FORMAT_VERSION
    canvases: list[Canvas]
    sources: list[SourceConfig] = Field(default_factory=list)
    scenes: list[Scene] = Field(default_factory=list)
    folders: list[SceneFolder] = Field(default_factory=list)
    # Blooms were wrapped into one sprig each (wrap_blooms) once: from then on a bloom may hold loose things, as
    # Ungroup leaves them (user 2026-12-28: "sprigcast keep creating new groups I ungroup").
    blooms_wrapped: bool = False
    active_scenes: dict[str, str] = Field(default_factory=dict)  # canvas id -> scene id
    outputs: list[Output] = Field(default_factory=list)
    recording: RecordingSettings = Field(default_factory=RecordingSettings)
    stream_encoder: EncoderSettings = Field(default_factory=EncoderSettings)
    transition: Transition = Field(default_factory=Transition)
    transition_rules: list[TransitionRule] = Field(default_factory=list)  # first match wins, see transition_for
    audio: AudioSettings = Field(default_factory=AudioSettings)
    hotkeys: dict[str, str] = Field(default_factory=dict)  # action -> key combo, e.g. "scene:brb" -> "Ctrl+Alt+2"
    # The Overlay: a sprig (its main part's id) drawn on top of every bloom, in its layout for that canvas.
    # A bloom leaves it out with Scene.overlay = False. See with_overlay.
    overlay: str | None = None
    # (user 2026-12-25) plugin cards on a vertical canvas resized once to the start size they get now (fit_cards)
    cards_fitted: int = 0
    filters_built_in: int = 0  # 1: adopt_built_in_filters has run (user 2026-12-27)
    # (user 2026-12-27 "Sprig only") a plugin the engine laid over every bloom was put there for real, once
    # (place_by_hand): 1, and 2 once its sprig has a layout on every canvas it is shown on. 2 in a garden made now,
    # which never had one laid over; a file from before has no such key and reads as 0 (see from_json).
    sprigs_by_hand: int = 2
    # what the leaves of a plugin that became a tool had (retire_leaves): kind -> settings, for the tool to carry on from
    retired: dict[str, dict[str, Any]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_references(self) -> "SceneCollection":
        canvas_ids = {c.id for c in self.canvases}
        source_ids = {s.id for s in self.sources}
        scene_ids = {s.id for s in self.scenes}
        folders = {f.id: f for f in self.folders}
        for folder in self.folders:
            if folder.canvas not in canvas_ids:
                raise ValueError(f"folder {folder.id!r} uses unknown canvas {folder.canvas!r}")
        for scene in self.scenes:
            if scene.folder is not None and not self._fits_folder(scene, folders.get(scene.folder)):
                scene.folder = None  # a missing or wrong folder: just list it loose
            if scene.canvas not in canvas_ids:
                raise ValueError(f"scene {scene.id!r} uses unknown canvas {scene.canvas!r}")
            if scene.shape_of is not None and scene.shape_of not in scene_ids:
                raise ValueError(f"scene {scene.id!r} is a shape of unknown part {scene.shape_of!r}")
            if scene.linked_to is not None and scene.linked_to not in scene_ids:
                raise ValueError(f"scene {scene.id!r} links to unknown scene {scene.linked_to!r}")
            for item in scene.items:
                if item.source not in source_ids:
                    raise ValueError(f"scene {scene.id!r} uses unknown source {item.source!r}")
        for canvas_id, scene_id in self.active_scenes.items():
            if canvas_id not in canvas_ids or scene_id not in scene_ids:
                raise ValueError(f"active scene {canvas_id!r} -> {scene_id!r} is invalid")
            if self.scene(scene_id).kind == "part":
                raise ValueError(f"part {scene_id!r} can't be the active scene of {canvas_id!r}")
        for output in self.outputs:
            if output.canvas not in canvas_ids:
                raise ValueError(f"output {output.id!r} uses unknown canvas {output.canvas!r}")
        self.audio.sound_types = _new_sound_types(self.audio.sound_types)
        if self.recording.source_record or self.recording.source_record_hide:  # "copy without" is Leaf Record now
            self.recording.source_record, self.recording.source_record_hide = False, []
        if not self.audio.plugins_type_added:
            if PLUGINS_TYPE["name"] not in {t.get("name") for t in self.audio.sound_types}:
                self.audio.sound_types = [*self.audio.sound_types, dict(PLUGINS_TYPE)]
            self.audio.plugins_type_added = True
        if not self.audio.web_pages_named:
            self._name_web_pages()
        self._capture_sounds_typed()
        if "Alerts" not in {t.get("name") for t in self.audio.sound_types}:  # its sounds move to the nearest type
            for source in self.sources:
                if source.settings.get("group") == "Alerts":
                    source.settings = {**source.settings, "group": alerts_type_now(source.kind, source.name)}
        if not self.audio.split_blank:
            for source in self.sources:
                settings = source.settings or {}
                if source.kind == "app_audio" and not (settings.get("device") or settings.get("capture_of")
                                                       or settings.get("pids") or settings.get("apps")
                                                       or settings.get("apps_own")):
                    # A type's usual apps (19 voice apps, 18 music apps...) no more: empty, the game in front kept
                    from sprigcast.sources.app_audio import follows_game

                    source.settings = {**settings, "apps": [], "apps_own": True, "auto_game": follows_game(settings)}
            self.audio.split_blank = True
        for source in self.sources:  # "SFX & alerts" is just "SFX" now (a name you typed yourself stays)
            if source.kind == "app_audio" and source.name == "SFX & alerts" and source.settings.get("preset") == "sfx":
                source.name = "SFX"
        if self.overlay is not None and not any(
                s.id == self.overlay and s.kind == "part" and s.shape_of is None for s in self.scenes):
            self.overlay = None  # its sprig was removed
        # Rules for blooms that were deleted since are dropped quietly.
        self.transition_rules = [r for r in self.transition_rules
                                 if r.from_scene in scene_ids | {ANY} and r.to_scene in scene_ids | {ANY}]
        return self

    def _capture_sounds_typed(self) -> None:
        """(user 2026-12-15 "make sure game capture gets its own sound that automatically goes into the game type")
        a capture's own sound saved before it had a type (a game's showed under Other by its name) gets the one
        a new one starts in: Game for a game, window or game card capture. One you moved since keeps its type."""
        captures = {s.id: s for s in self.sources}
        for source in self.sources:
            settings = source.settings or {}
            capture = captures.get(settings.get("capture_of"))
            if capture is None or settings.get("group"):
                continue
            from sprigcast.audio.split import capture_channel

            group = capture_channel(capture)
            if group:
                source.settings = {**settings, "group": group}

    def _name_web_pages(self) -> None:
        """(user 2026-12-15 "we will be going with web pages") the Browser type, its sounds and its App Split
        state are "Web Pages" now, once; a Web Pages type you made yourself already wins."""
        names = {t.get("name") for t in self.audio.sound_types}
        if OLD_WEB_PAGES in names:
            if WEB_PAGES in names:
                self.audio.sound_types = [t for t in self.audio.sound_types if t.get("name") != OLD_WEB_PAGES]
            else:
                self.audio.sound_types = [{**t, "name": WEB_PAGES} if t.get("name") == OLD_WEB_PAGES else t
                                          for t in self.audio.sound_types]
            for source in self.sources:
                if (source.settings or {}).get("group") == OLD_WEB_PAGES:
                    source.settings = {**source.settings, "group": WEB_PAGES}
            self.audio.split_off = list(dict.fromkeys(WEB_PAGES if c == OLD_WEB_PAGES else c
                                                      for c in self.audio.split_off))
        self.audio.web_pages_named = True

    @staticmethod
    def _fits_folder(scene: Scene, folder: SceneFolder | None) -> bool:
        if folder is None or folder.holds != scene.kind:
            return False
        if scene.kind == "part":
            return scene.shape_of is None  # a part's other shapes are listed with it
        return folder.canvas == scene.canvas

    # Lookups -------------------------------------------------------------

    def canvas(self, canvas_id: str) -> Canvas:
        return next(c for c in self.canvases if c.id == canvas_id)

    def source(self, source_id: str) -> SourceConfig:
        return next(s for s in self.sources if s.id == source_id)

    def scene(self, scene_id: str) -> Scene:
        return next(s for s in self.scenes if s.id == scene_id)

    # Global audio devices ---------------------------------------------------------------

    def global_device_ids(self) -> list[str]:
        """The global Desktop audio and Mic: the ones listed, or (older files) the first of each kind."""
        ids = {s.id for s in self.sources}
        if self.audio.global_sources is not None:
            return [i for i in self.audio.global_sources if i in ids]
        firsts = [next((s.id for s in self.sources if s.kind == kind), None) for kind in AUDIO_DEVICE_KINDS]
        return [i for i in firsts if i]

    def device_off(self, source: SourceConfig) -> bool:
        """True for a global device while global devices are switched off: not opened, not listed."""
        return (not self.audio.global_devices and source.kind in AUDIO_DEVICE_KINDS
                and source.id in self.global_device_ids())

    def bloom_settings(self, source: SourceConfig) -> dict:
        """The settings a source plays with right now: its own, or the file or colour set for the bloom on air
        (the first switched-on canvas whose bloom has one), when it changes by bloom."""
        settings = source.settings
        key = PER_BLOOM_KEYS.get(source.kind)
        if not key or not settings.get(PER_BLOOM_ON):
            return settings
        per = settings.get(PER_BLOOM) or {}
        for canvas in self.canvases:
            if not canvas.enabled:
                continue
            bloom = self.bloom_key(self.active_scenes.get(canvas.id))
            value = (per.get(bloom) or {}).get(key) if bloom else None
            if value not in (None, ""):
                return settings if settings.get(key) == value else {**settings, key: value}
        return settings

    def sources_in_use(self) -> list[SourceConfig]:
        """Every source the engine should open (all of them, less global devices that are off)."""
        if self.audio.global_devices:
            return list(self.sources)
        off = set(self.global_device_ids())
        return [s for s in self.sources if not (s.kind in AUDIO_DEVICE_KINDS and s.id in off)]

    # Sound per bloom ---------------------------------------------------------------------

    def bloom_choices(self) -> list[Scene]:
        """Blooms a sound can be set to play in: every bloom that isn't a twin of another (linked)."""
        return [s for s in self.scenes if s.kind == "show" and s.linked_to is None]

    def sound_blooms(self, source: SourceConfig) -> list[str]:
        """The blooms a sound plays in (settings["blooms"], deleted ones left out); [] means every bloom."""
        picked = source.settings.get("blooms") or []
        valid = {s.id for s in self.bloom_choices()}
        return [b for b in picked if b in valid]

    def sound_plays(self, source: SourceConfig) -> bool:
        """True when the sound plays in a bloom on air right now (on any shape that's switched on)."""
        blooms = self.sound_blooms(source)
        if not blooms:
            return True
        on_air = {self.bloom_key(self.active_scenes.get(c.id)) for c in self.canvases if c.enabled}
        on_air.discard(None)
        return not on_air or bool(on_air & set(blooms))

    def sounds_off_here(self) -> frozenset[str]:
        """Ids of the sounds that stay quiet in the blooms on air now (picked for other blooms only)."""
        return frozenset(s.id for s in self.sources if s.settings.get("blooms") and not self.sound_plays(s))

    def placed_under(self, scene_ids) -> set[str]:
        """Every source placed in these scenes or in the sprigs inside them, at any depth."""
        by_id = {scene.id: scene for scene in self.scenes}
        stack = [by_id[i] for i in scene_ids if i in by_id]
        seen = {scene.id for scene in stack}
        found: set[str] = set()
        while stack:
            scene = stack.pop()
            found.update(item.source for item in scene.items)
            for inner in self.inner_shapes(scene):
                if inner.id not in seen:
                    seen.add(inner.id)
                    stack.append(inner)
        return found

    def sounds_off_air(self) -> frozenset[str]:
        """Ids of sources placed in blooms or sprigs, none of them in a bloom on air now (an on-air bloom's sprigs
        count, at any depth). A sound placed nowhere (a mic, desktop or app sound) is never one of them."""
        placed = {item.source for scene in self.scenes for item in scene.items}
        if not placed:
            return frozenset()
        on_air = self.placed_under(self.active_scenes.get(c.id) for c in self.canvases if c.enabled)
        return frozenset(placed - on_air)

    def sounds_quiet_now(self) -> frozenset[str]:
        """The sounds the mix leaves out right now: picked for other blooms only (sounds_off_here), or placed only in
        blooms and sprigs none of which is on air (sounds_off_air). Live called the second kind "not on air" while
        the mix still had them (Maple, build 13 Mac: a mic placed only in a test sprig peaked at +20 dB on a
        stream with Starting soon on air)."""
        return self.sounds_off_here() | self.sounds_off_air()

    def sounds_in(self, bloom_id: str) -> set[str]:
        """Ids of the sources heard in a bloom: placed in it (or its twin, or their sprigs), or placed nowhere and
        playing in every bloom or picked for this one. (Build's Sound list, "This bloom".)"""
        key = self.bloom_key(bloom_id)
        twins = [s.id for s in self.scenes if s.id == key or s.linked_to == key]
        placed_here = self.placed_under(twins)
        placed = {item.source for scene in self.scenes for item in scene.items}
        return placed_here | {s.id for s in self.sources if s.id not in placed
                              and (not (b := self.sound_blooms(s)) or key in b)}

    def folders_for(self, canvas_id: str) -> list[SceneFolder]:
        """The bloom folders on a canvas."""
        return [f for f in self.folders if f.canvas == canvas_id and f.holds == "show"]

    def part_folders(self) -> list[SceneFolder]:
        """The sprig folders, like "Nested Blooms", "Audio Scenes" or "Browser Scenes"."""
        return [f for f in self.folders if f.holds == "part"]

    def folder(self, folder_id: str) -> SceneFolder:
        return next(f for f in self.folders if f.id == folder_id)

    def find_folder(self, folder_id: str | None) -> SceneFolder | None:
        """The folder, or None for an id that isn't one (a heading's key, a folder just removed)."""
        return next((f for f in self.folders if f.id == folder_id), None) if folder_id else None

    def add_folder(self, canvas_id: str, name: str, holds: str = "show") -> SceneFolder:
        used = len(self.folders_for(canvas_id) if holds == "show" else self.part_folders())
        # The first bloom folder on a canvas is its Live folder, like "Main Scenes"; change it any time.
        folder = SceneFolder(id=self.new_id("folder"), name=name, canvas=canvas_id, holds=holds,
                             colour=FOLDER_COLOURS[(used + (holds == "part")) % len(FOLDER_COLOURS)],
                             live=holds == "show" and used == 0)
        self.folders.append(folder)
        return folder

    def remove_folder(self, folder_id: str) -> None:
        """The folder goes; what was in it stays, listed loose."""
        self.folders = [f for f in self.folders if f.id != folder_id]
        for scene in self.scenes:
            if scene.folder == folder_id:
                scene.folder = None

    def grouped_scenes(self, canvas_id: str) -> list[tuple[SceneFolder | None, list[Scene]]]:
        """The shows on a canvas as (folder, shows): loose shows first (folder None), then each folder."""
        shows = self.scenes_for(canvas_id)
        groups: list[tuple[SceneFolder | None, list[Scene]]] = [(None, [s for s in shows if s.folder is None])]
        groups += [(f, [s for s in shows if s.folder == f.id]) for f in self.folders_for(canvas_id)]
        return groups

    def mirror_order(self, canvas_id: str) -> None:
        """After the blooms on one canvas are put in a new order, their linked twins on the other canvases follow
        it, so a bloom sits in the same place on both lists (Dew, 0.6 test build 5: NC Stream Ending was third in
        Vertical, last in Horizontal). Each canvas keeps its own folders; twins only swap the slots they hold."""
        shows = self.scenes_for(canvas_id)
        for canvas in self.canvases:
            if canvas.id == canvas_id:
                continue
            twins: list[Scene] = []
            for show in shows:
                twin = next((t for t in self.linked_with(show.id) if t.canvas == canvas.id), None)
                if twin is not None and twin not in twins:
                    twins.append(twin)
            slots = sorted(self.scenes.index(t) for t in twins)
            for slot, twin in zip(slots, twins):
                self.scenes[slot] = twin

    def live_scenes(self, canvas_id: str) -> list[tuple[SceneFolder | None, list[Scene]]]:
        """What Live mode shows as buttons: the canvas's blooms with Show on Live on, in their order.

        With every bloom on a canvas switched off, every bloom is listed (an empty Live screen helps nobody).
        A garden that still has bloom folders (made since it opened, before the one-list Build panel) keeps
        listing its Live folders' blooms.
        """
        if self.folders_for(canvas_id):
            live = [(f, shows) for f, shows in self.grouped_scenes(canvas_id) if f is not None and f.live]
            return live if live else self.grouped_scenes(canvas_id)
        shows = self.scenes_for(canvas_id)
        live = [s for s in shows if s.show_on_live]
        return [(None, live or shows)]

    def flatten_bloom_folders(self) -> int:
        """Blooms are one list (user 2026-12-28: "we dont need bloom folder"): each bloom folder's blooms join the
        list in the order the folders showed them, loose ones first, and the folders go. A bloom shows on Live when
        its folder was a Live folder, or when its canvas had no Live folder (then Live listed every bloom). Sprig
        folders stay. Returns how many folders went."""
        gone = [f for f in self.folders if f.holds == "show"]
        if not gone and not any(s.folder for s in self.scenes if s.kind == "show"):
            return 0
        for canvas in self.canvases:
            shows = self.scenes_for(canvas.id)
            folders = {f.id: f for f in gone if f.canvas == canvas.id}
            any_live = any(f.live for f in folders.values())
            order = [s for s in shows if s.folder not in folders] + [
                s for f in folders.values() for s in shows if s.folder == f.id]
            for show in shows:
                folder = folders.get(show.folder or "")
                show.show_on_live = not any_live or bool(folder and folder.live)
            slots = sorted(self.scenes.index(s) for s in shows)
            for slot, show in zip(slots, order):
                self.scenes[slot] = show
        for scene in self.scenes:
            if scene.kind == "show":
                scene.folder = None
        self.folders = [f for f in self.folders if f.holds != "show"]
        return len(gone)

    def grouped_parts(self) -> list[tuple[SceneFolder | None, list[Scene]]]:
        """The main parts as (folder, parts): loose ones first (folder None), then each sprig folder."""
        parts = self.parts()
        groups: list[tuple[SceneFolder | None, list[Scene]]] = [(None, [p for p in parts if p.folder is None])]
        groups += [(f, [p for p in parts if p.folder == f.id]) for f in self.part_folders()]
        return groups

    def parts_on(self, canvas_id: str) -> set[str]:
        """The ids of the (main) parts that belong with this canvas: each has a layout made for it, or a bloom
        on it (or a part that does) places it. One walk for all of them: asking part by part walked every scene
        again for every part and every part above it."""
        on: set[str] = set()
        inside: dict[str, list[str]] = {}  # a part -> the parts it places
        fresh: list[str] = []
        for scene in self.scenes:
            main = self.main_part(scene)
            placed = [p.id for p in self.parts_inside(scene)]
            if scene.kind == "part":
                inside.setdefault(main.id, []).extend(placed)
                if scene.canvas == canvas_id:
                    fresh.append(main.id)
            elif scene.kind == "show" and scene.canvas == canvas_id:
                fresh.extend(placed)
        while fresh:
            part_id = fresh.pop()
            if part_id not in on:
                on.add(part_id)
                fresh.extend(inside.get(part_id, ()))
        return on

    def part_on(self, part: Scene, canvas_id: str) -> bool:
        """True if a part belongs with this canvas: it has a layout made for it, or a bloom on it (or a part
        that does) places it. Build lists only these, so each canvas stays organised on its own; a part
        shared by both canvases shows on both. (For many parts ask parts_on once.)"""
        return self.main_part(part).id in self.parts_on(canvas_id)

    def sprig_kind(self, part: Scene, canvas_id: str | None = None, _seen: frozenset = frozenset(),
                   look=None) -> str:
        """What a sprig shows, as a source kind for its icon: "camera" for a webcam sprig, "chat" for a chat
        one... A colour behind something else and its sound don't count; nested sprigs count as what they
        show. "empty" when it holds nothing yet, "nested" when it holds two or more sprigs (and nothing else),
        "scene" when it mixes kinds: the sprig icon. look(source) may name a source's kind more closely
        ("capture_card" for a camera that is one)."""
        part = self.main_part(part)
        if part.id in _seen:
            return "scene"
        layout = self.shape_for(part, canvas_id) if canvas_id else part
        kinds: list[str] = []
        sprigs = others = 0
        for item in layout.items:
            try:
                source = self.source(item.source)
            except StopIteration:
                continue
            inner = self.part_of(source) if source.kind == PART_KIND else None
            if inner is not None:
                sprigs += 1
                kind = self.sprig_kind(inner, canvas_id, _seen | {part.id}, look)
                if kind != "empty":  # an empty sprig inside shows nothing
                    kinds.append(kind)
            else:
                others += 1
                kinds.append(look(source) if look is not None else source.kind)
        if sprigs >= 2 and not others:
            return "nested"
        if not kinds:
            return "empty"
        found = set(kinds)
        visual = found - {"audio_input", "audio_output", "app_audio"}
        if visual:
            found = visual
            if len(found) > 1:
                found.discard("color")  # a backdrop behind the real thing
        return found.pop() if len(found) == 1 else "scene"

    def grouped_parts_on(self, canvas_id: str) -> list[tuple[SceneFolder | None, list[Scene]]]:
        """grouped_parts() for one canvas: its parts only. A folder whose parts are all on the other canvas
        is left out; an empty folder (just made) stays, so things can be put in it."""
        out = []
        on = self.parts_on(canvas_id)
        for folder, parts in self.grouped_parts():
            here = [p for p in parts if p.id in on]
            if folder is None or here or not parts:
                out.append((folder, here))
        return out

    def scenes_for(self, canvas_id: str) -> list[Scene]:
        """The shows on a canvas (parts are listed by parts())."""
        return [s for s in self.scenes if s.canvas == canvas_id and s.kind == "show"]

    def parts(self) -> list[Scene]:
        """Parts as the user sees them: one entry per part, whatever shapes it has."""
        return [s for s in self.scenes if s.kind == "part" and s.shape_of is None]

    def part_scenes(self) -> list[Scene]:
        """Every part layout, main and other shapes: what the renderer draws."""
        return [s for s in self.scenes if s.kind == "part"]

    def main_part(self, scene: Scene) -> Scene:
        """The part a shape belongs to (a main part or a show is returned as is)."""
        if scene.shape_of is None:
            return scene
        return self._by_id()[1].get(scene.shape_of, scene)

    def shapes(self, part: Scene) -> list[Scene]:
        """A part's layouts: the main one first, then one per other canvas."""
        part = self.main_part(part)
        # (Dew, build 17 live: the preview poll and the render thread were caught in here in four window holds)
        # looked up, not searched for: made again with _by_id's look-ups, whenever a scene comes or goes
        by_scene = self._by_id()[1]
        kept = _SHAPES.get(id(self))
        if kept is None or kept[0] is not by_scene:
            others: dict[str, list[Scene]] = {}
            for s in self.scenes:
                if s.shape_of is not None:
                    others.setdefault(s.shape_of, []).append(s)
            kept = _SHAPES[id(self)] = (by_scene, others)
        return [part, *kept[1].get(part.id, ())]

    def shape_for(self, part: Scene, canvas_id: str) -> Scene:
        """The layout of a part to use on a canvas: its shape for that canvas, else its main layout."""
        shapes = self.shapes(part)
        return next((s for s in shapes if s.canvas == canvas_id), shapes[0])

    def part_of(self, source: SourceConfig) -> Scene | None:
        """The (main) part a nested-part source shows, or None."""
        if source.kind != PART_KIND:
            return None
        part = self._by_id()[1].get(source.settings.get("scene"))
        return part if part is not None and part.kind == "part" and part.shape_of is None else None

    def filter_twins(self, source: SourceConfig) -> list[SourceConfig]:
        """A placed sprig's other placements that go with it: the same sprig in the same bloom (or sprig) on its
        other canvases. Each canvas has a placement of its own, so their filters are separate lists."""
        part = self.part_of(source)
        if part is None:
            return []
        by_id, out = {s.id: s for s in self.sources}, []
        for scene in self.scenes:
            if not any(i.source == source.id for i in scene.items):
                continue
            if scene.kind == "part":
                family = [s for s in self.shapes(scene) if s is not scene]
            else:
                family = [s for s in self.linked_with(scene.id) if s is not scene]
            for other in family:
                for item in other.items:
                    twin = by_id.get(item.source)
                    if twin is not None and twin is not source and twin not in out and self.part_of(twin) is part:
                        out.append(twin)
        return out

    @staticmethod
    def shares_filters(source: SourceConfig) -> bool:
        """Same filters on both canvases (the usual), or this placement keeps its own."""
        return not source.settings.get("own_filters")

    def share_filters(self, source: SourceConfig) -> list[SourceConfig]:
        """After a placed sprig's filters changed: its placements on the other canvases get the same filters
        (switched on or off the same, same settings, same order), unless it keeps its own. Returns those changed."""
        if not self.shares_filters(source):
            return []
        taken = {f.id for s in self.sources for f in s.filters}
        # What this one had at the last sync: a filter unchanged since keeps the twin's own switch and settings, so
        # only what was changed carries over (Dew, build 13: the first change after linking switched the vertical
        # one's own filters off and the horizontal one's on). With no record (older gardens), all of it carries.
        before = self._synced_state(source)
        changed = []
        for twin in self.filter_twins(source):
            if not self.shares_filters(twin):
                continue
            old = list(twin.filters)
            new = []
            for flt in source.filters:
                mine = next((f for f in old if f.kind == flt.kind), None)  # keeps its id: hotkeys and apps know it
                if mine is not None:
                    old.remove(mine)
                    was = before.get(flt.kind) if before is not None else None
                    if was is not None:  # only the part that changed here: its switch, its settings, or both
                        on = flt.enabled if bool(flt.enabled) != was[0] else mine.enabled
                        settings = flt.settings if flt.settings != was[1] else mine.settings
                        new.append(mine.model_copy(deep=True, update={"enabled": on, "settings": settings}))
                        continue
                    fid = mine.id
                else:
                    fid = new_filter_id(taken)
                    taken.add(fid)
                new.append(flt.model_copy(deep=True, update={"id": fid}))
            if new != twin.filters:
                twin.filters = new
                changed.append(twin)
            self._synced(twin)
        self._synced(source)
        return changed

    @staticmethod
    def _filter_state(flt: Filter) -> list:
        return [bool(flt.enabled), copy.deepcopy(flt.settings)]  # a copy: settings are often changed in place

    def _synced(self, placement: SourceConfig) -> None:
        """Remember a placement's filters as they are at a sync (share_filters, linking)."""
        placement.filters_synced = {f.kind: self._filter_state(f) for f in placement.filters}

    @staticmethod
    def _synced_state(placement: SourceConfig) -> dict | None:
        return placement.filters_synced or None

    def set_shares_filters(self, source: SourceConfig, on: bool) -> None:
        """Switch "Same filters on both canvases" for a placed sprig and its other canvases' placements; switching
        it on gives them this one's filters."""
        for one in [source, *self.filter_twins(source)]:
            settings = {k: v for k, v in one.settings.items() if k != "own_filters"}
            if not on:
                settings["own_filters"] = True
            one.settings = settings
        if on:
            source.filters_synced = {}  # switched back on: the others get all of this one's
            self.share_filters(source)

    # Filters per canvas -------------------------------------------------------------------------------------


    def main_canvas(self) -> str:
        """The canvas a source's own `filters` are for: the first one (Horizontal)."""
        return self.canvases[0].id if self.canvases else "horizontal"

    def canvases_showing(self, source: SourceConfig) -> list[str]:
        """The canvases with a bloom or sprig layout that places this source, in canvas order."""
        used = {sc.canvas for sc in self.scenes if any(i.source == source.id for i in sc.items)}
        return [c.id for c in self.canvases if c.id in used]

    def filters_for(self, source: SourceConfig, canvas_id: str | None) -> list[Filter]:
        """The filters a placement on this canvas is drawn with (its canvas's own, else the source's)."""
        own = source.canvas_filters.get(canvas_id) if canvas_id else None
        if own is None:
            return source.filters
        return [f for f in source.filters if canvas_shared(f.kind)] + own

    def set_canvas_filters(self, source: SourceConfig, canvas_id: str, on: bool) -> None:
        """Give a canvas its own picture filters, starting as a copy of the source's (on), or drop them (off)."""
        lists = {k: v for k, v in source.canvas_filters.items() if k != canvas_id}
        if on:
            taken = {f.id for s in self.sources for f in s.filters} | {
                f.id for s in self.sources for fl in s.canvas_filters.values() for f in fl}
            copies = []
            for flt in source.filters:
                if canvas_shared(flt.kind):
                    continue
                fid = new_filter_id(taken)
                taken.add(fid)
                copies.append(flt.model_copy(deep=True, update={"id": fid}))
            lists[canvas_id] = copies
        source.canvas_filters = lists

    # Copies that can share one source ------------------------------------------------------------------------

    def shareable_copies(self) -> list[tuple[SourceConfig, SourceConfig, str]]:
        """(copy, original, canvas): a page, picture or camera set up twice the same way, the copy only on one
        canvas the original isn't on (a "(Vertical)" copy). Shared, it runs once (Garden check → Share)."""
        placed: dict[str, set[str]] = {}
        for scene in self.scenes:
            for item in scene.items:
                placed.setdefault(item.source, set()).add(scene.canvas)
        main = self.main_canvas()
        out, taken = [], set()
        for original in self.sources:
            if original.kind not in SHAREABLE_KINDS or original.id in taken or not placed.get(original.id):
                continue
            for copy in self.sources:
                if copy is original or copy.kind != original.kind or copy.id in taken:
                    continue
                where = placed.get(copy.id, set())
                if len(where) != 1:
                    continue
                canvas = next(iter(where))
                if (canvas == main or canvas in placed[original.id] or canvas in original.canvas_filters
                        or copy.canvas_filters or not _same_setup(copy, original)):
                    continue
                out.append((copy, original, canvas))
                taken.add(copy.id)
        return out

    def share_copy(self, copy: SourceConfig, original: SourceConfig, canvas: str) -> None:
        """The copy's placements show the original instead, each where it was; its filters become the original's
        own filters on that canvas; its name and id still reach the original there; the copy goes."""
        for scene in self.scenes:
            for item in scene.items:
                if item.source == copy.id:
                    item.source = original.id
        own = [f for f in copy.filters if not canvas_shared(f.kind)]
        if own:  # kept apart, with their ids, so a trigger that switched one still switches only that one
            original.canvas_filters = {**original.canvas_filters, canvas: own}
        original.canvas_names = {**original.canvas_names, copy.name: canvas, **{
            name: c for name, c in copy.canvas_names.items()}}
        original.former_ids = {**original.former_ids, copy.id: canvas, **copy.former_ids}
        def swapped(ids: list[str]) -> list[str]:
            return list(dict.fromkeys(original.id if i == copy.id else i for i in ids))

        for sound in self.sources:  # Leaf Record: sounds sent to the copy's file go to the original's
            sent = (sound.settings or {}).get("leaf_records")
            if sent and copy.id in sent:
                sound.settings = {**sound.settings, "leaf_records": swapped(list(sent))}
        if copy.settings.get("leaf_record") and not original.settings.get("leaf_record"):
            original.settings = {**original.settings, "leaf_record": True}
        if self.audio.global_sources is not None:
            self.audio.global_sources = swapped(self.audio.global_sources)
        if copy.settings.get("keep_running") and not original.settings.get("keep_running"):
            original.settings = {**original.settings, "keep_running": True}
        self.sources = [s for s in self.sources if s.id != copy.id]

    # One sprig in many places (user 2026-12-29) -------------------------------------------------------------
    # "if the same sprig share the same name in another bloom treat it as one in multiple places so that what
    # affects one affects all ... moving it does not affect the other placements". A sprig is a main part; each
    # bloom places it with its own SceneItem (place, size, crop), so one part shown in many blooms already runs
    # once. Same-named copies are joined into one, and a vertical sprig can become a horizontal one's layout.

    def _things(self, part: Scene) -> list[SourceConfig] | None:
        """The sources a sprig holds, in order, or None when one is missing."""
        by_id = self._by_id()[0]
        found = [by_id.get(i.source) for i in part.items]
        return None if any(c is None for c in found) else found

    def same_things(self, a: Scene, b: Scene, depth: int = 0) -> bool:
        """Two sprigs or groups holding the same kinds of things in the same order (user 2026-12-29 "can it work
        for groups?"). A sprig nested inside counts as the same when it is the same one, or holds the same things."""
        ta, tb = self._things(a), self._things(b)
        if not ta or not tb or len(ta) != len(tb) or depth > 16:
            return False
        for x, y in zip(ta, tb):
            if x.kind != y.kind:
                return False
            if x.kind == PART_KIND:
                px, py = self.part_of(x), self.part_of(y)
                if px is None or py is None or (px is not py and not self.same_things(
                        self.shape_for(px, a.canvas), self.shape_for(py, b.canvas), depth + 1)):
                    return False
        return True

    def _placements_of(self, part: Scene) -> list[SourceConfig]:
        return [c for c in self.sources if c.kind == PART_KIND and c.settings.get("scene") == part.id]

    def _retarget(self, old: Scene, new: Scene) -> None:
        """Every placement of `old` in a bloom or sprig shows `new` there instead, where it was."""
        for config in self._placements_of(old):
            config.settings = {**config.settings, "scene": new.id}

    def _same_layout(self, a: SceneItem, b: SceneItem) -> bool:
        keys = ("x", "y", "scale", "scale_y", "rotation", "flip_x", "flip_y", "align", "crop", "bounds",
                "bounds_size", "bounds_align")
        return all(getattr(a, k) == getattr(b, k) for k in keys)

    def same_name_groups(self) -> tuple[list[list[Scene]], list[list[Scene]]]:
        """Main sprigs on one canvas with the same name and the same kinds of things: (join, differ). join: the
        same settings and filters, and the thing sits the same way inside each (where each bloom places the sprig
        never counts: that stays its own), so joining them changes nothing on screen. differ: anything else; they
        stay apart until you choose (Garden check → Make One)."""
        groups: dict[tuple[str, str], list[Scene]] = {}
        for part in self.scenes:
            if part.kind == "part" and part.shape_of is None and part.name.strip():
                groups.setdefault((part.canvas, part.name.strip().casefold()), []).append(part)
        join, differ = [], []
        for parts in groups.values():
            first = parts[0]
            alike = [p for p in parts if p is first or self.same_things(first, p)]
            if len(alike) < 2:
                continue
            if all(self._joins_quietly(first, p) for p in alike[1:]):
                join.append(alike)
            else:
                differ.append(alike)
        return join, differ

    def _joins_quietly(self, a: Scene, b: Scene) -> bool:
        ta, tb = self._things(a), self._things(b)
        if ta is None or tb is None or not self.same_things(a, b) or self.shapes(b)[1:]:
            return False
        return all(x.id == y.id or (_same_setup(x, y) and [f.model_dump() for f in x.filters] ==
                                    [f.model_dump() for f in y.filters] and x.canvas_filters == y.canvas_filters)
                   for x, y in zip(ta, tb)) and all(self._same_layout(i, j) for i, j in zip(a.items, b.items))

    def join_sprig(self, copy: Scene, original: Scene) -> None:
        """The copy's placements show the original instead, each where it was; the copy and the things only it
        held go. The original's settings win (Garden check → Make One picks which one that is)."""
        if copy is original or copy.kind != "part" or original.kind != "part":
            return
        self._retarget(copy, original)
        held = [i.source for s in self.shapes(copy) for i in s.items]
        gone = {s.id for s in self.shapes(copy)}
        self.scenes = [s for s in self.scenes if s.id not in gone]
        self.sources = [c for c in self.sources if not (c.kind == PART_KIND and c.settings.get("scene") in gone)]
        for source_id in dict.fromkeys(held):
            self.remove_source_if_unused(source_id)

    def join_same_named(self) -> int:
        """On load: same-named sprigs that would look the same become one (same_name_groups' join). Returns how
        many copies went; ones that differ are left as they are."""
        join, _differ = self.same_name_groups()
        gone = 0
        for parts in join:
            for copy in parts[1:]:
                self.join_sprig(copy, parts[0])
                gone += 1
        return gone

    def link_choices(self, part: Scene) -> list[Scene]:
        """Horizontal sprigs a vertical sprig can become the layout of: main ones holding the same kinds of things,
        with no layout on its canvas yet."""
        part = self.main_part(part)
        canvas = self.canvas(part.canvas)
        if canvas.height <= canvas.width or self.shapes(part)[1:]:
            return []
        out = []
        for other in self.scenes:
            if other.kind != "part" or other.shape_of is not None or other is part:
                continue
            there = self.canvas(other.canvas)
            if (there.width >= there.height and other.canvas != part.canvas and self.same_things(part, other)
                    and not any(s.canvas == part.canvas for s in self.shapes(other))):
                out.append(other)
        return out

    def linked_sprig(self, part: Scene) -> Scene | None:
        """The horizontal sprig this one is the vertical layout of, or None."""
        return None if part.shape_of is None else self._by_id()[1].get(part.shape_of)

    def link_sprig(self, part: Scene, to: Scene) -> None:
        """(user 2026-12-29) A vertical sprig becomes `to`'s layout for its canvas: it takes `to`'s settings (its
        things are `to`'s things now), keeps where and how big each thing is, and is called "<to> (Vertical)".
        Every placement of it shows `to` there instead, where it was. What only it held goes. A sprig nested inside
        is linked with the one in its place in `to` first, so it keeps its own layout here; one whose partner has a
        layout for this canvas already shows that."""
        if not any(c is to for c in self.link_choices(part)):
            raise ValueError(f"{part.name!r} can't be linked with {to.name!r}")
        held = [i.source for i in part.items]
        now = {}  # what it held -> what it holds, for the things a bloom hides in it
        for item, thing in zip(part.items, self._things(to) or []):
            nested = self.part_of(self.source(item.source)) if thing.kind == PART_KIND else None
            if nested is not None and nested.canvas == part.canvas:
                partner = self.part_of(thing)
                if any(c is partner for c in self.link_choices(nested)):
                    self.link_sprig(nested, partner)
            now[item.source] = item.source = thing.id
        for config in self._placements_of(part):
            if config.settings.get("hide"):
                config.settings = {**config.settings, "hide": [now.get(i, i) for i in config.settings["hide"]]}
            if config.name == part.name:  # its other blooms call it by the new name too
                config.name = to.name if to.name.lower().endswith("(vertical)") else f"{to.name} (Vertical)"
        self._retarget(part, to)
        self._repoint(part, to, now)
        self._pool_filters(to)
        self.sources = [c for c in self.sources if not (c.kind == PART_KIND and c.settings.get("scene") == part.id)]
        part.shape_of, part.folder, part.states, part.state = to.id, None, [], None
        part.own_name = part.own_name or part.name
        part.name = to.name if to.name.lower().endswith("(vertical)") else f"{to.name} (Vertical)"
        for source_id in dict.fromkeys(held):
            self.remove_source_if_unused(source_id)

    def _repoint(self, part: Scene, to: Scene, now: dict[str, str]) -> None:
        """What named the vertical sprig names the one it's a layout of now: plugins' settings (a punishment card,
        a Sprout) by its id, which is only a layout's after linking, and hotkeys on a thing in it by the thing it
        holds now (gift strip thread, build 14: the vertical Elgato's cards showed "part-68" with no filter, and its
        Freeze hotkey on part-68/capture-4 went when capture-4 became capture-2)."""
        word = re.compile(rf"(?<![\w-]){re.escape(part.id)}(?![\w-])")

        def moved(value):
            if isinstance(value, str):
                return word.sub(to.id, value) if part.id in value else value
            if isinstance(value, list):
                return [moved(v) for v in value]
            if isinstance(value, dict):
                return {k: moved(v) for k, v in value.items()}
            return value

        for config in self.sources:
            if config.kind not in (PART_KIND, "scene") and part.id in json.dumps(config.settings):
                config.settings = moved(config.settings)
        moved = None  # noqa: F811 (it calls itself: kept, it holds what it uses until a cleanup)
        keys = {}
        for action, combo in self.hotkeys.items():
            for old, new in now.items():
                action = action.replace(f"{part.id}/{old}", f"{part.id}/{new}")
            keys[action] = combo
        # A key on the sprig itself ("plugin:freeze:sprig:<id>", Flip's "...:sprig:<id>:sideways") works on `to` while
        # linked, which shows in its place; `to`'s own key wins. Its own stays as it was, for unlinking (Dew, build
        # 15: the vertical sprig's Freeze and Flip keys went from Hotkeys while linked).
        lent_keys = 0
        for action, combo in list(keys.items()):
            lent = self._sprig_key(action, part.id, to.id)
            if lent is not None and lent not in keys:
                keys[lent] = combo
                lent_keys += 1
        self.hotkeys = keys
        if lent_keys:
            log.info("link: %s lends %d key(s) on itself to %s while linked", part.id, lent_keys, to.id)

    def live_hotkeys(self) -> dict[str, str]:
        """The keys to listen for: all but those on a linked vertical sprig itself, which rest while it's linked (its
        key is lent to the sprig it's a layout of). Otherwise both have the same combo and whichever came last in
        the file won (Dew, build 16)."""
        resting = {s.id for s in self.scenes if s.kind == "part" and s.shape_of}
        if not resting:
            return dict(self.hotkeys)
        aimed = re.compile(r":sprig:(" + "|".join(map(re.escape, resting)) + r")(?=$|:)")
        return {action: combo for action, combo in self.hotkeys.items() if not aimed.search(action)}

    @staticmethod
    def _sprig_key(action: str, was: str, now: str) -> str | None:
        """A hotkey on sprig `was` itself, aimed at sprig `now` instead (None when it isn't one)."""
        found = re.fullmatch(rf"(.+:sprig:){re.escape(was)}((?::[^/]*)?)", action)
        return f"{found.group(1)}{now}{found.group(2)}" if found else None

    def _pool_filters(self, part: Scene) -> None:
        """Just linked: a placement of the sprig and its other canvas's placement share filters from now on
        (share_filters), so each first gets the filters only the other had, switched off where it lacked them. Else
        the vertical one's own (Mosaic, Freeze... with hotkeys and punishments aimed at them) went at the next
        change on the horizontal one (user 2026-12-30: "add it to the vertical counterpart")."""
        taken = {f.id for s in self.sources for f in s.filters}
        for placement in self._placements_of(part):
            for twin in self.filter_twins(placement):
                if not (self.shares_filters(placement) and self.shares_filters(twin)):
                    continue
                for one, other in ((placement, twin), (twin, placement)):
                    have = {f.kind for f in one.filters}
                    for flt in other.filters:
                        if flt.kind not in have:
                            fid = new_filter_id(taken)
                            taken.add(fid)
                            one.filters = [*one.filters, flt.model_copy(deep=True, update={"id": fid, "enabled": False})]
                            have.add(flt.kind)
                self._synced(placement)
                self._synced(twin)

    def _own_copy(self, thing: SourceConfig, canvas: str, depth: int = 0) -> SourceConfig:
        """A copy of a thing as it shows on a canvas, sharing nothing with it: a nested sprig's things are copied too."""
        def tall(name: str) -> str:
            return name if name.lower().endswith("(vertical)") else f"{name} (Vertical)"

        own = thing.model_copy(deep=True, update={"id": self.new_source_id(thing.kind), "name": tall(thing.name),
                                                  "canvas_filters": {}, "canvas_names": {}, "former_ids": {},
                                                  "filters_synced": {}})
        own.filters = [f.model_copy(deep=True) for f in self.filters_for(thing, canvas)]
        self.sources.append(own)
        nested = self.part_of(thing)
        if nested is None or depth > 16:
            return own
        copy = self.shape_for(nested, canvas).model_copy(
            deep=True, update={"id": self.new_id("part"), "name": tall(nested.name), "shape_of": None, "folder": None,
                               "states": [s.model_copy(deep=True) for s in nested.states], "state": nested.state})
        self.scenes.append(copy)
        now: dict[str, str] = {}
        for item in copy.items:
            inner = self._by_id()[0].get(item.source)
            if inner is not None:
                if inner.id not in now:
                    now[inner.id] = self._own_copy(inner, canvas, depth + 1).id
                item.source = now[inner.id]
        for state in copy.states:
            state.hide = [now.get(i, i) for i in state.hide]
        own.settings = {**own.settings, "scene": copy.id}
        if own.settings.get("hide"):
            own.settings["hide"] = [now.get(i, i) for i in own.settings["hide"]]
        return own

    def unlink_sprig(self, part: Scene) -> Scene:
        """A linked vertical sprig goes back to being its own: a copy of each thing with the same settings, in the
        same place, and the blooms on its canvas place it as before. A sprig nested inside is copied whole, so nothing
        in it is shared any more. Returns it."""
        main = self.linked_sprig(part)
        if main is None:
            return part
        taken_back = 0
        for action, combo in list(self.hotkeys.items()):  # its own sprig keys are its again: the copies lent go
            lent = self._sprig_key(action, part.id, main.id)
            if lent is not None and self.hotkeys.get(lent) == combo:
                del self.hotkeys[lent]
                taken_back += 1
        if taken_back:
            log.info("unlink: %s takes back %d key(s) it lent to %s", part.id, taken_back, main.id)
        by_id = self._by_id()[0]
        made: dict[str, str] = {}  # a thing placed twice in a group gets one copy
        for item in part.items:
            thing = by_id.get(item.source)
            if thing is None:
                continue
            if thing.id in made:
                item.source = made[thing.id]
                continue
            own = self._own_copy(thing, part.canvas)
            made[thing.id] = item.source = own.id
        part.shape_of = None
        _BY_ID.pop(id(self), None)  # (shapes() looks its shapes up: no longer one of them)
        if part.own_name:  # (Dew, build 13) its own name back, as it was before linking
            old, part.name, part.own_name = part.name, part.own_name, None
        else:
            old = None
        # The blooms on its canvas keep their own placements (ids, filters, hotkeys and cards aimed at them), each
        # pointed back at it: a new placement for them all lost those (Dew, build 13).
        by_id = self._by_id()[0]
        retargeted = set()
        for scene in self.scenes:
            if scene.canvas != part.canvas:
                continue
            for item in scene.items:
                config = by_id.get(item.source)
                if config is None or config.kind != PART_KIND or config.settings.get("scene") != main.id:
                    continue
                if config.id in retargeted:
                    continue
                if any(i.source == config.id for o in self.scenes if o.canvas != part.canvas for i in o.items):
                    # placed on the other canvas too: this canvas gets a copy of its own
                    own = config.model_copy(deep=True, update={"id": self.new_source_id(PART_KIND)})
                    self.sources.append(own)
                    for o in self.scenes:
                        if o.canvas == part.canvas:
                            for i in o.items:
                                if i.source == config.id:
                                    i.source = own.id
                    config = own
                config.settings = {**config.settings, "scene": part.id}
                config.filters_synced = {}
                if old is not None and config.name == old:
                    config.name = part.name
                retargeted.add(config.id)
        return part

    def named_for_canvas(self, name: str) -> tuple[SourceConfig, str] | None:
        """The source a copy's old name reaches now, and the canvas it means (share_copy)."""
        for source in self.sources:
            canvas = source.canvas_names.get(name)
            if canvas is not None:
                return source, canvas
        return None

    @staticmethod
    def hidden_here(source: SourceConfig) -> set[str]:
        """Sources inside a part that one placement of it hides (its own tweak; other placements still show them)."""
        return {str(s) for s in source.settings.get("hide", [])}

    @staticmethod
    def placement_view(source: SourceConfig, shape: Scene) -> Scene:
        """The part layout as this placement shows it: the same, with its hidden items switched off."""
        return SceneCollection.hide_items(shape, {str(s) for s in source.settings.get("hide", [])})

    @staticmethod
    def hide_items(shape: Scene, hidden: set[str]) -> Scene:
        """A copy of a layout with these sources switched off (the layout itself when there are none)."""
        if not hidden or not any(item.visible and item.source in hidden for item in shape.items):
            return shape
        # A shallow copy sharing the items it doesn't change: views are only drawn, never edited. A deep copy of
        # each sprig was most of the renderer's sprig work when a bloom switch brought in 17 (PC, 2026-11-17).
        items = [item.model_copy(update={"visible": False}) if item.visible and item.source in hidden else item
                 for item in shape.items]
        return shape.model_copy(update={"items": items})

    def state_hidden(self, part: Scene) -> set[str]:
        """What the sprig's current Live state hides (in every layout of it)."""
        main = self.main_part(part)
        state = next((s for s in main.states if s.name == main.state), None)
        return set(state.hide) if state else set()

    def set_state(self, part_id: str, name: str | None) -> None:
        """Switch a sprig to one of its states, or back to as-built with None."""
        main = self.main_part(self.scene(part_id))
        if name is not None and all(s.name != name for s in main.states):
            raise ValueError(f"{main.name!r} has no state {name!r}")
        main.state = name

    def _by_id(self) -> tuple[dict[str, SourceConfig], dict[str, Scene]]:
        """(sources by id, scenes by id), the first of each id as a search from the front finds it.

        Made again only when a source or scene was added, removed or replaced: the look-ups below run for every
        sprig every frame and for every row of Build's list, and searching the lists each time took 0.8-1.1 s on
        the window's thread with a garden of 88 scenes and 149 sources (PC, 2026-11-19).
        """
        sources, scenes = self.sources, self.scenes
        kept = _BY_ID.get(id(self))
        if kept is not None:
            (old_sources, old_scenes), by_source, by_scene, _link = kept
            if (len(old_sources) == len(sources) and len(old_scenes) == len(scenes)
                    and all(map(operator.is_, old_sources, sources)) and all(map(operator.is_, old_scenes, scenes))):
                return by_source, by_scene
        by_source = {s.id: s for s in reversed(sources)}
        by_scene = {s.id: s for s in reversed(scenes)}
        key = id(self)
        link = weakref.ref(self, lambda _gone: (_BY_ID.pop(key, None), _SHAPES.pop(key, None)))
        _BY_ID[key] = ((list(sources), list(scenes)), by_source, by_scene, link)
        return by_source, by_scene

    def parts_inside(self, scene: Scene) -> list[Scene]:
        """Parts placed directly in a scene (as main parts)."""
        out = []
        sources, scenes = self._by_id()
        for item in scene.items:
            source = sources.get(item.source)  # an item can outlive its source for a moment while it is removed
            if source is None or source.kind != PART_KIND:
                continue
            part = scenes.get(source.settings.get("scene"))
            # "is", not "in": "in" compared whole sprigs field by field (pydantic __eq__), ~6% of a core on the render
            # thread for a bloom of sprigs, walked every frame (Maple, Mac build 22, T Plugins, 2026-12-20)
            if part is not None and part.kind == "part" and part.shape_of is None and all(p is not part for p in out):
                out.append(part)
        return out

    def inner_shapes(self, scene: Scene) -> list[Scene]:
        """The part layouts a scene draws: each placed part in the shape for the scene's canvas."""
        return [self.shape_for(p, scene.canvas) for p in self.parts_inside(scene)]

    def part_users(self) -> dict[str, list[Scene]]:
        """Every placed part's id -> the shows and parts that place it (a part counts once, whichever of its
        shapes places it). One walk for all parts: Build's list asks for each sprig's count."""
        users: dict[str, list[Scene]] = {}
        for s in self.scenes:
            placed = self.parts_inside(s)
            if placed:
                user = self.main_part(s)
                for p in placed:
                    by = users.setdefault(p.id, [])
                    if not any(u is user for u in by):
                        by.append(user)
        return users

    def part_uses(self, part_id: str) -> list[Scene]:
        """Shows and parts that place this part (a part counts once, whichever of its shapes places it)."""
        return self.part_users().get(part_id, [])

    def contains(self, scene: Scene, part_id: str, _seen: frozenset = frozenset()) -> bool:
        """True if `scene` is the part or places it, at any depth and in any shape.

        Used to refuse a part inside itself. Shapes count as their part.
        """
        target = next((s.shape_of or s.id for s in self.scenes if s.id == part_id), part_id)
        main = self.main_part(scene)
        if main.id == target:
            return True
        if main.id in _seen:
            return False
        seen = _seen | {main.id}
        return any(self.contains(p, target, seen) for shape in self.shapes(main) for p in self.parts_inside(shape))

    def part_order(self) -> list[Scene]:
        """Part layouts in the order to render them: each after the layouts it draws. Cycles are skipped."""
        order: list[Scene] = []
        state: dict[str, str] = {}
        for part in self.part_scenes():
            self._visit_parts(part, state, order)
        return order

    def _visit_parts(self, part: Scene, state: dict[str, str], order: list[Scene]) -> None:
        """part_order's walk. A method, not a nested function: one that calls itself is a reference cycle
        that Python's cleanup has to find, and part_order runs every frame."""
        if state.get(part.id) in ("done", "busy"):
            return
        state[part.id] = "busy"
        for inner in self.inner_shapes(part):
            self._visit_parts(inner, state, order)
        state[part.id] = "done"
        order.append(part)

    def add_shape(self, part: Scene, canvas_id: str, new_id: str,
                  sizes: dict[str, tuple[int, int]] | None = None) -> Scene:
        """Give a part a layout for another canvas, starting from its main layout scaled to fit.

        The layout moves as one group: it shrinks or grows by the smaller of the two canvas ratios
        and keeps where it sits between the edges, so a webcam frame in the top-right corner stays a
        webcam frame in the top-right corner. `sizes` (source id -> size) gives the group's exact
        bounds; without them, positions just scale with the canvas. Nested parts get their own
        placement sources, because a placement's size follows the layout it sits in. Placements on
        that canvas are refitted so they show the new layout where they showed the old one.
        """
        part = self.main_part(part)
        existing = next((s for s in self.shapes(part) if s.canvas == canvas_id), None)
        if existing is not None:
            return existing
        src, dst = self.canvas(part.canvas), self.canvas(canvas_id)
        ratio = min(dst.width / src.width, dst.height / src.height)
        box = _bounds(part.items, sizes or {})
        if box is None:
            def move(x: float, y: float) -> tuple[float, float]:
                return x * dst.width / src.width, y * dst.height / src.height
        else:
            left, top, right, bottom = box
            new_left = _keep_between_edges(left, right - left, src.width, (right - left) * ratio, dst.width)
            new_top = _keep_between_edges(top, bottom - top, src.height, (bottom - top) * ratio, dst.height)

            def move(x: float, y: float) -> tuple[float, float]:
                return new_left + (x - left) * ratio, new_top + (y - top) * ratio
        items = []
        for item in part.items:
            source = self.source(item.source)
            if source.kind == PART_KIND:
                copy = source.model_copy(deep=True)
                copy.id = self.new_id(source.id)
                self.sources.append(copy)
                source = copy
            x, y = move(item.x, item.y)
            items.append(item.model_copy(update={"source": source.id, "x": x, "y": y, "scale": item.scale * ratio,
                                                 "scale_y": None if item.scale_y is None else item.scale_y * ratio,
                                                 "bounds_size": (item.bounds_size[0] * ratio,
                                                                 item.bounds_size[1] * ratio)}))
        shape = Scene(id=new_id, name=part.name, canvas=canvas_id, kind="part", shape_of=part.id, items=items)
        self.scenes.append(shape)
        if self._all_cards(shape):  # a plugin's card sprig: each card starts as + Add starts it on this canvas, not
            taken: list = []        # shrunk with the canvas (user 2026-12-25: half size on the vertical canvas)
            for at, item in enumerate(shape.items):
                place = self._card_start(shape, item, taken)
                shape.items[at] = item.model_copy(update={"x": place.x, "y": place.y, "scale": place.scale,
                                                          "scale_y": None, "rotation": 0.0, "crop": place.crop})
                taken.append(self._box_of(shape.items[at]))
        self._refit_placements(part, canvas_id, (src.width, src.height), (dst.width, dst.height))
        return shape

    def _card_class(self, config: SourceConfig | None):
        """The plugin class of a card that starts in a corner (own_sprig + own_sprig_corner), else None."""
        if config is None:
            return None
        from sprigcast.core.source import source_class  # plugin kinds register at run time

        cls = source_class(config.kind)
        return cls if cls is not None and getattr(cls, "own_sprig", None) and getattr(cls, "own_sprig_corner", None) \
            else None

    def _all_cards(self, layout: Scene) -> bool:
        return bool(layout.items) and all(self._card_class(self.source(i.source)) is not None for i in layout.items)

    def _card_size(self, config: SourceConfig, cls) -> tuple[tuple[int, int], Any]:
        """(its picture's size, its height share): a vertical twin's own (tall_twin), else the card's."""
        if config.settings.get("follows") and getattr(cls, "tall_twin", None):
            return tuple(cls.tall_twin), getattr(cls, "tall_twin_height", None) or getattr(cls, "own_sprig_height", None)
        return tuple(cls.own_sprig), getattr(cls, "own_sprig_height", None)

    def _card_start(self, layout: Scene, item: SceneItem, taken: list | None = None) -> SceneItem:
        """Where and how big + Add starts this card in this layout (readable_place)."""
        config = self.source(item.source)
        cls = self._card_class(config)
        size, share = self._card_size(config, cls)
        return self.readable_place(size, cls.own_sprig_corner, share, getattr(cls, "own_sprig_band", None), layout,
                                   item.source, taken)

    def _box_of(self, item: SceneItem) -> tuple[float, float, float, float]:
        config = self.source(item.source)
        size, _share = self._card_size(config, self._card_class(config))
        w, h = item.cropped_size(size)
        return (item.x, item.y, item.x + w * item.scale, item.y + h * item.scale)

    def adopt_built_in_filters(self, had: set[str] | list[str]) -> list[str]:
        """Once per garden, when the filter plugins became part of SprigCast (user 2026-12-27): a filter of a plugin
        this PC never added did nothing until now, and would start drawing (a forgotten Curtain or Freeze covering a
        camera, Oak's note). Those are switched off, so the garden looks as it did; the others are left as they are.
        `had`: the old plugin ids this PC had added. Returns the filters' names switched off."""
        if self.filters_built_in >= 1:
            return []
        from sprigcast.effects import BUILT_IN

        quiet = {kind for plugin_id, kinds in BUILT_IN.items() if plugin_id not in set(had) for kind in kinds}
        off: list[str] = []
        lists = [config.filters for config in self.sources]
        lists += [item.effects for scene in self.scenes for item in scene.items]
        for filters in lists:
            for f in filters:
                if f.kind in quiet and f.enabled:
                    f.enabled = False
                    off.append(f.name)
        self.filters_built_in = 1
        return off

    def adopt_gradients(self, had: bool) -> list[str]:
        """A garden opened that still had the Gradient plugin's sources (they're Colors now, SourceConfig). `had`:
        this PC had added the plugin. When it hadn't, they showed nothing, so they're hidden where they're placed
        rather than starting to cover what's under them. Returns their names."""
        old = {c.id: c.name for c in self.sources if c._was_gradient}
        if old and not had:
            for scene in self.scenes:
                for item in scene.items:
                    if item.source in old:
                        item.visible = False
        for config in self.sources:
            config._was_gradient = False
        return list(old.values())

    def fit_cards(self) -> list[str]:
        """Once per garden (user 2026-12-25, 0.7 test build 4: "on vertical it seem the overlays are sized too
        small now", "make sure on both they are scaled properly to the canvas when placed"): a plugin card on a
        vertical canvas that is smaller than + Add starts it now (scene.PORTRAIT_GROW, or a layout made by
        shrinking the horizontal one with the canvas) grows to that size, keeping the corner it sits nearest, and
        stays on the canvas. A card turned, locked, or bigger already is left as it is. Returns the cards' names."""
        if self.cards_fitted >= 1:
            return []
        from sprigcast.core.source import source_class

        if all(source_class(c.kind) is not None for c in self.sources):  # (in safe mode plugins aren't loaded)
            self.cards_fitted = 1
        grown: list[str] = []
        tall = {c.id for c in self.canvases if c.height > c.width}
        for layout in self.scenes:
            if layout.kind != "part" or layout.canvas not in tall or not self._all_cards(layout):
                continue
            canvas = self.canvas(layout.canvas)
            for item in layout.items:
                start = self._card_start(layout, item)
                if item.rotation or item.locked or item.scale_y is not None or item.scale >= start.scale * 0.95:
                    continue
                config = self.source(item.source)
                if getattr(self._card_class(config), "own_sprig_corner", "") == "bottom_edge":
                    item.x, item.y, item.scale, item.crop = start.x, start.y, start.scale, start.crop
                else:
                    x0, y0, x1, y1 = self._box_of(item)
                    item.scale = start.scale
                    nx0, ny0, nx1, ny1 = self._box_of(item)
                    w, h = nx1 - nx0, ny1 - ny0
                    x = x0 if (x0 + x1) / 2 < canvas.width / 2 else x1 - w  # grows away from its nearest edges
                    y = y0 if (y0 + y1) / 2 < canvas.height / 2 else y1 - h
                    item.x = max(0.0, min(x, canvas.width - w))
                    item.y = max(0.0, min(y, canvas.height - h))
                grown.append(config.name)
        return grown

    def copy_sprig_for(self, part: Scene, bloom: Scene) -> Scene:
        """(user 2026-12-16 edit-once warning: "make a copy just for this bloom") A copy of a sprig (every shape,
        the same leaves) that this bloom and its twins show instead, so changing it leaves the other blooms that
        used it alone. Nested sprigs inside get their own placements, as a copied layout needs. Returns the copy."""
        main = self.main_part(part)
        copy = main.model_copy(deep=True, update={"id": self.new_id("part"),
                                                 "name": self.free_name(f"{main.name} ({bloom.name})", "sprig")})
        made = [copy]
        for shape in self.shapes(main)[1:]:
            made.append(shape.model_copy(deep=True, update={"id": self.new_id(f"{copy.id}-{shape.canvas}"),
                                                           "name": copy.name, "shape_of": copy.id}))
        for layout in made:
            for item in layout.items:
                source = self.source(item.source)
                if source is not None and source.kind == PART_KIND:  # its own placement, with its own tweaks
                    own = source.model_copy(deep=True, update={"id": self.new_id("part-src")})
                    self.sources.append(own)
                    item.source = own.id
        self.scenes.extend(made)
        by_id = {c.id: c for c in self.sources}
        for member in self.linked_with(bloom.id):
            for item in member.items:
                placement = by_id.get(item.source)
                if placement is not None and placement.kind == PART_KIND and self.part_of(placement) is main:
                    placement.settings = {**placement.settings, "scene": copy.id}
                    placement.name = copy.name
        return copy

    def place_from(self, item: SceneItem, layout: Scene, other: SceneItem, other_layout: Scene,
                   size: tuple[int, int] | None) -> None:
        """(user 2026-12-16 "Start from the other canvas") Give item the place `other` has on its canvas, scaled
        by the smaller of the two canvas ratios and kept the same share of the way between the edges (a camera in
        the top-right corner stays in the top-right corner): a draft to adjust. Only when asked; the canvases are
        set up on their own otherwise."""
        src, dst = self.canvas(other_layout.canvas), self.canvas(layout.canvas)
        ratio = min(dst.width / src.width, dst.height / src.height)
        if size and size[0] and size[1] and self.hugging(other):  # the crop is only its box: this one gets its own
            other = other.model_copy()
            self._hug_thing(other, (0, 0, 0, 0), Canvas(id="", width=size[0], height=size[1]))
        w, h = other.drawn_size(size) if size and size[0] and size[1] else (0.0, 0.0)
        if w and h:
            x = _keep_between_edges(other.x, w, src.width, w * ratio, dst.width)
            y = _keep_between_edges(other.y, h, src.height, h * ratio, dst.height)
        else:
            x, y = other.x * dst.width / src.width, other.y * dst.height / src.height
        for field in ("rotation", "crop", "align", "bounds", "bounds_align", "flip_x", "flip_y"):
            setattr(item, field, getattr(other, field))
        item.x, item.y = round(x, 2), round(y, 2)
        item.scale = other.scale * ratio
        item.scale_y = None if other.scale_y is None else other.scale_y * ratio
        item.bounds_size = (other.bounds_size[0] * ratio, other.bounds_size[1] * ratio)

    def layout_from(self, layout: Scene, other_layout: Scene, sizes: dict) -> int:
        """Every leaf in layout that's also in other_layout takes its place from there (place_from). How many."""
        theirs = {}
        for placed in other_layout.items:
            theirs.setdefault(placed.source, placed)
        done = 0
        for item in layout.items:
            other = theirs.get(item.source)
            if other is not None:
                self.place_from(item, layout, other, other_layout, sizes.get(item.source))
                done += 1
        return done

    def make_part(self, scene: Scene, indices: list[int], name: str) -> tuple[Scene, SourceConfig]:
        """Move some of a scene's items into a new part and put the part where they were.

        The part is laid out on the scene's canvas and the items keep their positions, so nothing
        moves on screen. The placement goes where the top-most moved item was. Returns the part and
        its placement source.
        """
        chosen = sorted({i for i in indices if 0 <= i < len(scene.items)})
        if not chosen:
            raise ValueError("no items to make a part from")
        part = Scene(id=self.new_id("part"), name=name, canvas=scene.canvas, kind="part",
                     items=[scene.items[i] for i in chosen])
        self.scenes.append(part)
        placement = SourceConfig(id=self.new_id("part-src"), kind=PART_KIND, name=name, settings={"scene": part.id})
        self.sources.append(placement)
        at = chosen[-1] - (len(chosen) - 1)  # where the top-most item lands once the others are gone
        scene.items = [item for i, item in enumerate(scene.items) if i not in set(chosen)]
        scene.items.insert(at, SceneItem(source=placement.id))
        return part, placement

    def group(self, scene: Scene, indices: list[int], name: str) -> tuple[Scene, SourceConfig]:
        """(user 2026-12-27 "add a group system") Put some of a bloom's (or a group's) things in a group, placed where
        they were, so nothing moves on screen: a group is a sprig that holds several things (make_part)."""
        return self.make_part(scene, indices, name)

    def ungroup(self, scene: Scene, index: int) -> list[SceneItem]:
        """(user 2026-12-27) Take a group apart where it's placed: its things go straight into this bloom (and the
        blooms linked to it, each from the group's layout for its canvas), where the group was, looking the same.
        A group other blooms still use stays for them; one nobody uses any more goes (its things stay, now here).
        Refused (ValueError, worded for the streamer) when the group is placed in a way its things can't take on
        one by one: turned, mirrored, cropped by hand, in a box, with its own filters or effects, or with Live
        states. Returns the things now in `scene`, in order."""
        item = scene.items[index] if 0 <= index < len(scene.items) else None
        placement = next((c for c in self.sources if item is not None and c.id == item.source), None)
        if placement is None or placement.kind != PART_KIND:
            raise ValueError("That isn't a group.")
        part = self.main_part(self.scene(placement.settings.get("scene", "")))
        mine = {c.id: c for c in self.sources if c.kind == PART_KIND and (inner := next(
            (s for s in self.scenes if s.id == c.settings.get("scene")), None)) is not None
                and self.main_part(inner) is part}
        targets: list[tuple[Scene, int]] = [(scene, index)]
        for show in self.linked_with(scene.id)[1:] if scene.kind == "show" else []:
            at = next((i for i, it in enumerate(show.items) if it.source == placement.id), None)
            if at is None:  # a twin's own placement of the same group (Add to Blooms gives each canvas one)
                at = next((i for i, it in enumerate(show.items) if it.source in mine), None)
            if at is not None:
                targets.append((show, at))
        for show, at in targets:
            it = show.items[at]
            config = mine[it.source]
            if config.filters or any(config.canvas_filters.values()):
                raise ValueError("The group has its own filters: remove them first.")
            hug = tuple(config.settings.get(HUG) or ())
            if it.rotation % 360:
                raise ValueError("The group is turned: turn it straight first.")
            if it.flip_x or it.flip_y:
                raise ValueError("The group is mirrored: undo the flip first.")
            if it.bounded:
                raise ValueError("The group sits in a box (Bounds): turn Bounds off first.")
            if any(it.crop) and tuple(it.crop) != hug:
                raise ValueError("The group is cropped: uncrop it first.")
            if it.effects or it.show_transition or it.hide_transition:
                raise ValueError("The group has its own effects or transitions: remove them first.")
            if it.scale != it.sy and any(c.rotation % 360 for c in self.shape_for(part, show.canvas).items):
                raise ValueError("The group is stretched and holds a turned thing: unstretch it first.")
        if part.states:
            raise ValueError("The group has Live states: remove them first.")
        out: list[SceneItem] = []
        for show, at in sorted(targets, key=lambda t: -t[1]):
            it = show.items[at]
            config = mine[it.source]
            hidden = set(config.settings.get("hide") or ())  # things this placement hides (Build's tweaks)
            left, top = it.crop[0], it.crop[1]
            sx, sy = it.scale, it.sy
            things = []
            for child in self.shape_for(part, show.canvas).items:
                c = child.model_copy(deep=True)
                c.x, c.y = it.x + (child.x - left) * sx, it.y + (child.y - top) * sy
                c.scale, c.scale_y = child.scale * sx, (None if child.scale_y is None and sx == sy else child.sy * sy)
                if c.bounded:
                    c.bounds_size = (child.bounds_size[0] * sx, child.bounds_size[1] * sy)
                c.visible = child.visible and it.visible and child.source not in hidden
                c.locked = child.locked or it.locked
                things.append(c)
            show.items[at:at + 1] = things
            if show is scene:
                out = things
        used = {i.source for sc in self.scenes for i in sc.items}
        self.sources = [c for c in self.sources if c.id not in mine or c.id in used]
        if not self.part_uses(part.id) and self.overlay != part.id:
            self.remove_sprig(part)
        return out

    def bloom_sprig(self, show: Scene) -> Scene | None:
        """The sprig a bloom shows (blooms hold sprigs only): the one named after it, else its top one."""
        sources = {c.id: c for c in self.sources}
        parts = [p for p in (self.part_of(sources[i.source]) for i in reversed(show.items) if i.source in sources)
                 if p is not None]
        return next((p for p in parts if p.name == show.name), parts[0] if parts else None)

    def own_sprig_of(self, show: Scene) -> Scene | None:
        """(user 2026-12-16 "things feel redundant") The sprig that is this bloom's own: named after the bloom (or
        its main twin) and shown by no other bloom family. Build can show it as the bloom itself, and renaming the
        bloom renames it. None for a bloom showing only shared sprigs."""
        family = self.linked_with(show.id)
        root = next((b for b in family if b.linked_to is None), family[0])
        part = self.bloom_sprig(root)
        if part is None or part.name not in {b.name for b in family}:
            return None
        ids = {b.id for b in family}
        if any(user.id not in ids for user in self.part_uses(part.id)):
            return None
        return part

    def own_sprigs(self) -> dict[str, str]:
        """Every bloom's own sprig: sprig id -> the bloom (main twin) it belongs to."""
        found: dict[str, str] = {}
        for bloom in self.scenes:
            if bloom.kind == "show" and bloom.linked_to is None:
                part = self.own_sprig_of(bloom)
                if part is not None:
                    found.setdefault(part.id, bloom.id)
        return found

    def leaf_sprig(self, show: Scene) -> Scene | None:
        """The sprig a leaf added to a bloom goes in: the one named after it, else its top one that isn't a plugin's
        own sprig. None: the bloom needs a sprig of its own. A bloom holding only plugin sprigs put a new camera
        or picture inside a plugin's sprig, which every other bloom showing that plugin then showed too (sweep
        2026-12-16)."""
        sources = {c.id: c for c in self.sources}
        parts = [p for p in (self.part_of(sources[i.source]) for i in reversed(show.items) if i.source in sources)
                 if p is not None]
        named = next((p for p in parts if p.name == show.name), None)
        if named is not None:
            return named
        plugins = next((f.id for f in self.part_folders() if f.name.strip().lower() == "plugins"), None)
        return next((p for p in parts if not self._plugin_sprig(p, plugins, sources)), None)

    def _plugin_sprig(self, part: Scene, plugins_folder: str | None, sources: dict) -> bool:
        """A plugin's own sprig: filed in Plugins, or holding only plugins that live in sprigs of their own."""
        from sprigcast.core.source import source_class

        if plugins_folder is not None and part.folder == plugins_folder:
            return True
        kinds = [sources[i.source].kind for i in part.items if i.source in sources]
        return bool(kinds) and all(getattr(source_class(k), "own_sprig", None) for k in kinds)

    def sound_files_off_leaves(self) -> list[str]:
        """(user 2026-12-19, via Bramble: sound files live in Sound only, no leaf in Leaves) A sound file still placed
        as a leaf is taken out of every scene it is in; the blooms it played in through those leaves become its
        Plays In picks (kept: picks it already had), so it still starts and stops with them. A file set to play by
        hand or from opening keeps that. Returns the ids moved."""
        from sprigcast.sources.media import is_sound_file, plays_mode

        sound = {c.id: c for c in self.sources if c.kind == "media"
                 and (c.settings.get("only") == "sound" or is_sound_file(str(c.settings.get("path", "") or "")))}
        if not sound:
            return []
        holders: dict[str, list[Scene]] = {}
        for scene in self.scenes:
            for item in scene.items:
                if item.source in sound:
                    holders.setdefault(item.source, [])
                    if item.visible and scene not in holders[item.source]:
                        holders[item.source].append(scene)
        if not holders:
            return []
        shows = [s for s in self.scenes if s.kind == "show"]
        for source_id, scenes in holders.items():
            config = sound[source_id]
            blooms: list[str] = [str(b) for b in (config.settings.get("blooms") or [])]
            for scene in scenes:
                main = self.main_part(scene)
                within = [main] if main.kind == "show" else [s for s in shows if self.contains(s, main.id)]
                for show in within:
                    key = self.bloom_key(show.id)
                    if key and key not in blooms:
                        blooms.append(key)
            settings = dict(config.settings)
            if plays_mode(settings) not in ("hand", "open"):
                settings["plays"] = "bloom"
                if blooms:
                    settings["blooms"] = blooms
            settings.setdefault("only", "sound")
            config.settings = settings
        for scene in self.scenes:
            scene.items = [i for i in scene.items if i.source not in holders]
        _BY_ID.pop(id(self), None)
        return list(holders)

    def retire_leaves(self, kinds: tuple[str, ...] | None = None) -> list[str]:
        """A plugin that was a leaf and is a tool now (RETIRED_LEAVES): its leaves go, with their vertical twins, and
        so does a sprig left with nothing in it (the plugin's own sprig) and that sprig's places in blooms. What the
        leaf had (its leader's settings) is kept in `retired`, for the tool to carry on with the same choices.
        Returns the names of the leaves removed."""
        kinds = RETIRED_LEAVES if kinds is None else kinds
        gone = [s for s in self.sources if s.kind in kinds]
        if not gone:
            return []
        for config in gone:
            if not config.settings.get("follows") or config.kind not in self.retired:
                kept = {k: v for k, v in config.settings.items() if k != "follows"}
                if not config.settings.get("follows") or kept:
                    self.retired[config.kind] = kept
        ids = {s.id for s in gone}
        held = [part for part in self.parts() if any(i.source in ids for shape in self.shapes(part) for i in shape.items)]
        for scene in self.scenes:
            scene.items = [i for i in scene.items if i.source not in ids]
        self.sources = [s for s in self.sources if s.id not in ids]
        _BY_ID.pop(id(self), None)
        for part in held:
            if part in self.scenes and not any(shape.items for shape in self.shapes(part)):
                self.remove_sprig(part)
        _BY_ID.pop(id(self), None)
        return sorted((s.name for s in gone), key=str.casefold)

    def place_by_hand(self, kinds: dict[str, tuple[int, int]] | None = None) -> list[str]:
        """(user 2026-12-27: "Sprig only ... the user would manually add it to the scenes they want") Once per garden.
        Acorn Toss was laid over every bloom by the engine alone (its Show on Every Bloom, or the blooms ticked under
        Shows In), in no bloom's own list. Now it is a sprig like any other, so in a garden from before, its sprig is
        really put, on top, on each bloom it was being shown on (a bloom that leaves the Overlay out stayed clean of
        it and still does), and those two settings go. The stream looks as it did; the streamer takes the sprig off
        the blooms where they don't want it, and moves or resizes it. kinds: plugin kind -> its size (LAID_OVER).
        Returns the blooms' names it was put on."""
        kinds = LAID_OVER if kinds is None else kinds
        put: list[str] = []
        if self.sprigs_by_hand < 1:
            for kind in kinds:
                put += self._place_kind_by_hand(kind, tuple(kinds[kind]))
        if self.sprigs_by_hand < 2:  # (also a garden 0.7 test build 6 moved: Lichen) see _layouts_where_placed
            for kind in kinds:
                self._layouts_where_placed(kind)
        self.sprigs_by_hand = 2
        return put

    def _own_sprigs_of(self, kind: str) -> list[Scene]:
        """The sprigs (main parts) that hold nothing but this plugin's leaves, in every layout."""
        kind_of = {c.id: c.kind for c in self.sources}
        return [p for p in self.scenes if p.kind == "part" and p.shape_of is None and p.items
                and all(kind_of.get(i.source) == kind for shape in self.shapes(p) for i in shape.items)]

    def _place_kind_by_hand(self, kind: str, size: tuple[int, int]) -> list[str]:
        """place_by_hand for one plugin. However many leaves of it a garden holds, they all draw the same throws,
        so the plugin counts as one: a bloom that shows any of them, at any depth, already shows it and gets
        nothing (Lichen: a garden with two got each one's sprig on the other's blooms). The rest get one sprig that
        holds only the plugin: one the garden has, else one made for it (inside a bigger sprig that holds a whole
        show, only the plugin was laid over the other blooms, never that sprig: Alder)."""
        leaves = [c for c in self.sources if c.kind == kind and not c.settings.get("follows")]
        every, only = False, set()
        for config in leaves:
            mine = config.settings.get("every_bloom", True) is not False
            picks = config.settings.get("only_blooms")
            every = every or mine
            if not mine and isinstance(picks, (list, tuple)):
                only |= {self.bloom_key(str(p)) for p in picks}
            config.settings = {k: v for k, v in config.settings.items() if k not in ("every_bloom", "only_blooms")}
        if not leaves or (not every and not only):
            return []
        ids = {c.id for c in self.sources if c.kind == kind}  # (a twin shows it too)
        holders = {self.main_part(p).id for p in self.scenes
                   if p.kind == "part" and any(i.source in ids for i in p.items)}
        canvases = {c.id for c in self.canvases}
        home = next(iter(self._own_sprigs_of(kind)), None)
        put: list[str] = []
        for scene in self.scenes:
            if scene.kind != "show" or not scene.overlay or scene.canvas not in canvases:
                continue
            if not every and self.bloom_key(scene.id) not in only:
                continue
            if any(i.source in ids for i in scene.items) or any(self.contains(scene, h) for h in holders):
                continue  # it shows there already
            if home is None:
                home = self.own_sprig(scene, leaves[0].id, size, leaves[0].name,
                                      canvases=[c.id for c in self.canvases])
            placement = SourceConfig(id=self.new_id("part-src"), kind=PART_KIND, name=home.name,
                                     settings={"scene": home.id})
            self.sources.append(placement)
            # last is on top; fitted whole and centered where the sprig's layout is for another canvas's size,
            # as the engine's own pass did (Root), until _layouts_where_placed gives that canvas its own
            at = self.canvas(self.shape_for(home, scene.canvas).canvas)
            on = self.canvas(scene.canvas)
            k = min(on.width / at.width, on.height / at.height) if at.width > 0 and at.height > 0 else 1.0
            scene.items.append(SceneItem(source=placement.id, x=(on.width - at.width * k) / 2,
                                         y=(on.height - at.height * k) / 2, scale=k, align="top_left"))
            put.append(scene.name)
        return put

    def _layouts_where_placed(self, kind: str) -> list[str]:
        """(user 2026-12-27: "Works for both horizontal n vertical") The plugin's own sprig gets a layout of its own
        on every canvas a bloom shows it on, where it had only its first canvas's. Without one, a vertical bloom
        showed the horizontal layout small in the middle and tall_twins, which works layout by layout, had nowhere
        to put the vertical twin (Lichen, 0.7 test build 6). Returns the sprigs' names it gave a layout."""
        configs = {c.id: c for c in self.sources}
        given: list[str] = []
        for part in self._own_sprigs_of(kind):
            for scene in list(self.scenes):  # (add_shape adds layouts to it)
                if scene.kind != "show" or any(s.canvas == scene.canvas for s in self.shapes(part)):
                    continue
                if not any(self.part_of(configs[i.source]) is part for i in scene.items if i.source in configs):
                    continue
                try:
                    self.add_shape(part, scene.canvas, self.new_id("part"))
                except (KeyError, ValueError, ZeroDivisionError):
                    continue  # (a canvas that is gone: the bloom keeps the layout it had)
                given.append(part.name)
        return given

    def tall_twins(self, kinds: dict[str, tuple[int, int]] | None = None) -> list[str]:
        """A plugin that gained a vertical twin (tall_twin) after gardens already held it: on each vertical canvas
        its wide leaf is swapped for a twin that follows it, filling what shows, as + Add makes one now (own_sprig).
        kinds: plugin kind -> its twin's size (TALL_TWINS). The twin keeps the leaf's filters, effects and show and
        hide transitions; its place and turn go, since they fitted a wide picture. A garden made before the twin kept the wide leaf on the vertical
        canvas, where Critter Faces sat off the face (Dew, 0.7 test build 4). Returns the twins' names."""
        kinds = TALL_TWINS if kinds is None else kinds
        tall = {c.id for c in self.canvases if c.height > c.width}
        by_id = {s.id: s for s in self.sources}
        if not tall or not any(s.kind in kinds and not s.settings.get("follows") for s in self.sources):
            return []
        for scene in list(self.scenes):  # a sprig with no layout of its own for a vertical canvas that shows it
            for item in scene.items if scene.canvas in tall else ():
                config = by_id.get(item.source)
                part = self.part_of(config) if config is not None else None
                if part is None or part.canvas in tall or any(s.canvas == scene.canvas for s in self.shapes(part)):
                    continue
                if any(by_id[i.source].kind in kinds for i in part.items if i.source in by_id):
                    self.add_shape(part, scene.canvas, self.new_id("part"))
        made: list[str] = []
        for shape in self.scenes:
            if shape.kind != "part" or shape.canvas not in tall:
                continue
            for at, item in enumerate(shape.items):
                config = by_id.get(item.source)
                if config is None or config.kind not in kinds or config.settings.get("follows"):
                    continue
                twin = next((s for s in self.sources if s.kind == config.kind
                             and s.settings.get("follows") == config.id), None)
                if twin is None:  # with its leader's settings: one whose leader no bloom shows goes by its own
                    twin = SourceConfig(id=self.new_source_id(config.kind), kind=config.kind,
                                        name=f"{config.name} (vertical)",
                                        settings={**config.settings, "follows": config.id},
                                        filters=[f.model_copy(deep=True) for f in config.filters],
                                        canvas_filters={c: [f.model_copy(deep=True) for f in fs]
                                                        for c, fs in config.canvas_filters.items()})
                    self.sources.append(twin)
                place = self.readable_place(kinds[config.kind], None, None, None, shape, twin.id)
                place.visible, place.locked, place.effects = item.visible, item.locked, item.effects
                place.show_transition, place.hide_transition = item.show_transition, item.hide_transition
                shape.items[at] = place
                made.append(twin.name)
        return made

    def wrap_old_blooms(self) -> list[Scene]:
        """wrap_blooms once for a garden, the first time a build with this opens it (it then wraps what is loose,
        as every start did before). From then on a garden opened again keeps what's in its blooms: things a group
        was taken apart into (Ungroup, 2026-12-27) stay loose, where every start had put them back in a new group
        named after the bloom ("Video Request 2")."""
        if self.blooms_wrapped:
            return []
        return self.wrap_blooms()

    def wrap_blooms(self) -> list[Scene]:
        """Blooms hold sprigs only. A bloom with anything else in it gets one sprig named after it, holding
        everything it had, placed full canvas, so nothing changes on air. A bloom's vertical twin (linked_to)
        becomes that sprig's vertical shape. New sprigs go in the Nested Blooms folder. Returns them."""
        made: list[Scene] = []
        by_bloom: dict[str, Scene] = {}
        kinds = {c.id: c.kind for c in self.sources}
        loose = [s for s in self.scenes if s.kind == "show" and any(kinds.get(i.source) != PART_KIND for i in s.items)]
        loose.sort(key=lambda s: s.linked_to is not None)  # main shapes first, their twins after
        for show in loose:
            twin = by_bloom.get(show.linked_to or "")
            if twin is not None and not any(sh.canvas == show.canvas for sh in self.shapes(twin)):
                shape = Scene(id=self.new_id(f"{twin.id}-{show.canvas}"), name=twin.name, canvas=show.canvas,
                              kind="part", shape_of=twin.id, items=show.items)
                self.scenes.append(shape)
                placement = SourceConfig(id=self.new_id("part-src"), kind=PART_KIND, name=twin.name,
                                         settings={"scene": twin.id})
                self.sources.append(placement)
                show.items = [SceneItem(source=placement.id)]
                continue
            taken = {p.name for p in self.parts()}
            name, n = show.name, 2
            while name in taken:
                name, n = f"{show.name} {n}", n + 1
            part, _placement = self.make_part(show, list(range(len(show.items))), name)
            folder = next((f for f in self.part_folders() if f.name == NESTED_FOLDER), None) \
                or self.add_folder(show.canvas, NESTED_FOLDER, holds="part")
            part.folder = folder.id
            by_bloom[show.id] = part
            made.append(part)
        self.blooms_wrapped = True
        return made

    def plugins_folder(self, canvas_id: str | None = None) -> SceneFolder:
        """The "Plugins" sprig folder each plugin's own sprig is filed in (user 2026-12-05), made when missing (on
        `canvas_id`, else the first canvas). The one place that finds it, so there is only ever one."""
        return next((f for f in self.part_folders() if f.name.strip().lower() == "plugins"), None) \
            or self.add_folder(canvas_id or self.canvases[0].id, "Plugins", holds="part")

    def file_plugin_sprigs(self, plugin_kinds: set[str]) -> int:
        """Older gardens: a plugin's own sprig (each of its leaves a plugin's) listed loose, made before plugins were
        filed in the Plugins folder (user 2026-12-05), goes in it. Only sprigs in no folder: one you filed somewhere
        yourself stays there. Nothing on air or in a bloom changes; the folder is only the list. How many moved."""
        sources = {s.id: s.kind for s in self.sources}
        loose = [p for p in self.scenes if p.kind == "part" and p.shape_of is None and p.folder is None and p.items
                 and all(sources.get(i.source) in plugin_kinds for i in p.items)]
        if loose:
            folder = self.plugins_folder(loose[0].canvas)
            for part in loose:
                part.folder = folder.id
        return len(loose)

    def own_sprig(self, scene: Scene, source_id: str, size: tuple[int, int], name: str,
                  corner: str | None = None, height_share: float | None = None,
                  band_share: float | None = None, canvases: list[str] | None = None) -> Scene:
        """canvases: a loose sprig (user 2026-12-06: plugins are added like sprigs, from the Sprigs side), with a
        layout on each of these canvases and placed in no bloom: `scene` only names the canvas it starts on.

        Put a source in a sprig of its own, on top of this bloom and the blooms linked to it (each
        shape gets a layout fitted to it). It fills the canvas (overlays like Snap), or with corner
        ("top_right" ...) it sits small in that corner (a clock); "bottom_center" is a wide band along
        the bottom (captions), above the bottom corners' cards. height_share: in a corner, its box is this share of the canvas's short side
        tall (a card, so its words start readable), instead of a third of it wide. band_share: a band's
        share of a landscape canvas's width (else 0.72). Sizes follow the canvas, so 720p and 1080p look
        the same. On a portrait canvas, corners and bands keep out of where TikTok, Shorts and Reels draw
        their tabs and captions (app/safe_zones.py). It starts in a free spot: if another plugin's sprig is
        already in that corner it takes the next free one, and a band narrows, then rises, to clear what's
        there (see _free_spot). Returns the sprig."""
        twin_of: dict[str, str] = {}  # a portrait canvas's own source (tall_twin), made once

        def tall_twin(canvas_id: str) -> tuple[str, tuple[int, int]]:
            """A class with tall_twin (Live captions) draws for a portrait canvas through a twin source of its
            own, shaped for it, that follows this one (one picture per source, so one shape can't suit both)."""
            from sprigcast.core.source import source_class

            config = next((c for c in self.sources if c.id == source_id), None)
            cls = source_class(config.kind) if config is not None else None
            twin = getattr(cls, "tall_twin", None)
            canvas = self.canvas(canvas_id)
            if not twin or canvas.height <= canvas.width:
                return source_id, size
            if source_id not in twin_of:
                made = SourceConfig(id=self.new_source_id(config.kind), kind=config.kind,
                                    name=f"{name} (vertical)", settings={"follows": source_id})
                self.sources.append(made)
                twin_of[source_id] = made.id
            return twin_of[source_id], tuple(twin)

        def fitted(canvas_id: str, there: Scene | None) -> SceneItem:
            if there is None:
                there = Scene(id="", name="", canvas=canvas_id)
            taken = self.overlay_boxes(there, canvas_id) if corner else []
            own, shape = tall_twin(canvas_id)
            share = height_share
            if own != source_id:  # a tall twin may start taller than its leader's corner card (Word Bloom's)
                from sprigcast.core.source import source_class

                config = next((c for c in self.sources if c.id == source_id), None)
                share = getattr(source_class(config.kind), "tall_twin_height", None) or height_share
            return self.readable_place(shape, corner, share, band_share, there, own, taken)

        self._mark_card_box(source_id, size)
        if canvases is not None:  # layouts only: nothing is placed (bloom ids "" are dropped below)
            blooms = [Scene(id="", name="", canvas=c) for c in dict.fromkeys([scene.canvas, *canvases])]
        elif scene.kind == "show":
            blooms = self.linked_with(scene.id)
        elif scene.kind == "part":  # a sprig open (blooms hold sprigs only): each of its canvas layouts gets it,
            blooms = [scene] + [s for s in self.shapes(scene) if s is not scene]  # not only the one in view (Dew, b51)
        else:
            blooms = [scene]
        part = Scene(id=self.new_id("part"), name=name, canvas=scene.canvas, kind="part",
                     items=[fitted(scene.canvas, blooms[0] if blooms else scene)])
        self.scenes.append(part)
        for bloom in blooms[1:]:
            shape = self.add_shape(part, bloom.canvas, self.new_id("part"))
            shape.items = [fitted(bloom.canvas, bloom)]
        for bloom in blooms if canvases is None else []:
            placement = SourceConfig(id=self.new_id("part-src"), kind=PART_KIND, name=name, settings={"scene": part.id})
            self.sources.append(placement)
            item = SceneItem(source=placement.id)
            crop = self.hug_crop(part, bloom.canvas, {s.items[0].source: self._own_size(s, size)
                                                       for s in self.shapes(part) if s.items}) if corner else None
            if crop is not None:  # a card (user 2026-12-06): its box hugs the card, so it drags and resizes
                item.crop, item.x, item.y = crop, float(crop[0]), float(crop[1])  # like any leaf; Alt-drag uncrops
                placement.settings = {**placement.settings, HUG: list(crop)}
            bloom.items.append(item)  # last is on top
        return part

    def _own_size(self, shape: Scene, size: tuple[int, int]) -> tuple[int, int]:
        """The picture size of a plugin sprig's one source in this shape (a tall twin has its own)."""
        from sprigcast.core.source import source_class

        config = next((c for c in self.sources if c.id == shape.items[0].source), None)
        twin = getattr(source_class(config.kind), "tall_twin", None) if config is not None else None
        return tuple(twin) if twin and config.settings.get("follows") else tuple(size)

    # (scene id, source id, "x" or "y") -> where that place is held while its box changes from alert to alert
    _spots: dict = PrivateAttr(default_factory=dict)

    def _held_at(self, key: tuple, at: float, old_len: float, new_len: float, canvas_len: float) -> float:
        """Where a place goes along one side as its box (canvas pixels) changes: the edge or middle nearest where it
        shows stays put. The same one is kept from box to box, so alerts of many sizes never walk it across the
        canvas; moving it by hand picks anew."""
        spot = self._spots.get(key)
        if spot is None or abs(spot.at - at) > 0.6 or abs(spot.length - old_len) > 1.5:
            middle = at + old_len / 2
            share = 0.0 if middle < canvas_len / 3 else 1.0 if middle > canvas_len * 2 / 3 else 0.5
            spot = _Spot(at, old_len, share, at + old_len * share)
        moved = spot.anchor - new_len * spot.share
        if moved + new_len > canvas_len:  # on the canvas, as far as it fits
            moved = max(min(moved, 0.0), canvas_len - new_len)
        if moved < 0 <= spot.anchor:
            moved = 0.0
        self._spots[key] = _Spot(moved, new_len, spot.share, spot.anchor)
        return moved

    def _follow_box(self, config: SourceConfig, size: tuple[int, int]) -> tuple[bool, bool]:
        """keep_cards_put for a box_follows plugin: (a place moved, its settings changed). A box of another shape also
        ends a stretch made for the last one (user 2026-12-22 "so that I don't have to manually unlink and adjust")."""
        new = (float(size[0]), float(size[1]))
        try:
            old = (float(config.settings.get(CARD_W, new[0])), float(config.settings.get(CARD_H, new[1])))
        except (TypeError, ValueError):
            old = new
        noted = CARD_W in config.settings and CARD_H in config.settings
        if noted and abs(new[0] - old[0]) < 0.5 and abs(new[1] - old[1]) < 0.5:
            return False, False
        moved = False
        reshaped = min(old) > 0 and abs(new[0] / new[1] - old[0] / old[1]) > 0.01
        canvases = {c.id: c for c in self.canvases}
        for scene in self.scenes if old != new else []:
            canvas = canvases.get(scene.canvas)
            for item in scene.items:
                if item.source != config.id or item.bounded or canvas is None:
                    continue
                old_w, old_h = item.cropped_size(old)
                old_w, old_h = old_w * item.scale, old_h * item.sy
                if reshaped:
                    item.scale_y, item.crop = None, (0, 0, 0, 0)  # (a crop cut for the last picture too)
                new_w, new_h = item.cropped_size(new)
                item.x = self._held_at((scene.id, item.source, "x"), item.x, old_w, new_w * item.scale, canvas.width)
                item.y = self._held_at((scene.id, item.source, "y"), item.y, old_h, new_h * item.sy, canvas.height)
                moved = True
        config.settings = {**config.settings, CARD_W: new[0], CARD_H: new[1]}
        return moved, True

    def hug_crop(self, part: Scene, canvas_id: str,
                 sizes: dict[str, tuple[int, int]]) -> tuple[int, int, int, int] | None:
        """The crop (left, top, right, bottom) that cuts a plugin sprig down to what's in it on this canvas, with
        HUG_PAD round it. None while no size is known or it already fills the canvas."""
        shape = self.shape_for(part, canvas_id)
        canvas = self.canvas(shape.canvas)
        return self._crop_round(self._points_in(shape, sizes), canvas)

    @staticmethod
    def _crop_round(points: list[tuple[float, float]], canvas: Canvas) -> tuple[int, int, int, int] | None:
        """The crop that cuts a canvas down to these points (hug_crop)."""
        if not points or canvas.width <= 0 or canvas.height <= 0:
            return None
        left = max(0, math.floor(min(x for x, _ in points)) - HUG_PAD)
        top = max(0, math.floor(min(y for _, y in points)) - HUG_PAD)
        right = max(0, canvas.width - math.ceil(max(x for x, _ in points)) - HUG_PAD)
        bottom = max(0, canvas.height - math.ceil(max(y for _, y in points)) - HUG_PAD)
        if left + right >= canvas.width - 1 or top + bottom >= canvas.height - 1:
            return None
        return left, top, right, bottom

    @staticmethod
    def _points_in(shape: Scene, sizes: dict[str, tuple[int, int]],
                   hidden: set[str] | frozenset = frozenset()) -> list[tuple[float, float]]:
        """The corners of everything that shows in a sprig's layout."""
        return [p for i in shape.items if i.visible and i.source not in hidden
                and min(sizes.get(i.source) or (0, 0)) > 0 for p in i.box(tuple(sizes[i.source]))]

    def _thing_crop(self, config: SourceConfig, part: Scene, canvas_id: str,
                    sizes: dict[str, tuple[int, int]]) -> tuple[int, int, int, int] | None:
        """hug_crop for a sprig that holds a thing or a group. All zero when its box is the whole canvas: what's in it
        fills it, or sticks out of it (drawn straight onto the bloom, that part would show). None: nothing shows."""
        shape = self.shape_for(part, canvas_id)
        points = self._points_in(shape, sizes, set(config.settings.get("hide") or ()))
        if not points:
            return None
        canvas = self.canvas(shape.canvas)
        if any(x < -1 or y < -1 or x > canvas.width + 1 or y > canvas.height + 1 for x, y in points):
            return 0, 0, 0, 0
        return self._crop_round(points, canvas) or (0, 0, 0, 0)

    def _hug_thing(self, item: SceneItem, crop: tuple[int, int, int, int], inside: Canvas) -> None:
        """Its crop becomes `crop` with nothing moving on the canvas (turned and flipped places too)."""
        old = item.crop
        if not item.bounded:
            ax, ay = align_share(item.align)
            left, top = (2 if item.flip_x else 0), (3 if item.flip_y else 1)
            size = (inside.width, inside.height)
            (w0, h0), pin = item.drawn_size(size), item.pin(size)
            w1, h1 = (inside.width - crop[0] - crop[2]) * item.scale, (inside.height - crop[1] - crop[3]) * item.sy
            dx = (crop[left] - old[left]) * item.scale + (w1 - w0) * ax
            dy = (crop[top] - old[top]) * item.sy + (h1 - h0) * ay
            turn = math.radians(item.rotation)
            item.x = pin[0] + dx * math.cos(turn) - dy * math.sin(turn) - w1 * ax
            item.y = pin[1] + dx * math.sin(turn) + dy * math.cos(turn) - h1 * ay
        item.crop = crop

    def _sprig_follows(self, part: Scene, canvas_id: str) -> bool:
        from sprigcast.core.source import source_class

        items = self.shape_for(part, canvas_id).items
        config = next((c for c in self.sources if len(items) == 1 and c.id == items[0].source), None)
        return config is not None and _box_follows(source_class(config.kind))

    def _inside_sizes(self, shape: Scene, sizes: dict, start: dict, configs: dict) -> tuple[dict, bool] | None:
        """The picture sizes of what's in a sprig, and whether it's a plugin's own (only plugins in it) rather than a
        thing or a group. A plugin that hasn't drawn yet counts at the size it starts at, a sprig in it at its
        canvas's. None while something that shows in it has no size at all."""
        from sprigcast.core.source import source_class

        found: dict[str, tuple[int, int]] = {}
        plugins = True
        for item in shape.items:
            config = configs.get(item.source)
            cls = source_class(config.kind) if config is not None else None
            plugins = plugins and cls is not None and (
                bool(getattr(cls, "own_sprig", None) or getattr(cls, "own_sprig_corner", None))
                or str(getattr(cls, "__module__", "")).startswith("sprigcast_plugin_"))
            size = sizes.get(item.source)
            part = self.part_of(config) if config is not None else None
            if part is not None:
                canvas = self.canvas(self.shape_for(part, shape.canvas).canvas)
                size = (canvas.width, canvas.height)
            if size is None and getattr(cls, "own_sprig", None):
                size = self._card_size(config, cls)[0]
            if size is None:
                size = item.bounds_size if item.bounded else start.get(item.source)
            if size is None:
                if item.visible:
                    return None
                continue
            found[item.source] = (max(0, int(size[0])), max(0, int(size[1])))
        return (found, plugins) if shape.items else None

    def fit_box(self, config: SourceConfig, scene: Scene, sizes: dict[str, tuple[int, int]],
                start: dict[str, tuple[int, int]] | None = None, configs: dict | None = None,
                no_fit: set[tuple[str, str]] | None = None) -> bool:
        """A sprig placed whole (its box is the canvas, what it draws a small part of it) is cropped to what's in it,
        and hugs it from then on (hug_cards). Nothing moves on the canvas. (user 2026-12-28 "the box to resize does
        not match the size of the overlay", "fix all that does the same thing": one added from + Add › Plugin Sprig
        was placed before its card had said its size, so it never got its hug; a Text, a Color or a group never had
        one.) What fills the canvas, one turned, flipped, boxed or cropped by hand stays as it is, and so does a
        group with Live states. Returns whether its place changed."""
        if config.settings.get(HUG) or config.settings.get(HUG_OFF):
            return False
        item = next((i for i in scene.items if i.source == config.id), None)
        part = self.part_of(config)
        if (item is None or part is None or any(item.crop) or item.rotation or item.bounded
                or item.flip_x or item.flip_y):
            return False
        if no_fit is not None:  # the rest asks nothing of this place, only of what's inside: once for each canvas
            if (config.id, scene.canvas) in no_fit:
                return False
            no_fit.add((config.id, scene.canvas))
        shape = self.shape_for(part, scene.canvas)
        known = self._inside_sizes(shape, sizes, start or {}, configs or {c.id: c for c in self.sources})
        if known is None:
            return False
        found, plugins = known
        if not plugins and part.states:
            return False
        crop = self.hug_crop(part, scene.canvas, found) if plugins else self._thing_crop(config, part, scene.canvas, found)
        if crop is None or not any(crop):
            return False
        # a copied bloom shows this same placement: they share the crop, so they all get it (none, if a canvas of
        # another shape shows it too)
        places = [(s, i) for s in self.scenes for i in s.items if i.source == config.id]
        if any(self.shape_for(part, s.canvas) is not shape for s, _i in places):
            return False
        inside = self.canvas(shape.canvas)
        for _scene, placed in places:
            if not any(placed.crop) and not placed.bounded:
                self._hug_thing(placed, crop, inside)
        config.settings = {**config.settings, HUG: list(crop), **({} if plugins else {HUG_THING: True})}
        return True

    def fit_boxes(self, sizes: dict[str, tuple[int, int]], start: dict[str, tuple[int, int]] | None = None) -> bool:
        """fit_box for every placed sprig that has no hug yet: ones already in a garden too."""
        configs = {c.id: c for c in self.sources}
        loose = {c.id for c in self.sources
                 if c.kind == PART_KIND and not c.settings.get(HUG) and not c.settings.get(HUG_OFF)}
        changed = False
        for _ in range(4 if loose else 0):  # a sprig in a sprig first, then the one round it
            fitted = False
            no_fit: set[tuple[str, str]] = set()
            for scene in self.scenes:
                for item in scene.items:
                    if (item.source in loose and not any(item.crop)
                            and self.fit_box(configs[item.source], scene, sizes, start, configs, no_fit)):
                        fitted = True
                        no_fit.clear()  # what's round it may fit now
            changed = changed or fitted
            if not fitted:
                break
        return changed

    def _follow_thing(self, config: SourceConfig, part: Scene, places: list[tuple[Scene, SceneItem]], last: tuple,
                      sizes: dict, nested: dict[str, SourceConfig]) -> bool:
        """hug_cards for a sprig that holds a thing or a group. Nothing moves on the canvas: only its box does."""
        shape = self.shape_for(part, places[0][0].canvas)
        inside = self.canvas(shape.canvas)
        for held in shape.items:
            inner = self.part_of(nested[held.source]) if held.source in nested else None
            if inner is not None:
                canvas = self.canvas(self.shape_for(inner, shape.canvas).canvas)
                sizes = {**sizes, held.source: (canvas.width, canvas.height)}
        crop = self._thing_crop(config, part, places[0][0].canvas, sizes)
        if crop is None or crop == last:
            return False
        room = (max(HUG_SLACK, inside.width // 40), max(HUG_SLACK, inside.height // 40)) * 2
        if any(crop) and all(0 <= new - old <= slack for new, old, slack in zip(crop, last, room)):
            return False  # only a little smaller
        for _scene, item in places:
            self._hug_thing(item, crop, inside)
        config.settings = {k: v for k, v in config.settings.items() if k not in (HUG, HUG_THING)}
        if any(crop):
            config.settings = {**config.settings, HUG: list(crop), HUG_THING: True}
        return True

    def hugging(self, item: SceneItem) -> bool:
        """Whether its crop is only SprigCast's own, hugging a plugin's sprig: it cuts nothing (hug_cards)."""
        config = next((c for c in self.sources if c.id == item.source), None) if any(item.crop) else None
        return config is not None and config.kind == PART_KIND and list(config.settings.get(HUG) or ()) == list(item.crop)

    def uncrop(self, item: SceneItem) -> None:
        """Reset Crop. A plugin's sprig goes back to hugging what's in it (fit_boxes), its card where it was."""
        if self.hugging(item):
            return  # nothing cut to bring back
        config = next((c for c in self.sources if c.id == item.source), None)
        if config is not None and HUG_OFF in config.settings:
            config.settings = {k: v for k, v in config.settings.items() if k != HUG_OFF}
        part = self.part_of(config) if config is not None else None
        scene = next((s for s in self.scenes if any(i is item for i in s.items)), None)
        if part is not None and scene is not None:
            self._hug_thing(item, (0, 0, 0, 0), self.canvas(self.shape_for(part, scene.canvas).canvas))
        item.crop = (0, 0, 0, 0)

    def hug_cards(self, sizes: dict[str, tuple[int, int]]) -> bool:
        """A plugin sprig cropped to its card (own_sprig) keeps hugging it as the card grows, shrinks or moves in
        its sprig: the crop follows and the card stays put on the canvas. Once the user crops it by hand (its
        crop isn't the one SprigCast set) it's theirs and stops following. Returns whether a place changed."""
        changed = False
        scenes_by_id = {s.id: s for s in self.scenes}
        nested = {c.id: c for c in self.sources if c.kind == PART_KIND}
        placed: dict[str, list[tuple[Scene, SceneItem]]] = {}
        for scene in self.scenes:
            for item in scene.items:
                if item.source in nested:
                    placed.setdefault(item.source, []).append((scene, item))
        for config in self.sources:
            last = config.settings.get(HUG) if config.kind == PART_KIND else None
            part = scenes_by_id.get(config.settings.get("scene", "")) if last else None
            if part is None:
                continue
            last = tuple(int(v) for v in last)
            if config.settings.get(HUG_THING):
                places = [(s, i) for s, i in placed.get(config.id, ()) if tuple(i.crop) == last]
                if places:
                    changed = self._follow_thing(config, part, places, last, sizes, nested) or changed
                    continue
            for scene in self.scenes:
                for item in scene.items:
                    if item.source != config.id:
                        continue
                    if tuple(item.crop) != last:  # cropped by hand: leave it be from now on
                        config.settings = {k: v for k, v in config.settings.items() if k not in (HUG, HUG_THING)}
                        if not any(item.crop):
                            config.settings[HUG_OFF] = True  # uncropped: fit_boxes leaves it whole too
                        break
                    crop = self.hug_crop(part, scene.canvas, sizes)
                    if crop is None or crop == last or item.rotation or item.bounded:
                        continue
                    canvas, inside = self.canvas(scene.canvas), self.canvas(self.shape_for(part, scene.canvas).canvas)
                    lens = [(n - lo[i] - lo[i + 2], n - crop[i] - crop[i + 2])
                            for i, n, lo in ((0, inside.width, last), (1, inside.height, last))]
                    if self._sprig_follows(part, scene.canvas) and any(abs(a - b) > 1 for a, b in lens):
                        (old_w, new_w), (old_h, new_h) = lens
                        tall = item.sy
                        if abs(new_w / max(1, new_h) - old_w / max(1, old_h)) > 0.01:
                            item.scale_y = None  # stretched for the last one's shape
                        item.x = self._held_at((scene.id, item.source, "x"), item.x, old_w * item.scale,
                                               new_w * item.scale, canvas.width)
                        item.y = self._held_at((scene.id, item.source, "y"), item.y, old_h * tall, new_h * item.sy,
                                               canvas.height)
                        item.crop = crop
                        config.settings = {**config.settings, HUG: list(crop)}
                        changed = True
                        continue
                    item.x = _hugged_edge(item.x, item.scale, canvas.width, inside.width, last[0], last[2], crop[0],
                                          crop[2])
                    item.y = _hugged_edge(item.y, item.sy, canvas.height, inside.height, last[1], last[3], crop[1],
                                          crop[3])
                    item.crop = crop
                    config.settings = {**config.settings, HUG: list(crop)}
                    changed = True
                else:
                    continue
                break
        return changed

    def fit_tickers(self) -> bool:
        """A chat leaf in the Bottom Ticker look always runs the full width of what shows of its canvas and stays
        one slim line (user 2026-12-08: "always fill the width of the canvas its added to while keeping the slim
        look"): its picture is drawn as wide as the widest canvas it's on, so there it sits 1:1 (scaling a narrow
        ticker up to the width made it tall). A place keeps its bottom edge when it sits in the lower half of the
        canvas, else its top, and the bar's flat side follows (ticker_edge: top or bottom, by where most of its places
        sit). Turned or boxed (bounds) places are left as set. Returns whether anything changed."""
        changed = False
        shown: dict[str, dict] = {}  # canvas id: shown_all, walked once (nothing below moves a sprig)
        # only the way to the layouts a ticker is in (asked every second: a garden of 86 blooms was walked whole)
        tickers = {c.id for c in self.sources if c.kind == "chat" and c.settings.get("chat_look") == "ticker"}
        layouts = {s.id for s in self.scenes if s.kind == "part" and any(i.source in tickers for i in s.items)
                   } if tickers else set()
        for config in self.sources:
            if config.kind != "chat" or config.settings.get("chat_look") != "ticker":
                continue
            places = [(scene, item) for scene in self.scenes for item in scene.items
                      if item.source == config.id and not item.rotation and not item.bounded]
            if not places:
                continue
            for scene, _item in places:
                if scene.kind == "part" and scene.canvas not in shown:
                    shown[scene.canvas] = self.shown_all(scene.canvas, layouts)
            regions = [self.view_region(scene, shown.get(scene.canvas)) for scene, _item in places]
            wide = max(120, round(max(r[5] for r in regions)))
            if int(config.settings.get("width", 0) or 0) != wide:
                config.settings = {**config.settings, "width": wide}
                changed = True
            tall = max(24, int(config.settings.get("height", 64) or 64))
            ups = 0  # places in the top half of what shows (user 2026-12-08: a top version that flips its box)
            for (_scene, item), (k, vx, vy, left, top, width, height) in zip(places, regions):
                cl, ct, cr, cb = item.crop
                shown_w, shown_h = max(1, wide - cl - cr), max(1, tall - ct - cb)
                scale = width / shown_w / k
                x = (left - vx) / k
                old_h = shown_h * item.sy
                middle = ((top - vy) + height / 2) / k
                low = item.y + old_h / 2 > middle
                ups += not low
                y = item.y + old_h - shown_h * scale if low else item.y
                if (abs(item.scale - scale) > 1e-6 or item.scale_y is not None or abs(item.x - x) > 0.01
                        or abs(item.y - y) > 0.01):
                    item.scale, item.scale_y, item.x, item.y = scale, None, x, y
                    changed = True
            edge = "top" if ups * 2 > len(places) else "bottom"  # where most of its places sit
            if config.settings.get("ticker_edge", "bottom") != edge:
                config.settings = {**config.settings, "ticker_edge": edge}
                changed = True
        return changed

    def _mark_card_box(self, source_id: str, size: tuple[int, int]) -> None:
        """A clock card placed now is laid out for its own_sprig width (see keep_cards_put)."""
        from sprigcast.core.source import source_class

        config = next((s for s in self.sources if s.id == source_id), None)
        cls = source_class(config.kind) if config is not None else None
        if config is not None and _keeps_card_put(cls) and CARD_W not in config.settings:
            config.settings = {**config.settings, CARD_W: float(size[0])}

    def keep_cards_put(self, sizes: dict[str, tuple[int, int]]) -> tuple[bool, list[SourceConfig]]:
        """Clock cards (Countdown, Stream timer, Local time: a class with card_box) have a box as wide as the card,
        which changes with their settings. When one's width isn't the one its places were laid out for, move each
        place so the card stays put: one on the left of its canvas keeps its left edge, one on the right its right
        edge, one in the middle its centre. A card from before its box hugged it was laid out for the old box
        (card_box: (width, the side the card sat on in it)). Returns (whether a place moved: save the garden, the
        sources whose settings changed: if only those, the light way will do)."""
        from sprigcast.core.source import source_class

        moved, touched = False, []
        canvases = {c.id: c for c in self.canvases}
        for config in self.sources:
            cls = source_class(config.kind)
            box = getattr(cls, "card_box", None)
            size = sizes.get(config.id)
            if _box_follows(cls) and size and min(size) > 0:
                its_moved, its_touched = self._follow_box(config, size)
                moved = moved or its_moved
                if its_touched:
                    touched.append(config)
                continue
            if not _keeps_card_put(cls) or not size or size[0] <= 0:
                continue
            new_w = float(size[0])
            laid = config.settings.get(CARD_W)
            if box is None and laid is None:  # a card placed before its places followed its width: noted only
                box = (new_w, None)  # (one set on the right by hand would have moved by its growth since)
            try:
                laid_w, side = (float(laid), None) if laid is not None else (float(box[0]), box[1])
            except (TypeError, ValueError):
                laid_w, side = new_w, None
            if abs(new_w - laid_w) >= 0.5:
                if laid is not None:  # (Dew 2026-12-08: card size changes weren't in the log)
                    log.info("card size: %s %s is %.0f wide (was %.0f)", config.kind, config.id, new_w, laid_w)
                pushed = dict(config.settings.get(CARD_PUSHED) or {}) if box is None else {}
                for scene in self.scenes:
                    canvas = canvases.get(scene.canvas)
                    nth = -1
                    for item in scene.items:
                        if item.source != config.id:
                            continue
                        nth += 1
                        if item.bounded or canvas is None:
                            continue
                        grow = (new_w - laid_w) * item.scale
                        where = side
                        if where is None:
                            middle = item.x + laid_w * item.scale / 2
                            where = "left" if middle < canvas.width / 3 else "right" if middle > canvas.width * 2 / 3 \
                                else "center"
                        shift = grow if where == "right" else grow / 2 if where == "center" else 0.0
                        if box is None:
                            # a card in a corner sprig (no card_box) moves only when its new width would take it
                            # past the canvas's right edge: showing T Plugins re-measured Chat Word Counter and moved
                            # a saved card from x 320 to 198 (Maple, build 16)
                            over = item.x + new_w * item.scale - canvas.width
                            shift = max(shift, over) if over > 0.5 else 0.0
                            shift = min(shift, max(0.0, item.x))  # never past its left edge
                            # and a card pushed in that way goes back as it shrinks, never further than it was
                            # pushed nor past the right edge (Dew, 0.7 build 3: Ad Break's Ads Playing grew it from
                            # 560 to 638, x 1402 -> 1336, and it stayed at 1336 once it shrank again)
                            # (only while it's still where the push left it: one moved by hand since stays put)
                            key = f"{scene.id}:{nth}"
                            try:
                                owed, at = (float(v) for v in pushed.get(key, (0.0, item.x)))
                            except (TypeError, ValueError):
                                owed, at = 0.0, item.x
                            if abs(at - item.x) > 0.5:
                                owed = 0.0
                            pushed.pop(key, None)
                            if shift > 0:
                                pushed[key] = [owed + shift, item.x - shift]
                            elif owed > 0.5:
                                back = 0.0
                                if grow < 0:
                                    room = canvas.width - (item.x + new_w * item.scale)
                                    back = min(owed, -grow, max(0.0, room))
                                if back > 0.5:
                                    shift = -back
                                if owed - max(back, 0.0) > 0.5:
                                    pushed[key] = [owed - max(back, 0.0), item.x + max(back, 0.0)]
                        if shift:
                            item.x -= shift
                            moved = True
            if laid is None or abs(new_w - laid_w) >= 0.5:
                config.settings = {**config.settings, CARD_W: new_w}
                if box is None and abs(new_w - laid_w) >= 0.5:
                    if pushed:
                        config.settings[CARD_PUSHED] = pushed
                    else:
                        config.settings.pop(CARD_PUSHED, None)
                touched.append(config)
        return moved, touched

    def fit_places(self, source_id: str, size: tuple[int, int], fill: bool = False) -> bool:
        """A source whose shape changes by itself (a phone turned between portrait and landscape, or its black
        edges trimmed: sources/android_screen.py, app/phone_camera.py): each of its places becomes a box the
        size of its canvas that fits the picture in it, centered (user 2026-11-26: "fits centered vertical and
        fits centered horizontal" with no resizing after each turn). The engine fits each picture as it comes,
        so the first picture after a turn is already in place: refitting from the window after the engine said
        the new size drew a frame or two at the old size first ("could be a bit smoother"). With `fill`, a
        picture the canvas's shape fills it, its excess sides cropped (user 2026-11-26: a 19.5:9 phone left gaps
        top and bottom on a 16:9 canvas), and one turned the other way still fits. Returns whether a place
        changed."""
        if min(size) <= 0:
            return False
        canvases = {c.id: c for c in self.canvases}
        changed = False
        for scene in self.scenes:
            canvas = canvases.get(scene.canvas)
            if canvas is None or canvas.width <= 0 or canvas.height <= 0:
                continue
            for item in scene.items:
                if item.source != source_id:
                    continue
                want = dict(x=0.0, y=0.0, scale=1.0, scale_y=None, crop=(0, 0, 0, 0), bounds="fill_same" if fill else "fit",
                            bounds_size=(float(canvas.width), float(canvas.height)), bounds_align="center")
                if any(getattr(item, k) != v for k, v in want.items()):
                    for k, v in want.items():
                        setattr(item, k, v)
                    changed = True
        return changed

    def overlay_boxes(self, scene: Scene, canvas_id: str) -> list[tuple[float, float, float, float]]:
        """Where the plugin sprigs on top of this bloom (a clock, now playing: a sprig holding one smaller
        thing) sit on its canvas, as (left, top, right, bottom). What fills the canvas doesn't count: the
        bloom's own sprig, a camera, Snap. Used to start a new one in a free spot."""
        from sprigcast.core.source import source_class  # plugin kinds register at run time

        canvas = self.canvas(canvas_id)
        configs = {s.id: s for s in self.sources}
        boxes = []
        for placed in scene.items:
            config = configs.get(placed.source)
            part = self.part_of(config) if config is not None else None
            if part is None:
                continue
            shape = self.shape_for(part, canvas_id)
            if len(shape.items) != 1:
                continue
            inner = shape.items[0]
            inner_config = configs.get(inner.source)
            cls = source_class(inner_config.kind) if inner_config is not None else None
            size = getattr(cls, "own_sprig", None)
            if not size:
                continue
            w, h = inner.drawn_size(tuple(size))
            if w * h >= 0.6 * canvas.width * canvas.height:
                continue
            k = placed.scale  # the placement is normally 1:1 at 0, 0 (cropped to hug its card: hug_cards)
            left, top = placed.x + (inner.x - placed.crop[0]) * k, placed.y + (inner.y - placed.crop[1]) * placed.sy
            boxes.append((left, top, left + w * k, top + h * placed.sy))
        return boxes

    def shown_view(self, layout: Scene) -> tuple[float, float, float]:
        return self._shown(layout)[:3]

    def _shown(self, layout: Scene) -> tuple[float, float, float, tuple[float, float, float, float] | None]:
        """How a sprig's layout shows on its canvas: (k, x, y), its point (u, v) lands at (x + k u, y + k v).
        Taken from the bloom on air (else the bloom showing it biggest), through every sprig it sits in; a
        bloom, or a sprig no bloom shows, is (1, 0, 0). Used so a plugin added to a sprig shown at a third of
        the size starts big enough to read where it shows (PC test 2026-11-17: "miniscule"). With the canvas box
        (left, top, right, bottom) its place shows it in, or None."""
        if layout.kind != "part":
            return 1.0, 0.0, 0.0, None
        return self.shown_all(layout.canvas).get(layout.id, (1.0, 0.0, 0.0, None))

    def shown_all(self, canvas_id: str, only: set[str] | None = None) -> dict[str, tuple[float, float, float, tuple | None]]:
        """_shown for every sprig layout on a canvas, from one walk of its blooms (Dew, build 6: Bottom Ticker
        fitting walked the whole garden again for each of a ticker's places, and part_of and shape_for searched it
        again for each placed sprig, so it held the window 2.2 s in a big garden). Layouts no bloom shows are left
        out. Make it again after anything moves. only: the layouts asked about; what doesn't lead to one of them isn't
        walked, and may be missing from the answer."""
        configs, by_scene = self._by_id()
        canvases = {c.id: (c.width, c.height) for c in self.canvases}
        shapes_of: dict[str, dict[str, Scene]] = {}
        for scene in reversed(self.scenes):  # (the first of each, as shape_for finds it)
            if scene.shape_of is not None:
                shapes_of.setdefault(scene.shape_of, {})[scene.canvas] = scene
        on_air = self.active_scenes.get(canvas_id)
        found: dict[str, list[tuple]] = {}  # layout id: its views, in the order the walks find them
        aired: dict[str, tuple] = {}  # layout id: its first view in the bloom on air

        def part_of(config: SourceConfig) -> Scene | None:
            if config.kind != PART_KIND:
                return None
            part = by_scene.get(config.settings.get("scene"))
            return part if part is not None and part.kind == "part" and part.shape_of is None else None

        def shape_in(part: Scene, canvas: str) -> Scene:
            return part if part.canvas == canvas else shapes_of.get(part.id, {}).get(canvas, part)

        leads: dict[str, bool] = {}  # layout id: whether one of `only` is it or somewhere in it

        def leads_there(layout: Scene) -> bool:
            if layout.id not in leads:
                leads[layout.id] = True  # (a sprig that holds itself: walked, as it always was)
                leads[layout.id] = layout.id in only or any(
                    (part := part_of(configs[i.source]) if i.source in configs else None) is not None
                    and leads_there(shape_in(part, layout.canvas)) for i in layout.items)
            return leads[layout.id]

        def walk(scene: Scene, k: float, x: float, y: float, path: tuple[str, ...], clip, live: bool) -> None:
            for placed in scene.items:
                config = configs.get(placed.source)
                part = part_of(config) if config is not None else None
                if part is None or part.id in path or len(path) >= 16:
                    continue
                shape = shape_in(part, scene.canvas)
                if only is not None and not leads_there(shape):
                    continue
                size = canvases.get(shape.canvas)
                if not size:
                    continue
                left, top, _, _ = placed.picture_rect(size)
                sx, sy = placed.picture_scale(size)
                view = (k * abs(sx), x + k * (placed.x + left - sx * placed.crop[0]),
                        y + k * (placed.y + top - sy * placed.crop[1]))
                # what of it shows: its box (crop and all) on the canvas, inside the boxes it sits in (placement
                # pass 2026-12-16: a sprig cropped to a corner counted as showing all of its canvas)
                corners = placed.box(size)
                if any(placed.crop) and list(placed.crop) == list(config.settings.get(HUG) or ()):
                    # only its hug: it cuts nothing, and follows what's in it. Inside, all of its canvas can be used
                    whole = placed.model_copy()
                    self._hug_thing(whole, (0, 0, 0, 0), Canvas(id="", width=size[0], height=size[1]))
                    corners = whole.box(size)
                if corners:
                    xs, ys = [x + k * p[0] for p in corners], [y + k * p[1] for p in corners]
                    here = (min(xs), min(ys), max(xs), max(ys))
                    if clip is not None:
                        here = (max(here[0], clip[0]), max(here[1], clip[1]), min(here[2], clip[2]),
                                min(here[3], clip[3]))
                else:
                    here = clip
                found.setdefault(shape.id, []).append((*view, here))
                if live:
                    aired.setdefault(shape.id, (*view, here))
                walk(shape, *view, (*path, part.id), here, live)

        for bloom in self.scenes:
            if bloom.kind == "show" and bloom.canvas == canvas_id:
                walk(bloom, 1.0, 0.0, 0.0, (bloom.id,), None, bloom.id == on_air)
        walk = leads_there = None  # noqa: F811 (they call themselves: kept, they hold this whole garden until a cleanup)
        return {lid: aired.get(lid) or max(views, key=lambda v: v[0]) for lid, views in found.items()}

    def view_region(self, layout: Scene, shown: dict | None = None) -> tuple[float, float, float, float, float, float,
                                                                           float]:
        """Where a layout shows on its canvas: (k, x, y) from shown_view, and the part of the canvas it covers
        (left, top, width, height), in canvas pixels. shown: shown_all for its canvas, when asking about many."""
        canvas = self.canvas(layout.canvas)
        if shown is not None and layout.kind == "part":
            k, x, y, clip = shown.get(layout.id, (1.0, 0.0, 0.0, None))
        else:
            k, x, y, clip = self._shown(layout)
        left, top = max(0.0, x), max(0.0, y)
        right, bottom = min(float(canvas.width), x + k * canvas.width), min(float(canvas.height), y + k * canvas.height)
        if clip is not None:  # only what its place (and crop) shows
            left, top, right, bottom = max(left, clip[0]), max(top, clip[1]), min(right, clip[2]), min(bottom, clip[3])
        if right - left < 1 or bottom - top < 1:  # shown off the canvas: as if it filled it
            return 1.0, 0.0, 0.0, 0.0, 0.0, float(canvas.width), float(canvas.height)
        return k, x, y, left, top, right - left, bottom - top

    def readable_place(self, size: tuple[int, int], corner: str | None, height_share: float | None,
                       band_share: float | None, layout: Scene, source_id: str,
                       taken: list[tuple[float, float, float, float]] | None = None) -> SceneItem:
        """A plugin's starting place in this layout (see _free_spot): its size and corner as on the canvas, then
        turned into the layout's own units, so in a sprig shown small it still starts readable where it
        shows, inside the part of the canvas the sprig covers. taken: boxes in the layout's units."""
        canvas = self.canvas(layout.canvas)
        k, vx, vy, left, top, width, height = self.view_region(layout)
        whole = k == 1.0 and vx == 0.0 and vy == 0.0
        to_canvas = [(vx + k * b[0], vy + k * b[1], vx + k * b[2], vy + k * b[3]) for b in (taken or [])]
        if whole:
            room, short = canvas, None
        else:  # the part of the canvas the sprig covers, with sizes still taken from the whole canvas
            room, short = Canvas(id=canvas.id, width=max(1, round(width)), height=max(1, round(height))), \
                min(canvas.width, canvas.height)
            to_canvas = [(b[0] - left, b[1] - top, b[2] - left, b[3] - top) for b in to_canvas]
        if corner:
            spot = _free_spot(room, size, corner, height_share, band_share, to_canvas, source_id, short)
        else:  # an overlay (Snap): fills what shows
            scale = min(room.width / size[0], room.height / size[1])
            spot = SceneItem(source=source_id, scale=scale, x=(room.width - size[0] * scale) / 2,
                             y=(room.height - size[1] * scale) / 2)
        if whole:
            return spot
        gx, gy = left + spot.x, top + spot.y  # on the canvas, then in the sprig's own units
        return SceneItem(source=source_id, scale=spot.scale / k, x=(gx - vx) / k, y=(gy - vy) / k, crop=spot.crop)

    def starting_place(self, item: SceneItem, kind: str, layout: Scene) -> None:
        """Give an item that's about to go into this layout the place and size the + menu gives it, for things
        added another way (the Control API's item.add, OBS's CreateInput and CreateSceneItem): a plugin's card
        starts readable in a free corner (see _free_spot), a band along the bottom, an overlay like Snap fills
        the canvas, and text is the same share of the canvas at 720p, 1080p or 4K, a little in from the corner. Anything else keeps its
        place (0, 0, as big as the source), as in OBS."""
        from sprigcast.core.source import source_class  # plugin kinds register at run time

        cls = source_class(kind)
        if cls is None:
            return
        canvas = self.canvas(layout.canvas)
        size = getattr(cls, "own_sprig", None)
        corner = getattr(cls, "own_sprig_corner", None)
        if size:
            self._mark_card_box(item.source, tuple(size))
            taken = self.overlay_boxes(layout, layout.canvas) + self.plugin_boxes(layout) if corner else []
            spot = self.readable_place(tuple(size), corner, getattr(cls, "own_sprig_height", None),
                                       getattr(cls, "own_sprig_band", None), layout, item.source, taken)
            item.x, item.y, item.scale, item.scale_y, item.crop = spot.x, spot.y, spot.scale, None, spot.crop
        elif kind == "chat":  # (Maple, build 16: item.add chat sat at 0, 0) in the corner + Add gives it
            k, vx, vy, left, top, width, height = self.view_region(layout)
            k = max(k, 0.01)
            tall = canvas.height > canvas.width
            self._chat_start_size(item.source, canvas)
            item.x = round((left + width * (0.1 if tall else 0.72) - vx) / k, 2)
            item.y = round((top + height * (0.55 if tall else 0.3) - vy) / k, 2)
        elif getattr(cls, "sharp", False):  # text: the same share of the canvas, however big the sprig shows
            k, vx, vy, left, top, width, height = self.view_region(layout)
            k = max(k, 0.01)
            item.scale, item.scale_y = min(canvas.width, canvas.height) / 1080 / k, None
            # a little in from the corner, as from the + menu (Maple, build 15: item.add text sat at 0, 0), and
            # below TikTok's tabs on a tall canvas
            down = max(height * 0.05, canvas.height * PORTRAIT_TOP - top) if canvas.height > canvas.width \
                else height * 0.05
            item.x, item.y = round((left + width * 0.05 - vx) / k, 2), round((top + down - vy) / k, 2)
        else:  # (user 2026-12-22) everything at its own size, shrunk only to fit, as from the + menu
            config = next((s for s in self.sources if s.id == item.source), None)
            settings = config.settings if config is not None else {}
            size = _settings_size(kind, settings)
            how = start_how(kind, settings)
            if size and how:
                self.fit_start(item, layout, size, None if how == "own" else 1.0)
            elif size:  # anything else keeps OBS's place unless it's bigger than the canvas: then it fits
                _k, _vx, _vy, _left, _top, width, height = self.view_region(layout)
                if size[0] > width + 0.5 or size[1] > height + 0.5:
                    self.fit_start(item, layout, size, None)

    def _chat_start_size(self, source_id: str, canvas: Canvas) -> None:
        """A chat added another way than + Add (the Control API's item.add) gets the box + Add gives it for its
        canvas's shape: a wide, short strip with bigger words on a tall canvas, a tall column on a wide one. Only
        while it still has the chat's own start size and isn't placed anywhere yet: one source has one box, so the
        first canvas it goes on decides (Maple, build 18: API chat on Vertical stayed 480 x 640, not a strip)."""
        config = next((s for s in self.sources if s.id == source_id), None)
        if config is None or any(i.source == source_id for sc in self.scenes for i in sc.items):
            return
        if (int(config.settings.get("width", 480) or 480), int(config.settings.get("height", 640) or 640)) != (480, 640):
            return  # sized by whoever added it
        if canvas.height > canvas.width:  # (as MainWindow._add_chat)
            box = dict(width=round(canvas.width * 0.8), height=round(canvas.height * 0.3), size=round(canvas.width / 27))
        else:
            box = dict(width=round(canvas.width * 0.25), height=round(canvas.height * 0.6), size=round(canvas.height / 40))
        if "size" in config.settings and int(config.settings.get("size") or 26) != 26:
            box.pop("size")  # words sized by whoever added it
        config.settings = {**config.settings, **box}

    def fit_start(self, item: SceneItem, layout: Scene, size: tuple[float, float], share: float | None) -> None:
        """Size and centre a new item in what its layout covers of the canvas: share of it (1.0 fills it, shape
        kept; a wide picture on a tall canvas is as wide as it, never past it), or with share None its own size,
        shrunk only to fit."""
        k, vx, vy, left, top, width, height = self.view_region(layout)
        w, h = size
        if not w or not h:
            return
        if share is None:
            fit = min(1.0, width / w, height / h)
        else:
            share = 1.0 if (w > h) != (width > height) else share
            fit = min(width * share / w, height * share / h)
        item.scale, item.scale_y, item.rotation = fit / k, None, 0.0
        item.x = round((left + (width - w * fit) / 2 - vx) / k, 2)
        item.y = round((top + (height - h * fit) / 2 - vy) / k, 2)

    def plugin_boxes(self, layout: Scene) -> list[tuple[float, float, float, float]]:
        """Where the plugin cards placed straight in this layout (not in a sprig of their own) sit, as (left,
        top, right, bottom): what starting_place keeps clear of. Overlays that fill the canvas don't count."""
        from sprigcast.core.source import source_class

        canvas = self.canvas(layout.canvas)
        configs = {s.id: s for s in self.sources}
        boxes = []
        for placed in layout.items:
            config = configs.get(placed.source)
            cls = source_class(config.kind) if config is not None else None
            size = getattr(cls, "own_sprig", None)
            if not size or not getattr(cls, "own_sprig_corner", None):
                continue
            w, h = placed.drawn_size(tuple(size))
            if w * h >= 0.6 * canvas.width * canvas.height:
                continue
            boxes.append((placed.x, placed.y, placed.x + w, placed.y + h))
        return boxes

    def new_bloom(self, name: str, canvas_ids: list[str]) -> Scene:
        """A new empty bloom (what the API's bloom.new and OBS's CreateScene make): one bloom per canvas, switching
        together, holding one sprig named after it placed full canvas, so things added to the bloom go in its
        sprig as they do in Build. Returns the bloom on the first canvas."""
        first: Scene | None = None
        for canvas_id in canvas_ids:
            bloom = Scene(id=self.new_id("scene"), name=name, canvas=canvas_id,
                          linked_to=first.id if first is not None else None)
            self.scenes.append(bloom)
            self.active_scenes.setdefault(canvas_id, bloom.id)
            first = first or bloom
        assert first is not None
        self.give_sprig(first)
        return first

    def give_sprig(self, bloom: Scene) -> Scene:
        """The sprig a bloom shows; an empty bloom (and its twins) gets one named after it first, with a layout
        per canvas, placed full canvas."""
        found = self.bloom_sprig(bloom)
        if found is not None:
            return found
        return self._new_bloom_sprig(bloom)

    def sprig_for_leaf(self, bloom: Scene) -> Scene:
        """The sprig a leaf an app adds to a bloom goes in, as Build's + does (leaf_sprig): the one named after it,
        else its top one that is neither a plugin's sprig nor a group hugging its things; else a new one named after
        the bloom, under the others, full canvas. give_sprig took the top sprig, so a video added to a bloom went in
        a chat group and was squeezed to its thin strip (Dew, build 13)."""
        found = self.leaf_sprig(bloom)
        if found is not None and (found.name == bloom.name or not self._hugged_in(bloom, found)):
            return found
        return self._new_bloom_sprig(bloom, under=True)

    def _hugged_in(self, bloom: Scene, part: Scene) -> bool:
        """The bloom places this sprig cropped to what it holds (a group, a card): not the whole canvas."""
        for item in bloom.items:
            config = next((c for c in self.sources if c.id == item.source), None)
            if config is not None and config.kind == PART_KIND and config.settings.get("scene") in {
                    s.id for s in self.shapes(part)}:
                return bool(config.settings.get(HUG) or config.settings.get(HUG_THING) or any(item.crop))
        return False

    def _new_bloom_sprig(self, bloom: Scene, under: bool = False) -> Scene:
        family = self.linked_with(bloom.id)
        taken = {p.name for p in self.parts()}
        name, n = bloom.name, 2
        while name in taken:
            name, n = f"{bloom.name} {n}", n + 1
        folder = next((f for f in self.part_folders() if f.name == NESTED_FOLDER), None)
        part = Scene(id=self.new_id("part"), name=name, canvas=family[0].canvas, kind="part",
                     folder=folder.id if folder is not None else None)
        self.scenes.append(part)
        for member in family:
            if member.canvas != part.canvas and not any(sh.canvas == member.canvas for sh in self.shapes(part)):
                self.scenes.append(Scene(id=self.new_id(f"{part.id}-{member.canvas}"), name=name,
                                         canvas=member.canvas, kind="part", shape_of=part.id))
            placement = SourceConfig(id=self.new_id("part-src"), kind=PART_KIND, name=name, settings={"scene": part.id})
            self.sources.append(placement)
            if under:  # under the sprigs already there (last is on top), so it doesn't cover their cards
                member.items.insert(0, SceneItem(source=placement.id))
            else:
                member.items.append(SceneItem(source=placement.id))
        return part

    def remove_bloom(self, bloom: Scene) -> list[str]:
        """Remove a bloom and its twins on other canvases. Its sprigs follow drop_unused_part's one rule (Dew,
        overnight 01-02, G24): one no other bloom holds goes, unless it's filed in a folder, has Live states or the
        garden names it elsewhere; sources stay while anything else uses them. Returns the names of the sprigs gone."""
        blooms = self.linked_with(bloom.id)
        gone = {b.id for b in blooms}
        sprigs = [p for p in (self.part_of(self.source(i.source)) for b in blooms for i in b.items
                              if any(c.id == i.source for c in self.sources)) if p is not None]
        self.scenes = [s for s in self.scenes if s.id not in gone]
        for other in self.scenes:
            if other.linked_to in gone:
                other.linked_to = None
        for canvas_id, scene_id in list(self.active_scenes.items()):
            if scene_id in gone:
                rest = self.scenes_for(canvas_id)
                if rest:
                    self.active_scenes[canvas_id] = rest[0].id
                else:
                    self.active_scenes.pop(canvas_id)
        for b in blooms:
            for item in b.items:
                self.remove_source_if_unused(item.source)
        gone: list[str] = []
        for sprig in {p.id: p for p in sprigs}.values():
            if any(s.id == sprig.id for s in self.scenes):  # not already gone inside another
                gone += self.drop_unused_part(sprig.id)
        return gone

    def remove_shape(self, shape: Scene) -> None:
        """Drop a part's extra layout; shows on that canvas go back to its main layout, refitted."""
        if shape.shape_of is None:
            return
        part = self.main_part(shape)
        self.scenes = [s for s in self.scenes if s.id != shape.id]
        configs = list(self.sources)
        for item in shape.items:
            self.remove_source_if_unused(item.source)
        self._drop_unplaced_leaders(configs)
        main = self.canvas(part.canvas)
        here = self.canvas(shape.canvas)
        self._refit_placements(part, shape.canvas, (here.width, here.height), (main.width, main.height))

    def split_shape(self, shape: Scene) -> Scene | None:
        """(user 2026-12-09) Make a sprig's layout for another canvas a sprig of its own, named "X (Vertical)"
        (never twice). Blooms and sprigs on that canvas that placed the sprig now place the new one, at the same
        spot; the other canvas keeps the main layout. Returns the new sprig (None when `shape` isn't a shape)."""
        if shape.kind != "part" or shape.shape_of is None:
            return None
        part = self.main_part(shape)
        if part is shape:
            return None
        word = shape.canvas.replace("_", " ").title()
        name = shape.name if shape.name.endswith(f" ({word})") else f"{shape.name} ({word})"
        shape.shape_of, shape.name, shape.folder, shape.state, shape.states = None, name, part.folder, None, []
        sources = {s.id: s for s in self.sources}
        here_by: dict[str, bool] = {}  # placement source id -> also placed on another canvas
        for scene in self.scenes:
            for item in scene.items:
                placement = sources.get(item.source)
                if placement is not None and self.part_of(placement) is part:
                    here_by[item.source] = here_by.get(item.source, False) or scene.canvas != shape.canvas
        for scene in self.scenes:
            if scene.canvas != shape.canvas or scene is shape:
                continue
            for item in scene.items:
                if item.source not in here_by:
                    continue
                placement = sources[item.source]
                if here_by[item.source]:  # one placement shown on both canvases: this canvas gets its own copy
                    placement = placement.model_copy(deep=True, update={"id": self.new_id("part-src")})
                    self.sources.append(placement)
                    sources[placement.id] = placement
                    item.source = placement.id
                placement.settings = {**placement.settings, "scene": shape.id}
                placement.name = name
        return shape

    def resize_canvas(self, canvas_id: str, width: int, height: int) -> None:
        """Give a canvas a new size, with everything laid out on it scaled to match.

        Items keep their place and size relative to the canvas (a picture that filled 1920x1080 fills 1280x720);
        a canvas of another shape gets the old layout fitted into it, centred. A sprig's picture follows its
        canvas, so a placement of a sprig laid out on this canvas keeps its scale here and grows elsewhere.
        Without this, a smaller canvas cut off whatever sat past its new edge (tester PC, 2026-11-22).
        """
        canvas = self.canvas(canvas_id)
        old_w, old_h = canvas.width, canvas.height
        canvas.width, canvas.height = width, height
        if (old_w, old_h) == (width, height) or old_w <= 0 or old_h <= 0 or width <= 0 or height <= 0:
            return
        f = min(width / old_w, height / old_h)
        ox, oy = (width - old_w * f) / 2, (height - old_h * f) / 2
        sources = {s.id: s for s in self.sources}
        for scene in self.scenes:
            here = scene.canvas == canvas_id
            for item in scene.items:
                source = sources.get(item.source)
                part = self.part_of(source) if source is not None else None
                shrinks = part is not None and self.shape_for(part, scene.canvas).canvas == canvas_id
                if shrinks:  # crop is in the sprig's own pixels, which scaled too
                    hugs = any(item.crop) and list(item.crop) == list(source.settings.get(HUG) or ())
                    item.crop = tuple(round(c * f) for c in item.crop)  # type: ignore[assignment]
                    if hugs:  # still SprigCast's crop, not one cut by hand: it keeps following the card
                        source.settings = {**source.settings, HUG: list(item.crop)}
                if here:
                    item.x, item.y = item.x * f + ox, item.y * f + oy
                    item.bounds_size = (item.bounds_size[0] * f, item.bounds_size[1] * f)
                    if not shrinks:
                        item.scale *= f
                        item.scale_y = None if item.scale_y is None else item.scale_y * f
                elif shrinks and not item.bounded:
                    item.scale /= f
                    item.scale_y = None if item.scale_y is None else item.scale_y / f

    def _refit_placements(self, part: Scene, canvas_id: str, old: tuple[int, int], new: tuple[int, int]) -> None:
        """Placements of `part` on a canvas switch from a layout of size `old` to one of size `new`.

        Each keeps its centre and its size relative to "fit to canvas", so a part that filled the
        canvas still fills it.
        """
        canvas = self.canvas(canvas_id)
        fit_old = min(canvas.width / old[0], canvas.height / old[1])
        fit_new = min(canvas.width / new[0], canvas.height / new[1])
        placements = {s.id: s for s in self.sources if self.part_of(s) is part}
        for scene in self.scenes:
            if scene.canvas != canvas_id:
                continue
            for item in scene.items:
                if item.source not in placements:
                    continue
                if item.bounded:  # its box stays; the new layout fits into it
                    continue
                config = placements[item.source]
                if any(item.crop) and list(item.crop) == list(config.settings.get(HUG) or ()):
                    # hugging its card in the old layout: placed whole again, then fit_boxes hugs the new one's
                    item.x, item.y = item.x - item.crop[0] * item.scale, item.y - item.crop[1] * item.sy
                    item.crop = (0, 0, 0, 0)
                    config.settings = {k: v for k, v in config.settings.items() if k not in (HUG, HUG_THING)}
                w, h = item.cropped_size(old)
                cx, cy = item.x + w * item.scale / 2, item.y + h * item.sy / 2
                item.crop = (0, 0, 0, 0)
                item.scale = item.scale * fit_new / fit_old
                item.scale_y = None if item.scale_y is None else item.scale_y * fit_new / fit_old
                item.x = cx - new[0] * item.scale / 2
                item.y = cy - new[1] * item.sy / 2

    def bloom_key(self, scene_id: str | None) -> str | None:
        """The main bloom a scene belongs to: itself, or the scene it is linked to."""
        scene = next((s for s in self.scenes if s.id == scene_id), None)
        return (scene.linked_to or scene.id) if scene is not None else scene_id

    def transition_for(self, before: str | None, after: str | None) -> Transition:
        """The transition for switching from scene `before` to `after`.

        The most exact rule wins: from and to both named, then just the to bloom, then just the from
        bloom; with no rule it is the usual transition.
        """
        if self.transition_rules:
            a, b = self.bloom_key(before), self.bloom_key(after)
            for wanted in ((a, b), (ANY, b), (a, ANY)):
                for rule in self.transition_rules:
                    if (rule.from_scene, rule.to_scene) == wanted:
                        return rule.transition
        return self.transition

    def active_scene(self, canvas_id: str) -> Scene | None:
        scene_id = self.active_scenes.get(canvas_id)
        return self.scene(scene_id) if scene_id else None

    # Changes -------------------------------------------------------------

    def free_name(self, name: str, what: str, me: object | None = None) -> str:
        """(user 2026-12-16 "multiple sprigs can have the same name along with blooms and other things") `name`,
        or "name 2", "name 3"... when another bloom, sprig or leaf (what: "bloom", "sprig" or "leaf") already has
        it, in any case. `me` is the one being named (left out, with a bloom's twins on other canvases and a sprig's
        other shapes, which share its name). A bloom and the sprig named after it may share a name (leaf_sprig)."""
        name = name.strip()
        if what == "bloom":
            mine = {s.id for s in self.linked_with(me.id)} if isinstance(me, Scene) and me in self.scenes else set()
            taken = [s.name for s in self.scenes if s.kind == "show" and s.id not in mine]
        elif what == "sprig":
            main = self.main_part(me) if isinstance(me, Scene) else None
            # (user 2027-01-02 "there is a rogue capture somewhere") a sprig no bloom holds any more can't be found
            # in Build, so it doesn't keep its name from a new one: only sprigs in a bloom count
            used = self.parts_in_use()
            taken = [s.name for s in self.scenes if s.kind == "part" and s.shape_of is None and s is not main
                     and s.id in used]
        else:
            out = self.sources_left_out()
            taken = [c.name for c in self.sources if c.kind != PART_KIND and c is not me and c.id not in out]
        used = {t.casefold() for t in taken}
        if name.casefold() not in used:
            return name
        n = 2
        while f"{name} {n}".casefold() in used:
            n += 1
        return f"{name} {n}"

    def parts_in_use(self) -> set[str]:
        """Ids of the sprigs (main and other shapes) some bloom holds, there or inside another sprig it holds."""
        by_source = {c.id: c for c in self.sources}
        used: set[str] = set()
        todo = [s for s in self.scenes if s.kind == "show"]
        overlay = self._by_id()[1].get(self.overlay) if self.overlay else None
        if overlay is not None and overlay.kind == "part":  # the garden's Overlay: drawn over the blooms, so in use
            shapes = self.shapes(overlay)
            used.update(shape.id for shape in shapes)
            todo.extend(shapes)
        while todo:
            scene = todo.pop()
            for placed in scene.items:
                part = self.part_of(by_source[placed.source]) if placed.source in by_source else None
                if part is not None and part.id not in used:
                    shapes = self.shapes(part)
                    used.update(shape.id for shape in shapes)
                    todo.extend(shapes)
        return used

    def sources_left_out(self) -> set[str]:
        """Ids of the sources placed only in sprigs no bloom holds (so they show and play nowhere and can't be found
        in Build), and their own sounds. A thing placed nowhere, as a sound file in Sound only, isn't one."""
        used = self.parts_in_use()
        placed: set[str] = set()
        held: set[str] = set()
        for scene in self.scenes:
            for item in scene.items:
                placed.add(item.source)
                if scene.kind == "show" or scene.id in used:
                    held.add(item.source)
        out = placed - held
        return out | {c.id for c in self.sources if c.settings.get("capture_of") in out}

    def linked_with(self, scene_id: str) -> list[Scene]:
        """The scene and the scenes on other canvases that switch together with it."""
        scene = self.scene(scene_id)
        return [scene] + [o for o in self.scenes if o is not scene and o.kind == "show"
                          and o.canvas != scene.canvas and (o.linked_to == scene.id or scene.linked_to == o.id)]

    def set_active(self, scene_id: str) -> None:
        """Make a scene active on its canvas, and switch any scenes linked to it (in either direction)."""
        scene = self.scene(scene_id)
        if scene.kind == "part":
            return  # parts are only shown inside other scenes
        self.active_scenes[scene.canvas] = scene.id
        for other in self.scenes:
            if other.linked_to == scene.id or (scene.linked_to == other.id):
                self.active_scenes[other.canvas] = other.id

    def new_source_id(self, kind: str) -> str:
        """A new source's id, named for what it is (capture-3 for a camera or capture card, audio-in-2)."""
        return self.new_id(source_id_prefix(kind))

    def source_by_id(self, wanted: str) -> SourceConfig | None:
        """The source with this id; failing that, the one source of a kind whose ids were once (or are now)
        spelled with this prefix and that has the same number: camera-3 finds capture-3, and the other way, so an
        app keeps working whichever spelling it saved."""
        found = next((s for s in self.sources if s.id == wanted), None)
        if found is not None:
            return found
        found = next((s for s in self.sources if wanted in s.former_ids), None)  # a copy it took the place of
        if found is not None:
            return found
        prefix, _, number = wanted.rpartition("-")
        if not prefix or not number.isdigit():
            return None
        alike = [s for s in self.sources
                 if prefix in SOURCE_ID_PREFIXES.get(s.kind, ()) and s.id.rpartition("-")[2] == number
                 and s.id.rpartition("-")[0] in SOURCE_ID_PREFIXES[s.kind]]
        return alike[0] if len(alike) == 1 else None

    def new_id(self, prefix: str) -> str:
        taken = {c.id for c in self.canvases} | {s.id for s in self.sources} | {s.id for s in self.scenes}
        taken |= {f.id for f in self.folders}
        taken |= {o.id for o in self.outputs}
        n = 1
        while f"{prefix}-{n}" in taken:
            n += 1
        return f"{prefix}-{n}"

    def remove_sprig(self, part: Scene) -> list[str]:
        """Remove a sprig in every shape, and its placements in blooms and other sprigs. Its own sources go when
        nothing else uses them, except sounds, which live in the Sound area. The names of the sources removed."""
        placed = {s.id for s in self.sources if self.part_of(s) is part}
        for scene in self.scenes:
            scene.items = [i for i in scene.items if i.source not in placed]
        self.sources = [s for s in self.sources if s.id not in placed]
        if self.overlay == self.main_part(part).id:
            self.overlay = None  # it was the Overlay: there is none now
        shapes = self.shapes(part)
        # Names of things that go, not of the sprigs placed in it: a placement is named after its sprig, which a
        # bloom's own sprig shares with the bloom ("sources_removed": ["T Sound"] while that bloom stayed; Dew, b16)
        before = {s.id: s.name for s in self.sources if s.kind != PART_KIND}
        configs = list(self.sources)
        self.scenes = [s for s in self.scenes if s not in shapes]
        self._drop_keys_of(shapes)
        for shape in shapes:
            for item in shape.items:
                self.remove_source_if_unused(item.source)
        self._drop_unplaced_leaders(configs)
        left = {s.id for s in self.sources}
        return sorted((name for sid, name in before.items() if sid not in left), key=str.casefold)

    def _drop_keys_of(self, shapes: list[Scene]) -> None:
        """Hotkeys on a removed sprig ("plugin:freeze:sprig:<id>", Flip's ":sideways") or on a thing in it
        ("...:item:<id>/<thing>") go with it, so their keys are free again. Undo brings them back with the sprig, as
        it brings the whole garden back (Dew, build 15: part-43's two keys stayed saved)."""
        ids = {s.id for s in shapes}
        if not ids or not self.hotkeys:
            return
        aimed = re.compile(r":(?:sprig|item):(" + "|".join(map(re.escape, ids)) + r")(?=$|[:/])")
        kept = {action: combo for action, combo in self.hotkeys.items() if not aimed.search(action)}
        if len(kept) != len(self.hotkeys):
            log.info("remove: %d hotkey(s) on %s went with it", len(self.hotkeys) - len(kept), ", ".join(sorted(ids)))
        self.hotkeys = kept

    def keys_aimed_at_nothing(self) -> list[str]:
        """Saved hotkeys on a sprig or a thing in it that the garden no longer has. They still take their combo, so
        another key can't use it, and do nothing when pressed (Dew, build 15: part-43's two keys stayed after it was
        removed). Read when the keys are applied, so the log says if such keys come back by another way."""
        blooms = {s.id for s in self.scenes}
        things = {c.id for c in self.sources}
        out = []
        for action in self.hotkeys:
            found = re.search(r":(sprig|item):([^:/]+)(?:/([^:/]+))?", action)
            if found is None:
                continue
            kind, where, thing = found.groups()
            if where not in blooms or (kind == "item" and thing is not None and thing not in things):
                out.append(action)
        return out

    def _drop_unplaced_leaders(self, before: list[SourceConfig]) -> None:
        """A tall twin removed takes its leader (the source it follows) with it when nothing places the leader: a
        plugin added only on a vertical canvas has a leader no bloom shows (Dew, build 51: sprig.remove left it)."""
        left = {s.id for s in self.sources}
        for config in before:
            leader = config.settings.get("follows") if config.id not in left else None
            if isinstance(leader, str) and leader in left \
                    and not any(s.settings.get("follows") == leader for s in self.sources):
                self.remove_source_if_unused(leader)

    def would_remove(self, scenes: list[Scene]) -> list[str]:
        """The sources that removing these scenes would remove with them (used nowhere else, not sounds)."""
        gone = {id(s) for s in scenes}
        elsewhere = {i.source for s in self.scenes if id(s) not in gone for i in s.items}
        mine = {i.source for s in scenes for i in s.items}
        return sorted((c.name for c in self.sources if c.id in mine and c.id not in elsewhere
                       and c.kind not in SOUND_KINDS and c.kind != PART_KIND), key=str.casefold)

    def remove_source_if_unused(self, source_id: str, sounds_too: bool = False) -> None:
        """A source no bloom or sprig uses any more goes. Sounds (mics, desktop and app sounds) stay unless removed
        as sounds (sounds_too): they live in the Sound area, not in sprigs (2026-11-21: removing old audio sprigs
        would have taken the mic with them)."""
        if not sounds_too and any(s.id == source_id and s.kind in SOUND_KINDS for s in self.sources):
            return
        if not any(item.source == source_id for scene in self.scenes for item in scene.items):
            # A capture's own sound (core/capture_sound.py) goes with it.
            self.sources = [s for s in self.sources
                            if s.id != source_id and s.settings.get("capture_of") != source_id]

    def sprigs_going(self, blooms: list[str] = (), items: list[tuple[str, int]] = ()) -> list[str]:
        """(Dew G24) the sprigs that removing these blooms (ids) or placements ((scene id, index in its items)) would
        delete with them, as drop_unused_part decides, tried on a copy: the Remove question names them."""
        trial = self.model_copy(deep=True)
        by_source = {c.id: c for c in trial.sources}
        parts, dropped = [], []
        for scene_id, at in sorted(items, key=lambda x: -x[1]):
            scene = next((sc for sc in trial.scenes if sc.id == scene_id), None)
            if scene is not None and 0 <= at < len(scene.items):
                dropped.append(scene.items.pop(at))
        for bloom_id in blooms:
            scene = next((sc for sc in trial.scenes if sc.id == bloom_id), None)
            if scene is not None:
                dropped += scene.items
                trial.scenes = [sc for sc in trial.scenes if sc.id != bloom_id]
        for item in dropped:
            config = by_source.get(item.source)
            parts.append(trial.part_of(config) if config is not None else None)
            trial.remove_source_if_unused(item.source)
        names: list[str] = []
        for part_id in dict.fromkeys(p.id for p in parts if p is not None):
            names += trial.drop_unused_part(part_id)
        return names

    def drop_unused_part(self, part_id: str) -> list[str]:
        """(user 2027-01-02, "Delete it, with Undo") a sprig no bloom holds any more goes, with its other shapes, its
        placement entries, the sources only it used (their own sounds too) and, in turn, sprigs inside it that are left
        in no bloom. Kept: a sprig a bloom still holds, one filed in a folder, one with Live states, and one the garden
        names anywhere else (a plugin's or a Sprout's setting). Returns the names of the sprigs that went."""
        part = self._by_id()[1].get(part_id)
        if part is None or part.kind != "part":
            return []
        part = self.main_part(part)
        if part.id in self.parts_in_use() or part.folder or part.states:
            return []
        shapes = self.shapes(part)
        ids = {s.id for s in shapes}
        placements = {c.id for c in self.sources if self.part_of(c) is part}
        others = self.model_copy(update={"scenes": [s for s in self.scenes if s.id not in ids],
                                         "sources": [c for c in self.sources if c.id not in placements]})
        text = others.model_dump_json()
        if any(re.search(r"(?<![\w-])" + re.escape(i) + r"(?![\w-])", text) for i in ids):
            return []  # named elsewhere: kept
        by_source = {c.id: c for c in self.sources}
        nested = [self.part_of(by_source[item.source]) for shape in shapes for item in shape.items
                  if item.source in by_source]
        self.remove_sprig(part)
        gone = [part.name]
        for inner in dict.fromkeys(n.id for n in nested if n is not None):
            gone += self.drop_unused_part(inner)
        return gone

    def drop_unused_placements(self) -> int:
        """Placed-sprig entries (kind "scene", one per place a sprig is put) that no bloom or sprig holds any more,
        and that nothing else in the garden names, go. They draw nothing, and source.remove can't reach them (it
        lists real sources only). The user's build 17 garden kept six after an app's item.remove (Dew, 12-31)."""
        unused = [s for s in self.sources if s.kind == PART_KIND and s.id != OVERLAY_SOURCE]
        if not unused:
            return 0
        held = {item.source for scene in self.scenes for item in scene.items}
        unused = [s for s in unused if s.id not in held]
        if not unused:
            return 0
        text = self.model_dump_json()
        gone = {s.id for s in unused
                if len(re.findall(r"(?<![\w-])" + re.escape(s.id) + r"(?![\w-])", text)) == 1}  # only its own id
        if gone:
            self.sources = [s for s in self.sources if s.id not in gone]
            log.info("garden: %d placed-sprig entries nothing used were removed", len(gone))
        return len(gone)

    # Files ---------------------------------------------------------------

    @classmethod
    def load(cls, path: Path) -> "SceneCollection":
        return cls.from_json(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def from_json(cls, text: str | bytes) -> "SceneCollection":
        """A garden from its saved text (a file, a pack, a backup). One saved before plugins were placed by hand only
        has no "sprigs_by_hand": it reads as 0, so place_by_hand takes its turn (a garden made now starts at 2)."""
        collection = cls.model_validate_json(text)
        key = b'"sprigs_by_hand"' if isinstance(text, (bytes, bytearray)) else '"sprigs_by_hand"'
        if key not in text:
            collection.sprigs_by_hand = 0
        collection.drop_unused_placements()
        for folder in collection.folders:  # (Petal, build 16 row 31) SprigCast's word: a bloom, not a scene
            if folder.name == OLD_NESTED:
                folder.name = NESTED_FOLDER
                log.info("garden: folder %r renamed %r", OLD_NESTED, NESTED_FOLDER)
        return collection

    def with_overlay(self) -> "SceneCollection":
        """This garden as the engine draws it: the Overlay placed last (on top) in every bloom that keeps it.
        Changes this copy (call it on a snapshot, never on the garden being edited or saved).

        The Overlay rides along as a placed sprig of its own (OVERLAY_SOURCE), so everything a sprig does goes on
        working: its layout per canvas, its Live states, its sources waking and sounding. A sprig laid out for
        another canvas's size is fitted whole and centered."""
        part = next((s for s in self.scenes if s.id == self.overlay and s.kind == "part" and s.shape_of is None),
                    None) if self.overlay else None
        if part is None or any(s.id == OVERLAY_SOURCE for s in self.sources):
            return self
        sizes = {c.id: (c.width, c.height) for c in self.canvases}
        placed = False
        for scene in self.scenes:
            if scene.kind != "show" or not scene.overlay or scene.canvas not in sizes:
                continue
            (cw, ch), (pw, ph) = sizes[scene.canvas], sizes.get(self.shape_for(part, scene.canvas).canvas, (0, 0))
            if pw <= 0 or ph <= 0:
                continue
            k = min(cw / pw, ch / ph)
            scene.items.append(SceneItem(source=OVERLAY_SOURCE, x=(cw - pw * k) / 2, y=(ch - ph * k) / 2, scale=k,
                                         align="top_left", locked=True))
            placed = True
        if placed:
            self.sources.append(SourceConfig(id=OVERLAY_SOURCE, kind=PART_KIND, name="Overlay",
                                             settings={"scene": part.id}))
        return self

    def snapshot(self) -> "SceneCollection":
        """A full copy, independent of this one, made in pydantic's compiled code. model_copy(deep=True) walks
        everything in Python: while live, other threads share Python's lock and one copy took 300+ ms on the
        window's thread (PC test, 2026-11-17). This is a few ms and barely gives the lock away."""
        return type(self).model_validate(self.model_dump())

    def to_text(self) -> str:
        """The garden as saved (JSON, indented), written by compiled code. json.dumps with an indent runs in
        Python, slow on the window's thread while live. -inf and NaN stay as they were (not null)."""
        from pydantic_core import to_json

        return to_json(self.model_dump(), indent=2, inf_nan_mode="constants").decode("utf-8")

    def save(self, path: Path, text: str | None = None) -> None:
        """Write it now (on this thread). Any save of the same file queued earlier (save_later) is dropped."""
        write_garden(path, text if text is not None else self.to_text(), next_save(path))

    def save_later(self, path: Path) -> None:
        """Write it on a worker: the text is taken now, the disk (and its backup copies) wait for the worker.
        A newer save of the same file, now or later, wins over this one."""
        from sprigcast.core import workers

        save_text_later(path, self.to_text())


def save_text_later(path: Path, text: str):
    """Write a garden's text on a worker (it's taken as it is now); a newer save of the same file wins over it.
    Returns the worker's Future (True when it wrote)."""
    from sprigcast.core import workers

    return workers.run(write_garden, path, text, next_save(path), name="garden-save")


# Saves of a garden file: one at a time, newest wins. A save queued on a worker (save_later) that a newer one
# (on any thread) overtook is skipped, so an older garden never lands on top of a newer one.
_save_lock = threading.Lock()
_save_tickets: dict[str, int] = {}


def next_save(path: Path) -> int:
    with _save_lock:
        key = str(Path(path))
        _save_tickets[key] = _save_tickets.get(key, 0) + 1
        return _save_tickets[key]


def write_garden(path: Path, text: str, ticket: int) -> bool:
    """Write the file if this is still the newest save asked for. True if written."""
    path = Path(path)
    with _save_lock:
        if _save_tickets.get(str(path), 0) != ticket:
            return False  # a newer save came along: it writes (or wrote) the file
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        from sprigcast.core import backups

        backups.keep(path)  # the last good save, and one copy a day (core/backups.py)
        tmp.replace(path)  # atomic on the same drive, so a crash never leaves half a file
        return True


CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")
PART_CORNER_W = 0.45  # in a sprig shown small, a corner plugin is at most this share of the part's width
PART_CORNER_H = 0.3  # ...and of its height
SIDE_BUTTONS = 0.15  # share of a portrait canvas's width TikTok, Shorts and Reels use for buttons down the right


def _overlaps(a, b, gap: float = 0.0) -> bool:
    return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap


def _free_spot(canvas: Canvas, size: tuple[int, int], corner: str, height_share: float | None,
               band_share: float | None, taken: list, source_id: str, short: float | None = None) -> SceneItem:
    """A plugin's starting place (SceneCollection.own_sprig): its corner, or the next free corner when another
    plugin is there, and with every corner taken it stacks above (or below) what's in its own; a band along the
    bottom narrows (to 60% of its width at most), then rises (up to under the top corners' cards) to clear
    them. If nothing is free it takes its own spot anyway. short: the whole canvas's short side, when `canvas`
    is only the part of it a sprig covers (sizes follow the whole canvas, but never more than fits the part)."""
    room = min(canvas.width, canvas.height)
    part = short is not None  # only part of the canvas: TikTok's bars are the whole canvas's, not this part's
    short = room if short is None else short
    margin = min(short * 0.035, room * 0.05)
    portrait = canvas.height > canvas.width and not part
    card_row = min(short * CARD_ROW, PART_CORNER_H * canvas.height) if part else short * CARD_ROW  # corner cards' height
    top = max(margin, canvas.height * PORTRAIT_TOP) if portrait else margin
    bottom = max(margin, canvas.height * PORTRAIT_BOTTOM) if portrait else margin

    def placed(scale: float, x: float, y: float) -> SceneItem:
        return SceneItem(source=source_id, scale=scale, x=x, y=y)

    if corner == "bottom_edge":  # a thin bar right along the bottom (News ticker), the whole width
        scale = canvas.width / size[0]
        if part:
            scale = min(scale, PART_CORNER_H * canvas.height / size[1])
        under = canvas.height * PORTRAIT_BOTTOM if portrait else 0.0  # above a phone app's buttons
        if portrait:
            # As tall as on a landscape canvas with the same short side, its right end cut off at the canvas edge
            # (it scrolls in from there): squeezed into the width, a 1920-wide bar was 32 px tall on a 1080x1920
            # canvas, its words half the size they are on the horizontal one (user 2026-12-17 vertical sweep).
            scale = room * 16 / 9 / size[0] * PORTRAIT_GROW
            cut = max(0, math.floor(size[0] - canvas.width / scale))
            spot = placed(scale, 0.0, canvas.height - under - size[1] * scale)
            spot.crop = (0, 0, cut, 0)
            return spot
        return placed(scale, (canvas.width - size[0] * scale) / 2, canvas.height - under - size[1] * scale)

    if "center" in corner:  # a wide band across the middle (captions): most of the width
        tall = canvas.height > canvas.width  # a phone canvas, or a tall part of one
        scale = canvas.width * (0.9 if tall else band_share or 0.72) / size[0]
        if part:
            scale = min(scale, PART_CORNER_H * canvas.height / size[1])
        if "bottom" in corner:  # above the bottom corners' cards (now playing), not on them
            bottom += card_row + margin
        floor = canvas.height - bottom
        if floor - size[1] * scale < margin:  # a small part: no room above the cards, so at its bottom
            floor = canvas.height - margin

        def band(k: float, y_bottom: float):
            w, h = size[0] * k, size[1] * k
            return ((canvas.width - w) / 2, y_bottom - h, (canvas.width + w) / 2, y_bottom)

        first = band(scale, floor)
        hit = [b for b in taken if _overlaps(first, b)]
        if not hit:
            return placed(scale, first[0], first[1])
        middle = canvas.width / 2  # narrower, still centred, between what's at the sides
        room = min(min(abs(b[0] - middle), abs(b[2] - middle)) for b in hit if b[0] > middle or b[2] < middle) \
            if any(b[0] > middle or b[2] < middle for b in hit) else 0.0
        narrow = 2 * (room - margin) / size[0]
        if narrow >= scale * 0.6:
            box = band(min(scale, narrow), floor)
            if not any(_overlaps(box, b) for b in taken):
                return placed(min(scale, narrow), box[0], box[1])
        for k in ((1.0,) if not part else (1.0, 0.8, 0.64, 0.5, 0.4, 0.32)):  # a crowded small part: a smaller band
            y_bottom = floor  # rise above them
            for _ in range(len(taken) + 1):
                box = band(scale * k, y_bottom)
                hit = [b for b in taken if _overlaps(box, b)]
                if not hit:
                    if box[1] >= top + (0 if part else card_row + margin) - 0.5:  # under the top corners' cards
                        return placed(scale * k, box[0], box[1])
                    break
                y_bottom = min(b[1] for b in hit) - margin
        return placed(scale, first[0], first[1])

    if height_share == CARD_START:
        scale = short * (CARD_START_W_TALL if portrait else CARD_START_W) / size[0]
    elif height_share:
        scale = short * height_share / size[1]
    else:
        scale = short * 0.36 / size[0]  # about a third of the short side
    if portrait:  # a phone's picture: bigger, but never wider than the canvas
        scale = min(scale * PORTRAIT_GROW, max(scale, (canvas.width - 2 * margin) / size[0]))
    if part:  # in a small part, small enough that the four corners still fit side by side
        if canvas.height > canvas.width:  # a tall part: cards stack down its sides instead
            wide, tall = 0.9, PART_CORNER_H
        else:
            wide, tall = PART_CORNER_W * (1.4 if size[0] > 4 * size[1] else 1.0), PART_CORNER_H  # a long card hugs its words
        scale = min(scale, wide * canvas.width / size[0], tall * canvas.height / size[1])
    w, h = size[0] * scale, size[1] * scale

    def at(spot: str):
        x = margin if "left" in spot else canvas.width - w - margin
        y = top if "top" in spot else canvas.height - h - bottom
        if portrait and "right" in spot:  # clear of the like / comment / share buttons, and in one line with cards
            x -= canvas.width * SIDE_BUTTONS  # further down (Petal's New Bloom check 2026-12-22)
            x = max(margin, x)  # a wide card (a game's board) still starts whole on the canvas
        return (x, y, x + w, y + h)

    vertical, side = corner.split("_", 1) if "_" in corner else ("bottom", "left")
    other_side = "right" if side == "left" else "left"
    other_vertical = "top" if vertical == "bottom" else "bottom"
    order = [corner, f"{vertical}_{other_side}", f"{other_vertical}_{side}", f"{other_vertical}_{other_side}"]
    for spot in [c for c in order if c in CORNERS] or [corner]:
        box = at(spot)
        if not any(_overlaps(box, b) for b in taken):
            return placed(scale, box[0], box[1])
    box = at(corner if corner in CORNERS else "bottom_left")  # every corner taken: stack on its own corner's
    for _ in range(len(taken) + 1):  # neighbour, above it (or below it, at the top)
        hit = [b for b in taken if _overlaps(box, b)]
        if not hit:
            return placed(scale, box[0], box[1])
        y = min(b[1] for b in hit) - margin - h if "bottom" in corner else max(b[3] for b in hit) + margin
        if y < top - 0.5 or y + h > canvas.height - bottom + 0.5:
            break
        box = (box[0], y, box[2], y + h)
    box = at(corner if corner in CORNERS else "bottom_left")
    return placed(scale, box[0], box[1])


def drawing_fps(canvases) -> int:
    """How often the canvases are drawn: the fastest canvas that is on. A canvas that is off (the vertical one on a
    light PC) doesn't count: a 30 fps canvas beside a 60 fps one that's off ticked at 60 (light-PC test
    2026-11-19, twice the work on a weak PC)."""
    on = [c for c in canvases if c.enabled] or list(canvases)
    return int(max((c.fps for c in on), default=60))
