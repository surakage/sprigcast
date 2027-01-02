"""A frozen snapshot of what to draw, for the native engine (docs/native-engine.md, phase 2).

The engine never reads SprigCast's live Python objects. Whenever what is shown changes, Python builds a
snapshot here (plain numbers in C structs) and hands it over once; the engine then draws from its own copy on
its own threads, so drawing never needs Python's lock.

A snapshot holds scenes as they are drawn: blooms on their canvas, and sprigs at their layout size (each sprig is
drawn once to its own picture, which the scenes that place it then show).
"""

from __future__ import annotations

import ctypes
import dataclasses
import logging
import os
import sys
import zlib
from dataclasses import dataclass, field

import numpy as np

from sprigcast import sprigcore
from sprigcast.core import looks, shader_files
from sprigcast.core.filters import VideoEffects
from sprigcast.core.scene import ALIGNS, BOUNDS, Scene, SceneItem, item_key

log = logging.getLogger(__name__)

NO_EFFECTS = VideoEffects()


@dataclass
class SceneDraw:
    """One scene in a snapshot: its key name, what it holds, the size it's drawn at, and items fading."""

    key: str
    scene: Scene
    size: tuple[int, int]
    fades: dict[str, float] | None = None


@dataclass
class Built:
    """A snapshot ready to hand over. Holds the arrays its struct points into, so keep it until handed over."""

    struct: sprigcore.Snapshot
    arrays: list = field(default_factory=list)
    looks: set[str] = field(default_factory=set)   # looks and shape pictures its effects use
    masks: set[str] = field(default_factory=set)
    backdrops: set[str] = field(default_factory=set)  # the Background filter's pictures
    shaders: set[str] = field(default_factory=set)    # items' own shaders (the Prism plugin)
    worn: set[str] = field(default_factory=set)       # the sprigs made for cameras with something on (worn_part)


def _shaders_off() -> bool:
    """SPRIGCAST_NO_NATIVE_PRISM=1: the OpenGL engine (macOS, Linux) draws items with their own shader as they are,
    as before it drew them (Windows' engine always draws them)."""
    return sys.platform != "win32" and bool(os.environ.get("SPRIGCAST_NO_NATIVE_PRISM"))


def _floats(target, values) -> None:
    for i, v in enumerate(values):
        target[i] = float(v)


def backdrop_name(path: str) -> str:
    """The id a Background filter's picture is loaded under (apart from the same file used as a shape)."""
    return "backdrop:" + path


SHADER = "shader:"  # the id a shader is loaded under: this and its look's name or file


def effects_struct(fx: VideoEffects) -> sprigcore.Effects:
    e = sprigcore.Effects()
    _floats(e.scroll, fx.scroll)
    e.sharpen = fx.sharpen
    e.key_mode = int(fx.key_mode)
    _floats(e.key_color, fx.key_color)
    e.similarity, e.smoothness, e.spill = fx.similarity, fx.smoothness, fx.spill
    _floats(e.luma, fx.luma)
    e.gamma, e.contrast, e.brightness = fx.gamma, fx.contrast, fx.brightness
    e.saturation, e.hue, e.opacity = fx.saturation, fx.hue, fx.opacity
    _floats(e.tint, fx.tint)
    e.lut = sprigcore.key(fx.lut) if fx.lut else 0
    e.lut_amount = fx.lut_amount
    e.shape = int(fx.shape)
    e.roundness, e.stretch, e.feather, e.border = fx.roundness, int(bool(fx.stretch)), fx.feather, fx.border
    _floats(e.border_color, fx.border_color)
    e.mask = sprigcore.key(fx.mask) if fx.mask else 0
    e.blur, e.pixelate, e.blackout = fx.blur, fx.pixelate, fx.blackout
    e.spin_turns, e.spin_seconds, e.spin_run = float(fx.spin[0]), float(fx.spin[1]), int(fx.spin[2])
    e.bg_mode, e.bg_blur, e.bg_edge = int(fx.bg_mode), fx.bg_blur, fx.bg_edge
    e.bg_picture = sprigcore.key(backdrop_name(fx.bg_picture)) if fx.bg_mode and fx.bg_picture else 0
    e.bg_edge_size, e.bg_steady = fx.bg_edge_size, fx.bg_steady
    e.bg_gamma, e.bg_light, e.bg_room_light = fx.bg_gamma, fx.bg_light, fx.bg_room_light
    _floats(e.move_from, fx.move[:4])
    e.move_seconds, e.move_run, e.move_easing = float(fx.move[4]), int(fx.move[5]), int(fx.move[6])
    _floats(e.tilt, fx.tilt[:3])
    e.tilt_depth, e.tilt_spin = float(fx.tilt[3]), float(fx.tilt[4])
    e.blur_kind, e.blur_angle = int(fx.blur_kind), float(fx.blur_angle)
    _floats(e.blur_area, fx.blur_area)
    e.flash_level, e.flash_in, e.flash_seconds, e.flash_out = (float(v) for v in fx.flash[:4])
    e.flash_run = int(fx.flash[4])
    e.shake_size, e.shake_seconds, e.shake_run = float(fx.shake[0]), float(fx.shake[1]), int(fx.shake[2])
    if fx.shader and not _shaders_off():
        shader, _why = shader_files.load(fx.shader)
        if shader is not None:  # one that can't be read is left out: the picture is drawn as it is
            e.shader = sprigcore.key(SHADER + fx.shader)
            e.shader_live = int(shader_files.live(shader))
            numbers = shader_files.slots(shader, fx.shader_values)[: ctypes.sizeof(e.shader_numbers)]
            ctypes.memmove(e.shader_numbers, numbers, len(numbers))
    halos = fx.halos[: sprigcore.MAX_HALOS]
    e.halo_count = len(halos)
    for i, h in enumerate(halos):
        e.halos[i].mode = int(h.mode)
        _floats(e.halos[i].color, h.color)
        e.halos[i].alpha, e.halos[i].radius, e.halos[i].boost = h.alpha, h.radius, h.boost
        _floats(e.halos[i].offset, h.offset)
    return e


