"""Messages between the UI and the engine. Both directions travel over queue.Queue."""

from __future__ import annotations

from dataclasses import dataclass

from sprigcast.core.scene import SceneCollection


# UI -> engine ---------------------------------------------------------------

@dataclass
class ReplaceCollection:
    """Send the whole scene collection after any edit. Simple, and cheap at this size."""

    collection: SceneCollection
    # Another garden (a garden switch): its blooms are cut to, nothing of the old garden is drawn after (a fade-out
    # of the old bloom read its leaf ids in the new garden, and woke that garden's pages: PC, 0.6 build 5).
    another_garden: bool = False
    # The id of a plugin whose open settings are tried on the canvas in this copy, before Save ("" = none).
    draft: str = ""


@dataclass
class UpdateSourceSettings:
    """New settings for a few sources, nothing else changed (a plugin's hotkey: a stream timer started, a death
    counted). A whole collection for that cost the window 544 ms on the PC (2026-11-18) and the stream ~440 frames."""

    settings: dict[str, dict]  # source id -> its settings now


@dataclass
class SwitchBlooms:
    """Only the blooms on air changed (a switch): the engine's own copy takes them. A whole collection for a switch
    had the engine compare every source's settings in the switch frame ("commands 31.4 ms", PC live 2026-11-21)."""

    active_scenes: dict[str, str]  # canvas id -> the bloom on air there


@dataclass
class Shutdown:
    pass


# Engine -> UI ---------------------------------------------------------------

@dataclass
class Stats:
    fps: float
    render_ms: float  # average time to draw and read back all canvases in one tick
    dropped_ticks: int  # ticks skipped because rendering fell a whole frame or more behind
    readbacks: float = 0.0  # canvases copied from the GPU per second (previews + outputs)
    # The native engine slowed the previews to this many pictures a second so the stream keeps every frame (its
    # frame budget); 0 = previews at full speed. A safeguard working, not a problem.
    preview_fps: int = 0


@dataclass
class SourceInfo:
    """Sent once a second: each source's current frame size and a short status line."""

    sizes: dict[str, tuple[int, int]]
    statuses: dict[str, str]
    # Plugins with nothing to show right now (a Clear picture), whatever their status says ("waiting for an
    # alert"): Build shows their samples there. Only "ok" ones were marked idle before, so Alerts, Chat Walkers,
    # Critter Catch, Emote Wall and Punishments showed nothing in Build (Dew's app sweep, 12-08).
    idle: frozenset = frozenset()
    # Sources the engine has asleep (not pulled: nothing on air or in a bloom on view shows them). Their idle above
    # is whatever it was when they last drew, so a plugin that never woke wasn't idle and Build drew only an empty
    # box for it (Break & End Guard on Horizontal, Dew build 19).
    asleep: frozenset = frozenset()
    # Sources that haven't drawn a picture of their own since they opened (only empty ones, or none yet): their size
    # is a stand-in (a plugin card's start width), not their card's. Places aren't moved for it: on every start a Mac
    # measured five cards at their stand-in width before T Plugins drew them, and Hydration (x 320 to 216) and
    # Streamer Punishments (x 320 to 0) stayed moved for good (Maple, build 19).
    unmeasured: frozenset = frozenset()


@dataclass
class AudioLevels:
    """About 15 times a second: (peak, RMS) in dBFS per audio source id, plus "master"."""

    levels: dict[str, tuple[float, float]]


@dataclass
class EngineError:
    message: str
    graphics: bool = False  # the GPU compositor couldn't start: the message says what to do
