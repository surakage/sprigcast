"""Viewers' voices from the Twitch extension's Face & Voice page (user 2026-12-29, Heather's office): a viewer puts
a voice on the streamer for a while. Plain voices are free, the rest cost Bits; the streamer sets each price and
turns the whole thing on (it starts off).

    extension_view(now)                -> what the page shows
    extension_pick(key, name, voice)   -> (ok, words): a free voice
    extension_boosts()                 -> [[id, label, Bits]]: the ones for Bits
    extension_boost(key, name, voice)  -> (played, words): Bits were used for one

All of them go through voice.set (voice_actions): one voice at a time, the next ones wait their turn, on the mic the
voice changer is linked to. A voice that can't run isn't played, and the extension keeps the Bits' worth for later.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sprigcast import voice_actions
from sprigcast.core import voices

log = logging.getLogger(__name__)

KIND = "voice"
SETTINGS = "voices/viewers"  # QSettings: {"on", "seconds", "bits": {voice id: Bits}} as JSON
FREE = ("deep", "high", "kid", "giant", "tiny", "whisper", "echo_echo")  # plain ones (user 2026-12-29)
LEFT_OUT = ("clear",)  # Clear Voice tidies the mic: not something to put on someone
BITS = 50  # the rest, unless the streamer says otherwise
PRICES = (0, 25, 50, 100, 250, 500)  # Twitch only sells a price that has a product: the extension's boost-25 to 500
MOST_BITS = PRICES[-1]


def nearest(bits: int) -> int:
    """The price Twitch can sell that is closest (a tie goes to the lower one)."""
    return min(PRICES, key=lambda p: (abs(p - bits), p))
DEFAULTS: dict[str, Any] = {"on": False, "seconds": 30, "bits": {}}


def load() -> dict[str, Any]:
    from PySide6.QtCore import QSettings

    try:
        found = json.loads(str(QSettings().value(SETTINGS, "") or "{}"))
    except ValueError:
        found = {}
    found = found if isinstance(found, dict) else {}
    seconds = found.get("seconds", DEFAULTS["seconds"])
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        seconds = DEFAULTS["seconds"]
    low, high, _usual = voice_actions.SECONDS
    bits = found.get("bits") if isinstance(found.get("bits"), dict) else {}
    return {"on": found.get("on") is True, "seconds": int(min(high, max(low, seconds))),
            "bits": {k: nearest(v) for k, v in bits.items()
                     if k in voices.BY_ID and isinstance(v, int) and not isinstance(v, bool)}}


def save(settings: dict[str, Any]) -> None:
    from PySide6.QtCore import QSettings

    QSettings().setValue(SETTINGS, json.dumps({"on": settings.get("on") is True,
                                               "seconds": settings.get("seconds", DEFAULTS["seconds"]),
                                               "bits": dict(settings.get("bits") or {})}))


def offered() -> list[voices.Voice]:
    return [v for v in voices.BUILT_IN if v.id not in LEFT_OUT]


def price(voice_id: str, settings: dict[str, Any] | None = None) -> int:
    """A voice's Bits (0: free)."""
    settings = settings if settings is not None else load()
    return settings["bits"].get(voice_id, 0 if voice_id in FREE else BITS)


def extension_view(now: float, settings: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The page's data, or None while viewers' voices are off. now: the wall clock (time.time())."""
    settings = settings if settings is not None else load()
    if not settings["on"]:
        return None
    playing = voice_actions.playing()
    return {"voices": [[v.id, v.name, v.group, v.icon, v.color, price(v.id, settings)] for v in offered()],
            "on": [playing["id"], playing["by"], int(now + playing["left"])] if playing is not None else None,
            "waiting": playing["waiting"] if playing is not None else 0, "seconds": settings["seconds"]}


def _play(name: str, voice_id: str, settings: dict[str, Any]) -> tuple[bool, str]:
    from sprigcast.chat_actions import ActionError, _api_run

    voice = voices.BY_ID.get(voice_id)
    if voice is None or voice_id in LEFT_OUT:
        return False, "That voice isn't here."
    if voice_actions.waiting_for(name):
        return False, "Yours is still waiting."
    try:
        result = _api_run("voice.set", {"voice": voice_id, "seconds": float(settings["seconds"]), "by": name})
    except ActionError as err:
        return False, str(err)
    wait = float((result or {}).get("startsIn", 0.0))
    log.info("voices: %s from the extension, starts in %.0f s", voice_id, wait)
    return True, f"{voice.name} is on!" if wait < 1 else f"{voice.name} is on in {round(wait)} s."


def extension_pick(key: str, name: str, voice_id: str) -> tuple[bool, str]:
    """A viewer picked a free voice: (it went, words for the viewer)."""
    settings = load()
    if not settings["on"]:
        return False, "Voices aren't on right now."
    if voice_id in voices.BY_ID and voice_id not in LEFT_OUT and price(voice_id, settings) > 0:
        return False, "That voice is for Bits."
    return _play(name, voice_id, settings)


def extension_boosts(settings: dict[str, Any] | None = None) -> list[list]:
    """What the page offers for Bits: [[id, label, Bits]]."""
    settings = settings if settings is not None else load()
    if not settings["on"]:
        return []
    return [[v.id, f"{v.name} · {settings['seconds']}s", bits] for v in offered()
            if (bits := price(v.id, settings)) > 0]


def extension_boost(key: str, name: str, boost: str) -> tuple[bool, str]:
    """A viewer used Bits for `boost` (a voice's id): (played, words for the viewer). One that can't run isn't
    played, and the extension keeps it for them to use later with no more Bits."""
    settings = load()
    if not settings["on"]:
        return False, "Voices aren't on right now."
    return _play(name, boost, settings)