UNDER = ("key_mode", "key_color", "similarity", "smoothness", "spill", "luma", "bg_mode", "bg_blur", "bg_edge",
         "bg_picture", "bg_edge_size", "bg_steady", "bg_gamma", "bg_light", "bg_room_light")


def worn_split(camera: str, fx: VideoEffects | None) -> tuple[str, VideoEffects | None, VideoEffects | None]:
    """A camera's filters while something is drawn on it (core/worn.py): (the sprig made of the two, the filters the
    camera has in there, the leaf's others). What cuts the camera out (Background, the keys) works on the camera
    alone, or a hat would go with the room; the rest works on both together."""
    name = f"worn:{camera}"
    if fx is None:
        return name, None, None
    under = {k: getattr(fx, k) for k in UNDER if getattr(fx, k) != getattr(NO_EFFECTS, k)}
    if not (fx.key_mode or fx.bg_mode):
        return name, None, fx
    over = dataclasses.replace(fx, **{k: getattr(NO_EFFECTS, k) for k in UNDER})
    return f"{name}:{zlib.crc32(repr(sorted(under.items())).encode()):08x}", VideoEffects(**under), over


def item_struct(item: SceneItem, fade: float, effects: int, part: str | None) -> sprigcore.Item:
    it = sprigcore.Item()
    it.source = sprigcore.key(item.source)
    it.part = sprigcore.key(part) if part else 0
    it.x, it.y, it.scale = item.x, item.y, item.scale
    it.scale_y = -1.0 if item.scale_y is None else item.scale_y
    it.rotation = item.rotation
    it.align = ALIGNS.index(item.align) if item.align in ALIGNS else 4
    for i, v in enumerate(item.crop):
        it.crop[i] = int(v)
    it.bounds = BOUNDS.index(item.bounds) if item.bounds in BOUNDS else 0
    _floats(it.bounds_size, item.bounds_size)
    it.bounds_align = ALIGNS.index(item.bounds_align) if item.bounds_align in ALIGNS else 4
    it.fade = fade
    it.effects = effects
    return it


def _hugs(placed: SceneItem, crop: tuple[int, int, int, int] | None) -> bool:
    """True when this sprig placement is a plugin card's hug (see build): moved and scaled only."""
    return (crop is not None and tuple(placed.crop) == tuple(crop) and not placed.rotation and not placed.bounded
            and not placed.effects)


def _moved_in(inner: SceneItem, placed: SceneItem) -> SceneItem:
    """`inner` (an item of a sprig) where it shows through `placed` (a hug placement of that sprig)."""
    kx, ky = placed.scale, placed.sy
    left, top = placed.crop[0], placed.crop[1]
    stretched = placed.scale_y is not None or inner.scale_y is not None
    return inner.model_copy(update={
        "x": placed.x + (inner.x - left) * kx, "y": placed.y + (inner.y - top) * ky,
        "scale": inner.scale * kx, "scale_y": inner.sy * ky if stretched else None,
        "bounds_size": (inner.bounds_size[0] * kx, inner.bounds_size[1] * ky)})


