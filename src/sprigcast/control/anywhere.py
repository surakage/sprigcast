"""Control From Anywhere: what a phone linked through the away relay may do, and how its messages are sealed.

(User 2027-01-01, Honeysuckle's thread: "Then start it", "All of the suggestions", phase 1 "Looks good".) A paired
phone with Control From Anywhere on (Tools > Phone & Guests > Your Phones, off to start) reaches SprigCast over any
network through away.slothbloom.com. The relay only forwards sealed frames: it can't read them, keeps nothing, and
the room's name comes from the key, so it can't be guessed.

The key: 32 random bytes per phone, made by this PC and handed over on the home link (phone.anywhere, home network
only) or inside the Sign In a Phone code's QR (…/p#CODE.KEY, the account service never sees KEY). Kept with the
Control API's secrets (secret_store), never in a setting file or a log.

Sealing, standard library only (the PC has no AES on every platform; account.py does the same):

    enc, mac  = HMAC-SHA256(key, "sca-enc"), HMAC-SHA256(key, "sca-mac")
    frame     = "SCA1" | dir (1 byte: P from the PC, F from the phone) | counter (8 bytes, big end) | body | tag
    body      = text XOR keystream, keystream block i = HMAC-SHA256(enc, dir | counter | i)
    tag       = HMAC-SHA256(mac, everything before it)

Each side counts its own frames from 1 and never repeats a counter for a key: the opener refuses a counter it has
seen (a window of the last 64) and anything older, so a frame can't be played again. The phone (Dart) does the
same with package:crypto's Hmac.

What an away phone may do is an allow-list, checked before the action runs: anything not named here is refused,
whatever it asks. Going live, ending the stream and stopping a recording need "held": true, which the phone sends
only after its one-second hold (Petal's drawings, approved 2027-01-01 05:12Z).
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass, field

MAGIC = b"SCA1"
FROM_PC, FROM_PHONE = b"P", b"F"
KEY_BYTES = 32
TAG_BYTES = 32
HEAD_BYTES = len(MAGIC) + 1 + 8
MOST_FRAME = 1_048_576  # the relay's own cap; a bigger one is refused here too
WINDOW = 64

ALLOWED, NEEDS_HOLD, HOME_ONLY = "allowed", "hold", "home only"

# Safe away from home (Root's list, 2026-12-20, and the plan's Safety table)
_ALLOWED_PREFIXES = ("break.", "end.", "timer.", "countdown.", "wordbloom.", "walkers.", "media.", "away.",
                     "poll.", "prediction.", "giveaway.", "roll.", "bet.")
_ALLOWED = frozenset({
    "bloom.show", "bloom.shown", "bloom.current", "blooms.list",
    "sound.mute", "sound.toggle", "sound.volume", "sounds.list",
    "hotkey.run", "hotkey.list", "stream.marker", "stream.status", "record.status", "record.pause",
    "record.resume", "record.togglePause", "record.toggle_pause", "record.chapter", "record.start",
    "item.show", "item.hide", "item.toggle", "items.list", "item.status",
    "sprig.state", "sprigs.list", "group.state", "groups.list",
    "phone.cameras", "phone.tally", "phone.log",
    "app.info", "app.stats", "app.protocol", "app.actions",
    "places.list", "places.status", "places.names", "places.ready",
    "reward.pause", "reward.resume", "reward.toggle", "rewards.list",
    "sprouts.run", "sprouts.list", "sprouts.stop",
    "plugins.enabled", "plugins.list", "viewers.counts", "details.get", "details.categories",
})
_NEEDS_HOLD = frozenset({"stream.start", "stream.stop", "stream.toggle", "record.stop", "record.toggle",
                         "place.bandwidth_test"})
# Never away, even when a list above would match (files or pictures leaving the PC, secrets, setup)
_NEVER_PREFIXES = ("screenshot.", "away.settings", "phone.streamKeys", "phone.cameraKey", "phone.link", "phone.away",
                   "phone.anywhere", "automod.", "chatbot.", "places.", "place.set", "app.broadcast",
                   "app.checkUpdates", "app.optimize", "source.", "filter.", "garden.", "path.", "leaf.record",
                   "clip.save", "chat.")


def rule(name: object) -> str:
    """ALLOWED, NEEDS_HOLD or HOME_ONLY for one action name, as an away phone asks it."""
    if not isinstance(name, str) or not name:
        return HOME_ONLY
    if name in _NEEDS_HOLD:
        return NEEDS_HOLD
    if name in _ALLOWED:
        return ALLOWED
    if name.startswith(_NEVER_PREFIXES):
        return HOME_ONLY
    if name.startswith(_ALLOWED_PREFIXES):
        return ALLOWED
    return HOME_ONLY


def refusal(message: dict) -> dict | None:
    """The answer to a message an away phone may not run (None when every action in it may run)."""
    steps = message.get("steps") if isinstance(message.get("steps"), list) else None
    asks = [step for step in steps if isinstance(step, dict) and "do" in step] if steps is not None else [message]
    for ask in asks:
        if "do" not in ask:
            continue
        kind = rule(ask.get("do"))
        if kind == HOME_ONLY:
            return {"id": message.get("id"), "ok": False,
                    "error": {"code": "home_only", "message": "That only works on your home network."}}
        if kind == NEEDS_HOLD and ask.get("held") is not True:
            return {"id": message.get("id"), "ok": False,
                    "error": {"code": "needs_hold", "message": "Hold the button to do that."}}
    return None


def _keys(key: bytes) -> tuple[bytes, bytes]:
    if len(key) != KEY_BYTES:
        raise ValueError("an away key is 32 bytes")
    return (hmac.new(key, b"sca-enc", hashlib.sha256).digest(), hmac.new(key, b"sca-mac", hashlib.sha256).digest())


def _stream(enc: bytes, head: bytes, size: int) -> bytes:
    out = bytearray()
    block = 0
    while len(out) < size:
        out += hmac.new(enc, head + struct.pack(">I", block), hashlib.sha256).digest()
        block += 1
    return bytes(out[:size])


def seal(key: bytes, direction: bytes, counter: int, text: str) -> bytes:
    """One frame for the relay."""
    if direction not in (FROM_PC, FROM_PHONE) or counter < 1:
        raise ValueError("direction P or F and a counter from 1")
    enc, mac = _keys(key)
    head = direction + struct.pack(">Q", counter)
    raw = text.encode("utf-8")
    body = bytes(a ^ b for a, b in zip(raw, _stream(enc, head, len(raw))))
    frame = MAGIC + head + body
    return frame + hmac.new(mac, frame, hashlib.sha256).digest()


@dataclass
class Opener:
    """Opens the other side's frames for one key, refusing a counter it has already seen."""

    key: bytes
    direction: bytes  # the side whose frames this opens (FROM_PHONE on the PC)
    highest: int = 0
    seen: set[int] = field(default_factory=set)

    def open(self, frame: bytes) -> str | None:
        """The text, or None for a frame that isn't sealed with this key, is from the wrong side or was replayed."""
        if not isinstance(frame, (bytes, bytearray)) or not HEAD_BYTES + TAG_BYTES <= len(frame) <= MOST_FRAME:
            return None
        frame = bytes(frame)
        if frame[:4] != MAGIC or frame[4:5] != self.direction:
            return None
        enc, mac = _keys(self.key)
        if not hmac.compare_digest(frame[-TAG_BYTES:], hmac.new(mac, frame[:-TAG_BYTES], hashlib.sha256).digest()):
            return None
        counter = struct.unpack(">Q", frame[5:HEAD_BYTES])[0]
        if counter < 1 or counter in self.seen or counter <= self.highest - WINDOW:
            return None
        head, body = frame[4:HEAD_BYTES], frame[HEAD_BYTES:-TAG_BYTES]
        try:
            text = bytes(a ^ b for a, b in zip(body, _stream(enc, head, len(body)))).decode("utf-8")
        except UnicodeDecodeError:
            return None
        self.seen.add(counter)
        if counter > self.highest:
            self.highest = counter
            self.seen = {c for c in self.seen if c > self.highest - WINDOW}
        return text


def room(key: bytes) -> str:
    """The relay room's name, made from the key (HMAC, so the relay never sees the key)."""
    return hmac.new(key, b"room", hashlib.sha256).hexdigest()[:32]
