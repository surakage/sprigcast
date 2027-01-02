"""Base class for everything that produces frames, and the registry of source kinds."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable

import numpy as np


class Source(ABC):
    kind: str = "base"
    channel_order: str = "RGBA"  # byte order of video_frame(); "BGRA" is swizzled on the GPU for free

    def __init__(self, source_id: str, settings: dict[str, Any]):
        self.id = source_id
        self.settings = dict(settings)
        self.status = "ok"  # short human-readable state shown in the UI
        self.asleep = False  # set by the renderer while nothing on screen shows this source

    def start(self) -> None:
        """Open devices or spawn capture threads. Called on the render thread."""

    def stop(self) -> None:
        """Release everything start() opened."""

    def update(self, settings: dict[str, Any]) -> None:
        self.settings = dict(settings)

    def needs_new(self, settings: dict[str, Any]) -> bool:
        """True when these settings mean closing this source and opening a new one instead of update()
        (another device, say): the old one then closes off the render thread while the new one opens."""
        return False

    # stop() may wait (for a device, a thread, a file). The renderer closes removed sources on a helper thread
    # (core/retire.py) so it never waits for one; a kind whose stop() only sends a message sets this False.
    stop_may_wait = True

    # Sources nothing on screen shows are put to sleep by the renderer (see Engine._rest_sources): a
    # sleeping source does no work and holds no frames, and its texture is dropped. Kinds that can
    # come back quickly set `sleeps = True`. A sleeping source may never have been started.
    sleeps = False

    # Where the mix plays its sound now (set by the mixer): its tracks and whether you hear it; () while it's silent
    # (muted, or its blooms are off air). None: no mixer has it. A plugin that gives each sound once for all its
    # sources gives it once for each different answer, so a silent one never takes a sound from one that's heard.
    heard_on: tuple | None = None

    # (user 2026-12-05 "see it in the canvas so you can move it around") a plugin that shows nothing until something
    # happens: True while its last picture was painted.clear_frame (set by the engine). Build then shows its sample.
    idle = False
    # It never hands over a picture of its own (a sound, a sprig placed in a bloom): the render thread leaves it out of
    # each frame's round instead of asking 15 to 60 times a second.
    no_picture = False

    @classmethod
    def sample(cls, settings: dict[str, Any]) -> Any:
        """What it looks like when it shows (a premultiplied QImage, or an array in its channel_order), for its form's Preview and for Build while it is
        idle: painted on the window's thread, never sent to the stream. None: Build shows a plain stand-in."""
        return None

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        """The made-up platform events its right-click > Preview offers, as (id, label, platform): ("twitch:follow",
        "Follow", "twitch"). sample(settings, simulation=id) paints one; simulate(id) shows one on the leaf. []: it
        reacts to no Twitch, YouTube or Kick event, so there's no button."""
        return []

    @classmethod
    def film(cls, settings: dict[str, Any], simulation: str) -> Any:
        """A made-up event as it moves and sounds, for its form's Preview: an object with `seconds`, picture(t) (as
        sample() answers, painted on the window's thread) and sound() (48 kHz stereo float32 or None, made on a
        worker). None: the Preview shows sample(simulation=...) still and silent."""
        return None

    def simulate(self, simulation: str) -> bool:
        """Show a made-up event (simulations()) on this leaf now, as it would look: nothing is sent to a platform or
        chat, and no count, board or reward changes. False when it has no such simulation."""
        return False

    def sleep(self) -> None:
        """Stop working and let go of frames. Must not block: called on the render thread."""

    def wake(self) -> None:
        """Start again and send a fresh frame. Called on the render thread."""

    # Sources that draw their picture (text, a clock card) stay sharp at any size: the renderer tells them how
    # big they're shown (set_detail) and they draw that many pixels, while `size` (the layout box) stays the
    # same, so moving and resizing work as before. Pictures, cameras and videos don't: they have the pixels
    # they have.
    sharp = False
    # A source whose picture stays right while it sleeps (a text, a clock card): its texture is kept, and woken it
    # sends a picture only if something changed. Drawing them again on every bloom switch took 10-14 ms each on
    # the PC (2026-11-17 heavy run, "slowest local_time-1"). Its wake() must not ask for a fresh picture itself.
    keeps_picture = False
    detail = 1.0  # picture pixels drawn for each pixel of `size` (sharp sources)

    def set_detail(self, detail: float) -> None:
        """Draw `detail` picture pixels per pixel of `size` from the next frame on (sharp sources only).
        Called on the render thread when the biggest size it's shown at changes by a step (see
        render/engine.py shown_detail). A source that only draws when something changed must notice it."""
        self.detail = detail

    def set_hidden(self, hidden: bool) -> None:
        """Its eye in Build went off (True) or on again, while something on screen still places it.
        Called on the render thread when it changes, and again after each wake. A video pauses."""

    @property
    @abstractmethod
    def size(self) -> tuple[int, int]:
        """Current frame size in pixels (width, height)."""

    def video_frame(self) -> np.ndarray | None:
        """Newest frame as an H x W x 4 uint8 array in `channel_order`, or None to keep the last one.

        Called on the render thread once per tick. Must never block.
        """
        return None

    def audio_samples(self) -> np.ndarray | None:
        """Float32 samples (N x 2, 48 kHz) captured since the last call. Used from M6."""
        return None


_REGISTRY: dict[str, Callable[[str, dict[str, Any]], Source]] = {}
# Kinds made somewhere else: your own plugins' sources run in the plugin helper (app/plugin_helper.py), and
# create_source makes the stand-in that talks to it. source_class still gives the plugin's own class.
_ELSEWHERE: dict[str, Callable[[str, dict[str, Any]], Source]] = {}


def run_elsewhere(kind: str, factory: Callable[[str, dict[str, Any]], Source] | None) -> None:
    if factory is None:
        _ELSEWHERE.pop(kind, None)
    else:
        _ELSEWHERE[kind] = factory


def register(kind: str):
    def wrap(cls):
        cls.kind = kind
        _REGISTRY[kind] = cls
        return cls

    return wrap


def unregister_module(module: str) -> list[str]:
    """Forget the kinds a plugin module registered (when it's removed). Returns those kinds."""
    gone = [kind for kind, cls in _REGISTRY.items() if getattr(cls, "__module__", "") == module]
    for kind in gone:
        del _REGISTRY[kind]
        _ELSEWHERE.pop(kind, None)
    return gone


def create_source(kind: str, source_id: str, settings: dict[str, Any]) -> Source:
    import sprigcast.sources  # noqa: F401  (registers the built-in kinds)

    try:
        factory = _ELSEWHERE.get(kind) or _REGISTRY[kind]
    except KeyError:
        raise ValueError(f"unknown source kind {kind!r}") from None
    return factory(source_id, settings)


def known_kinds() -> list[str]:
    import sprigcast.sources  # noqa: F401

    return sorted(_REGISTRY)


def source_class(kind: str):
    """The class registered for `kind`, or None. Lets the UI read a kind's `label` and `defaults`."""
    found = _REGISTRY.get(kind)
    if found is None:  # (asked for every source twice a second and more: an import each time holds Python's lock)
        import sprigcast.sources  # noqa: F401

        found = _REGISTRY.get(kind)
    return found