def build(scenes: list[SceneDraw], effects: dict[str, VideoEffects],
          parts: dict[tuple[str, str], str] | None = None, holds: dict[str, str] | None = None,
          split: frozenset = frozenset(), hugs: dict[str, tuple[int, int, int, int]] | None = None,
          worn: dict[str, tuple] | None = None) -> Built:
    """The snapshot of `scenes`. effects: source id -> its filters. parts: (source id, scene key) -> the key of
    the sprig drawing that placement shows (a sprig placed in a bloom). holds: item key -> the still copy that
    item is drawn from (an item frozen on its own, render/native_bridge.py): a plain picture in the item's place,
    whether it shows a source or a sprig. hugs: a plugin card's sprig placement -> the crop that hugs its card
    (scene.hug_cards): while its crop is that one, the crop cuts nothing, so its items are drawn straight onto
    the bloom, moved and scaled with the placement, instead of to a whole-canvas picture of the sprig each frame
    (the engine's laid_over does the same for an uncropped sprig). worn: camera -> (its size, what is drawn on it as
    (engine source, width, height)): the camera is drawn with those as a sprig of its own (render/worn_feed.py)."""
    worn = worn or {}
    dressed: dict[str, tuple[str, VideoEffects | None]] = {}  # the sprigs made for `worn` -> camera, its filters there
    split_fx: dict[tuple[str, int], tuple] = {}  # (kept while building: fx_index goes by id)
    parts = parts or {}
    hugs = hugs or {}
    by_key = {d.key: d for d in scenes}
    holds = holds or {}
    entries, items, fx_list, fx_index = [], [], [], {}
    used_looks, used_masks, used_backdrops, used_shaders = set(), set(), set(), set()

    def effects_index(fx: VideoEffects | None) -> int:
        if fx is None or fx == NO_EFFECTS:
            return -1
        index = fx_index.get(id(fx))
        if index is None:
            index = fx_index[id(fx)] = len(fx_list)
            fx_list.append(effects_struct(fx))
            if fx.lut:
                used_looks.add(fx.lut)
            if fx.mask:
                used_masks.add(fx.mask)
            if fx.bg_mode and fx.bg_picture:
                used_backdrops.add(fx.bg_picture)
            if fx.shader and not _shaders_off():
                used_shaders.add(fx.shader)
        return index

    def add(item: SceneItem, draw: SceneDraw, depth: int) -> None:
        own = item.effects or item.flip_x or item.flip_y or item.source in split  # its own effects, or its canvas's own filters
        fx = (effects.get(item_key(draw.scene.id, item.source)) if own else None) or \
            effects.get(item.source)  # an item's own effects, else its source's
        held = holds.get(item_key(draw.scene.id, item.source)) if holds else None
        part = parts.get((item.source, draw.key))
        if held is None and item.source in worn:
            made = split_fx.get((item.source, id(fx)))
            if made is None:
                made = split_fx[item.source, id(fx)] = worn_split(item.source, fx)
            part, under, fx = made
            dressed.setdefault(part, (item.source, under))
        index = effects_index(fx)
        fade = draw.fades.get(item.source, 1.0) if draw.fades else 1.0
        if held is not None:
            struct = item_struct(item, fade, index, None)
            struct.source = sprigcore.key(held)
            items.append(struct)
            return
        inner = by_key.get(part) if part and index == -1 and fade >= 1.0 and depth < 16 else None
        if inner is not None and _hugs(item, hugs.get(item.source)) and \
                (item.scale_y is None or not any(i.rotation for i in inner.scene.items)):  # turned + stretched: whole
            for placed in inner.scene.items:
                if placed.visible:
                    add(_moved_in(placed, item), inner, depth + 1)
            return
        items.append(item_struct(item, fade, index, part))

    for draw in scenes:
        first = len(items)
        for item in draw.scene.items:
            if item.visible:
                add(item, draw, 0)
        entries.append(sprigcore.SceneEntry(sprigcore.key(draw.key), int(draw.size[0]), int(draw.size[1]),
                                            first, len(items) - first))
    for name, (camera, under) in dressed.items():
        (width, height), lists = worn[camera]
        first = len(items)
        items.append(item_struct(SceneItem(source=camera), 1.0, effects_index(under), None))
        for drawing, w, h in lists:
            items.append(item_struct(SceneItem(source=drawing, scale=width / w, scale_y=height / h), 1.0, -1, None))
        entries.append(sprigcore.SceneEntry(sprigcore.key(name), int(width), int(height), first, len(items) - first))
    # add calls itself, so it and everything it uses (each scene, item and filter here) point at each other: nothing
    # freed them but Python's cleanup, and a tidy that came first put them aside for good (core/pacing.py, 2,400
    # objects each time on the owner's PC, 2027-01-01). Let go of here, they're freed as this returns.
    add = None  # noqa: F811
    scene_arr = (sprigcore.SceneEntry * max(1, len(entries)))(*entries)
    item_arr = (sprigcore.Item * max(1, len(items)))(*items)
    fx_arr = (sprigcore.Effects * max(1, len(fx_list)))(*fx_list)
    struct = sprigcore.Snapshot(scene_arr, len(entries), item_arr, len(items), fx_arr, len(fx_list))
    return Built(struct, [scene_arr, item_arr, fx_arr], used_looks, used_masks, used_backdrops, used_shaders, set(dressed))


