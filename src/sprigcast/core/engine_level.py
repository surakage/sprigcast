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


def short_test() -> tuple[float, float]:
    """How quick this computer is, by doing: (ms one thread takes to put 200,000 numbers in order, GB of memory copied a
    second), the best of three. The level goes by the number of threads and the memory, and says "light" for a quick
    four-thread laptop and "balanced" for a slow eight-thread one. For now it is only said in the log, so reports show
    which numbers go with a computer that keeps up; nothing is decided by it yet. Numpy does the work without holding
    Python's lock, about 60 ms of one thread in all on a cloud machine."""
    import time

    import numpy as np

    numbers = np.random.default_rng(7).random(200_000, dtype=np.float32)
    block = np.ones(16 << 20, np.uint8)
    there = np.empty_like(block)
    sort_ms = copy_s = float("inf")
    np.copyto(there, block)  # (its pages are there before it is timed)
    for _ in range(3):
        began = time.perf_counter()
        np.argsort(numbers, kind="stable")  # (plain code on every processor: np.sort is 20x quicker on some)
        half = time.perf_counter()
        np.copyto(there, block)
        copy_s = min(copy_s, time.perf_counter() - half)
        sort_ms = min(sort_ms, 1000 * (half - began))
    return sort_ms, block.nbytes / 1e9 / max(copy_s, 1e-9)


def say_test() -> None:
    """The short test's numbers, in the log. SPRIGCAST_NO_SHORT_TEST=1 leaves it out."""
    if os.environ.get("SPRIGCAST_NO_SHORT_TEST") == "1":
        return
    try:
        sort_ms, copy = short_test()
    except Exception as exc:  # noqa: BLE001 (a measurement only)
        log.info("Sapwood engine: short test failed: %s", exc)
        return
    log.info("Sapwood engine: short test: one thread sorts in %.1f ms, memory copies %.1f GB a second", sort_ms, copy)
