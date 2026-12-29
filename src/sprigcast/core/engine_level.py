"""Sapwood, SprigCast's own engine: how much this computer can carry, decided in one place ("light", "balanced", "best").

The parts that do less on a slower computer (critter films, the window's checks for news, holiday effects, the
encoder's memory maps, Chat Walkers) each asked for themselves. They ask here now, so what sets the level can get
better (a short test, easing while live) without touching each of them. What Optimize picked for the streamer
(lowend.stored_tier) is their choice of settings and stays apart: this is about the computer.

SPRIGCAST_LEVEL=light, balanced or best says it for a run, to compare them on one computer."""

from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

LEVELS = ("light", "balanced", "best")
_said = ""


def asked() -> str:
    """The level asked for with SPRIGCAST_LEVEL, or ""."""
    value = os.environ.get("SPRIGCAST_LEVEL", "").strip().lower()
    return value if value in LEVELS else ""


def light() -> bool:
    """Whether the parts should do less here. Quick, from any thread; False when it can't be told."""
    try:
        from sprigcast.app import lowend

        return bool(lowend.weak_now())
    except Exception as exc:  # noqa: BLE001 (a check only)
        log.debug("engine level: %s", exc)
        return False


def level(codec: str = "") -> str:
    """The level, from the computer's own facts. `codec`: the video encoder it uses, once that is known ("best"
    needs one on the graphics card)."""
    if asked():
        return asked()
    if light():
        return "light"
    if not codec:
        return "balanced"
    try:
        from sprigcast.app import lowend

        return lowend.tier(lowend.pc_facts(codec))
    except Exception as exc:  # noqa: BLE001
        log.debug("engine level: %s", exc)
        return "balanced"


def say(codec: str = "") -> str:
    """The level, in the log when it is new, with what it was judged by."""
    global _said
    now = level(codec)
    if now != _said:
        _said = now
        try:
            from sprigcast.app import lowend

            facts = lowend.pc_facts(codec)
            by = f"{facts.threads} CPU threads, {facts.memory_gb:.0f} GB of memory, encoder {facts.codec}"
            weak = lowend.weak_reasons(facts)
        except Exception as exc:  # noqa: BLE001
            by, weak = f"the computer couldn't be read: {exc}", []
        log.info("Sapwood engine: %s level%s (%s%s)", now, ", asked for with SPRIGCAST_LEVEL" if asked() else "", by,
                 "; light because of " + ", ".join(weak) if weak and now == "light" else "")
    return now