class Resources:
    """Loads the looks and shape pictures a snapshot uses into a device, once each. load_errors says why one couldn't be loaded."""

    def __init__(self):
        self.loaded: set[str] = set()
        self.load_errors: dict[str, str] = {}
        self.shaders: dict[str, object] = {}  # look or file -> the shader read from it that the device has

    def ensure(self, device: sprigcore.Device, built: Built) -> None:
        for name in built.looks - self.loaded:
            self.loaded.add(name)
            try:
                table = looks.look(name[5:]) if name.startswith("look:") else looks.read_cube(name)
            except looks.LutError as exc:
                self.load_errors[name] = str(exc)
                continue
            device.set_look(name, table)
        for path in built.masks - self.loaded:
            self.loaded.add(path)
            try:
                from PIL import Image

                with Image.open(path) as img:
                    rgba = img.convert("RGBA")
            except Exception as exc:  # noqa: BLE001 (any unreadable picture just means no shape)
                self.load_errors[path] = f"Can't open that picture: {exc}"
                continue
            rgba.thumbnail((1024, 1024))
            data = np.asarray(rgba, dtype=np.uint8)
            device.set_mask(path, data, bool(data[..., 3].min() == 255))
        for path in built.backdrops:
            name = backdrop_name(path)
            if name in self.loaded:
                continue
            self.loaded.add(name)
            try:
                from PIL import Image

                with Image.open(path) as img:
                    rgba = img.convert("RGBA")
            except Exception as exc:  # noqa: BLE001 (an unreadable picture: the room is just taken out)
                self.load_errors[path] = f"Can't open that picture: {exc}"
                continue
            rgba.thumbnail((1920, 1920))
            device.set_mask(name, np.asarray(rgba, dtype=np.uint8), False)
        for name in built.shaders:
            shader, why = shader_files.load(name)
            if name in self.shaders and self.shaders[name] is shader:
                continue  # the device has it as the file is now
            self.shaders[name] = shader
            try:
                if shader is None:
                    self.load_errors[name] = why
                    device.set_shader(SHADER + name, None)
                    continue
                device.set_shader(SHADER + name, shader_files.engine_text(shader))
                self.load_errors.pop(name, None)
            except sprigcore.NativeError as exc:
                said = str(exc).split("shader: ", 1)[-1].strip()[:160]
                self.load_errors[name] = f"This shader uses something SprigCast can't read yet ({said})"
                log.info("shader %s couldn't be used: %s", "look" if name.startswith("look:") else "file", exc)
                try:
                    device.set_shader(SHADER + name, None)  # an older reading of the file isn't drawn in its place
                except sprigcore.NativeError:
                    pass

    def forget(self) -> None:
        self.shaders.clear()
        self.loaded.clear()
        self.load_errors.clear()


def hand_over(device: sprigcore.Device, built: Built, resources: Resources | None = None) -> None:
    """Loads what the snapshot needs and gives it to the engine."""
    if resources is not None:
        resources.ensure(device, built)
    device.set_snapshot(built.struct)


__all__ = ["Built", "Resources", "SceneDraw", "build", "hand_over", "ctypes"]
