"""Viewers' voices from the Twitch extension's Face & Voice page (user 2026-12-29, Heather's office): a viewer puts
a voice on the streamer for a while. Plain voices are free, the rest cost Bits; the streamer sets each price and
turns the whole thing on (it starts off).

    extension_view(now)                -> what the page shows
    extension_pick(key, name, voice)   -> (ok, words): a free voice
    extension_boosts()                 -> [[id, label, Bits]]: the ones for Bits
    extension_boost(key, name, voice)  -> (played, words): Bits were used for one
    gift(event)                        -> the voice a TikTok gift put on (None: no voice names that gift)

(user 2026-12-30 "make all things that might benefit from gifts be integrated with tiktok", optional) a voice can
also name a TikTok gift, heard through TikFinity (its app runs on Windows only, so only there is it offered): sending
it puts that voice on while Viewers Change Your Voice is on (off stops gifts too). A streak ("Rose ×10") is one
voice.

All of them go through voice.set (voice_actions): one voice at a time, the next ones wait their turn, on the mic the
voice changer is linked to. A voice that can't run isn't played, and the extension keeps the Bits' worth for later.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

from sprigcast import voice_actions
from sprigcast.core import voices

log = logging.getLogger(__name__)

KIND = "voice"
SETTINGS = "voices/viewers"  # QSettings: {"on", "seconds", "bits": {voice id: Bits}, "gifts": {voice id: gift}}
GIFTS_ON = sys.platform == "win32"
FREE = ("deep", "high", "kid", "giant", "tiny", "whisper", "echo_echo")  # plain ones (user 2026-12-29)
LEFT_OUT = ("clear",)  # Clear Voice tidies the mic: not something to put on someone
BITS = 50  # the rest, unless the streamer says otherwise
PRICES = (0, 25, 50, 100, 250, 500)  # Twitch only sells a price that has a product: the extension's boost-25 to 500
MOST_BITS = PRICES[-1]


def nearest(bits: int) -> int:
    """The price Twitch can sell that is closest (a tie goes to the lower one)."""
    return min(PRICES, key=lambda p: (abs(p - bits), p))
DEFAULTS: dict[str, Any] = {"on": False, "seconds": 30, "bits": {}, "gifts": {}}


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
    gifts = found.get("gifts") if isinstance(found.get("gifts"), dict) else {}
    return {"on": found.get("on") is True, "seconds": int(min(high, max(low, seconds))),
            "bits": {k: nearest(v) for k, v in bits.items()
                     if k in voices.BY_ID and isinstance(v, int) and not isinstance(v, bool)},
            "gifts": {k: v.strip().lower() for k, v in gifts.items()
                      if k in voices.BY_ID and k not in LEFT_OUT and isinstance(v, str) and v.strip()}}


def save(settings: dict[str, Any]) -> None:
    from PySide6.QtCore import QSettings

    QSettings().setValue(SETTINGS, json.dumps({"on": settings.get("on") is True,
                                               "seconds": settings.get("seconds", DEFAULTS["seconds"]),
                                               "bits": dict(settings.get("bits") or {}),
                                               "gifts": dict(settings.get("gifts") or {})}))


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


def gift(event, settings: dict[str, Any] | None = None) -> str | None:
    """A TikTok gift a voice names puts it on (the first on the page, when several name it): the voice's id, or None
    when none names it. One that can't go on (this viewer's is still waiting, too many waiting) is thanked in TikTok chat."""
    if not GIFTS_ON or getattr(event, "platform", "") != "tiktok" or getattr(event, "kind", "") != "cheer":
        return None
    settings = settings if settings is not None else load()
    if not settings["on"]:  # (Petal) the switch above the gift boxes stops them too
        return None
    sent = str(getattr(event, "reward", "") or "").rsplit(" ×", 1)[0].strip()
    from sprigcast.chat import tikfinity

    key = tikfinity.gift_key(sent)
    # (Peony: a paid gift is never left to chance) the first voice on the page that names it
    names = [v.id for v in offered() if key and tikfinity.gift_key(settings["gifts"].get(v.id, "")) == key]
    if not names:
        return None
    from sprigcast import community

    if community.ignored_event(event):
        return None
    ref = str(getattr(event, "id", "") or "")
    if ref and ref in _GIFTS_SEEN:
        return None
    if ref:
        if len(_GIFTS_SEEN) > 2000:
            _GIFTS_SEEN.clear()
        _GIFTS_SEEN.add(ref)
    voice_id, viewer = names[0], str(getattr(event, "user", "") or "")
    ok, words = _play(viewer, voice_id, settings)
    name = voices.BY_ID[voice_id].name
    _tiktok_say(f"{viewer} gave the streamer {name}!" if ok else
                f"{viewer}, thanks for the {sent}! {name} couldn't go on: {words.rstrip('.')}.")
    return voice_id if ok else None


_GIFTS_SEEN: set[str] = set()


def _tiktok_say(text: str) -> None:
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, ("tiktok",))
    except Exception:  # noqa: BLE001 - a line that can't go is only a line
        log.debug("voices: a TikTok line couldn't go", exc_info=True)


def _heard(event) -> None:
    try:
        gift(event)
    except Exception:  # noqa: BLE001
        log.debug("voices: a TikTok gift couldn't be read", exc_info=True)


def listen() -> None:
    """Hear TikTok gifts (once, as SprigCast starts: only on Windows, where TikFinity runs)."""
    if GIFTS_ON:
        from sprigcast.events import EVENTS

        EVENTS.listen(_heard)
