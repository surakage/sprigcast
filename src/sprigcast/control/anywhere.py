"""Control From Anywhere: what a phone linked through the away relay may do, and how its messages are sealed.

(User 2027-01-01, Honeysuckle's thread: "Then start it", "All of the suggestions", phase 1 "Looks good".) A paired
phone with Control From Anywhere on (Tools > Phone & Guests > Your Phones, off to start) reaches SprigCast over any
network through away.slothbloom.com. The relay only forwards sealed frames: it can't read them, keeps nothing, and
the room's name comes from the key, so it can't be guessed.

The key: 32 random bytes per phone, made by this PC and handed over on the home link (phone.anywhere, home network
only) or inside the Sign In a Phone code's QR (…/p#CODE.KEY, the account service never sees KEY). Kept with the
Control API's secrets (secret_store), never in a setting file or a log.

Names (integrations/away-link/README.md): HKDF-SHA256 of the secret, salt "sprigcast-away-v1": info "room" (hex, the
room's name), "pc" and "phone" (the two Bearer tokens), "seal" (the key every frame and alert note is sealed with).

Sealing: ChaCha20-Poly1305 (RFC 8439, written here in plain Python: the PC ships no crypto library; the phone
uses CryptoKit's ChaChaPoly or package:cryptography). A standard cipher, so no export paperwork for the iPhone app.

    hello  "SCA2" "H" dir | nonce (12 random) | sealed 16 random bytes        key: the seal key
    data   "SCA2" "D" dir | counter (8, big end) | sealed text               key: the session key
           session key = HKDF(seal key, "session" | the PC's random | the phone's random), nonce = dir x4 | counter
    alert  base64url(nonce (12 random) | sealed {"k", "d", "at"})            key: HKDF(secret, "alert")

Each connection starts with both sides' hellos, so each has its own key and counts from 1 safely. The opener
refuses a counter it has seen (a window of the last 64) and anything older, so a frame can't be played again.
dir is P from the PC, F from the phone; the header is the cipher's extra data.

What an away phone may do is an allow-list, checked before the action runs: anything not named here is refused,
whatever it asks. Going live, ending the stream and stopping a recording need "held": true, which the phone sends
only after its one-second hold (Petal's drawings, approved 2027-01-01 05:12Z).
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass, field

MAGIC = b"SCA2"
FROM_PC, FROM_PHONE = b"P", b"F"
KEY_BYTES = 32
TAG_BYTES = 16
HEAD_BYTES = len(MAGIC) + 2 + 8
MOST_FRAME = 1_048_576  # the relay's own cap; a bigger one is refused here too
WINDOW = 64

ALLOWED, NEEDS_HOLD, HOME_ONLY = "allowed", "hold", "home only"

# Safe away from home (Root's list, 2026-12-20, and the plan's Safety table)
_ALLOWED_PREFIXES = ("break.", "end.", "timer.", "countdown.", "wordbloom.", "walkers.", "media.", "away.",
                     "poll.", "prediction.", "giveaway.", "roll.", "bet.")
_ALLOWED = frozenset({
    "bloom.show", "bloom.shown", "bloom.current", "blooms.list",
    "sound.mute", "sound.toggle", "sound.volume", "sounds.list",
    "hotkey.list", "stream.marker", "stream.status", "record.status", "record.pause",
    "record.resume", "record.togglePause", "record.toggle_pause", "record.chapter", "record.start",
    "item.show", "item.hide", "item.toggle", "items.list", "item.status",
    "sprig.state", "sprigs.list", "group.state", "groups.list",
    "phone.cameras", "phone.tally", "phone.log",
    "app.info", "app.stats", "app.protocol", "app.actions",
    "places.list", "places.status", "places.names", "places.ready",
    "reward.pause", "reward.resume", "reward.toggle", "rewards.list",
    "sprouts.list", "sprouts.stop",
    "plugins.enabled", "plugins.list", "viewers.counts", "details.get", "details.categories",
    # Phase 2, full chat through the PC (the phone never holds platform sign-ins; YouTube sends use the shared allowance)
    "chat.send", "chat.recent", "chat.status", "chat.delete", "chat.timeout", "chat.unban", "chat.pin",
    "chat.unpin", "chat.checkNow", "chat.modes.get", "chat.modes.set",
    # Phase 2, approvals (Needs You) and what plays
    "memes.show", "memes.skip", "tts.skip", "tts.pause", "tts.resume", "bingo.get", "bingo.mark",
    "needs.list", "needs.allow", "needs.skip", "peek.get", "handoff.cancel",
    # Key lights (Petal Phone's approved README: "Lights works from anywhere")
    "lights.list", "lights.set", "lights.color",
    # Phone Alerts' switches (turning a noisy alert off while away is when it's wanted, Briar)
    "alerts.settings",
})
_NEEDS_HOLD = frozenset({"stream.start", "stream.stop", "stream.toggle", "record.stop", "record.toggle",
                         "place.bandwidth_test", "chat.ban", "chat.clear", "handoff.start"})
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


# A hotkey does what its id says (app/hotkeys.py): each is judged like the action it stands for (Cedar: a hotkey
# for Start Stream or Screenshot must not slip past the hold or the home-only list). Sprouts run scripts: home only.
_HOTKEY_HOLD = frozenset({"toggle_stream", "toggle_record"})
_HOTKEY_ALLOWED = frozenset({"pause_record", "chapter_mark", "mute_all", "away_toggle"})
_HOTKEY_ALLOWED_PREFIXES = ("scene:", "sound:", "media:", "state:", "stand-by:")


def hotkey_rule(hotkey: object) -> str:
    if not isinstance(hotkey, str) or not hotkey:
        return HOME_ONLY
    if hotkey in _HOTKEY_HOLD:
        return NEEDS_HOLD
    if hotkey in _HOTKEY_ALLOWED or hotkey.startswith(_HOTKEY_ALLOWED_PREFIXES):
        return ALLOWED
    return HOME_ONLY  # screenshot, save_replay, toggle_clips, toggle_mode, game:, plugins' own


def _ask_rule(ask: dict) -> str:
    if ask.get("do") == "hotkey.run":
        return hotkey_rule(ask.get("hotkey"))
    return rule(ask.get("do"))


def _no(message: dict, code: str, words: str) -> dict:
    return {"id": message.get("id"), "ok": False, "error": {"code": code, "message": words}}


def refusal(message: dict) -> dict | None:
    """The answer to a message an away phone may not run (None when every action in it may run). A message is one
    action ("do") or a flat list of steps, never both, and a step can't hold steps of its own (Cedar)."""
    home = "That only works on your home network."
    if "steps" in message:
        steps = message.get("steps")
        if "do" in message or not isinstance(steps, list) or \
                any(not isinstance(step, dict) or "steps" in step for step in steps):
            return _no(message, "home_only", home)
        asks = [step for step in steps if "do" in step]
    else:
        asks = [message] if "do" in message else []
    for ask in asks:
        kind = _ask_rule(ask)
        if kind == HOME_ONLY:
            return _no(message, "home_only", home)
        if kind == NEEDS_HOLD and ask.get("held") is not True:
            return _no(message, "needs_hold", "Hold the button to do that.")
    return None


# ChaCha20-Poly1305 (RFC 8439), plain Python: the PC ships no crypto library, and Apple's CryptoKit (ChaChaPoly),
# Dart's package:cryptography and Android all have it, so the phone needs nothing of our own.

_MASK = 0xFFFFFFFF


def _rotl(v: int, c: int) -> int:
    return ((v << c) & _MASK) | (v >> (32 - c))


def _block(key_words: tuple, counter: int, nonce_words: tuple) -> bytes:
    state = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574, *key_words, counter & _MASK, *nonce_words]
    x = list(state)
    for _ in range(10):
        for a, b, c, d in ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
                           (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14)):
            x[a] = (x[a] + x[b]) & _MASK; x[d] = _rotl(x[d] ^ x[a], 16)
            x[c] = (x[c] + x[d]) & _MASK; x[b] = _rotl(x[b] ^ x[c], 12)
            x[a] = (x[a] + x[b]) & _MASK; x[d] = _rotl(x[d] ^ x[a], 8)
            x[c] = (x[c] + x[d]) & _MASK; x[b] = _rotl(x[b] ^ x[c], 7)
    return struct.pack("<16I", *((x[i] + state[i]) & _MASK for i in range(16)))


_BIG = 256  # bytes from which every block is worked out at once with numpy


def _stream_np(key: bytes, counter: int, nonce: bytes, blocks: int):
    """The key stream of many blocks at once: the same sums as _block(), a column a block. Sealing runs on the
    window's thread, and 40 KB (the last 50 chat lines) took about 50 ms a block at a time."""
    import numpy as np

    start = np.empty((16, blocks), dtype=np.uint32)
    start[:4] = np.array([0x61707865, 0x3320646E, 0x79622D32, 0x6B206574], dtype=np.uint32)[:, None]
    start[4:12] = np.frombuffer(key, dtype="<u4")[:, None]
    start[12] = (np.arange(blocks, dtype=np.uint64) + counter).astype(np.uint32)
    start[13:] = np.frombuffer(nonce, dtype="<u4")[:, None]
    a, b, c, d = (start[i:i + 4].copy() for i in (0, 4, 8, 12))

    def turn(v, n):
        return (v << np.uint32(n)) | (v >> np.uint32(32 - n))

    def quarters(a, b, c, d):
        a = a + b; d = turn(d ^ a, 16)
        c = c + d; b = turn(b ^ c, 12)
        a = a + b; d = turn(d ^ a, 8)
        c = c + d; b = turn(b ^ c, 7)
        return a, b, c, d

    for _ in range(10):
        a, b, c, d = quarters(a, b, c, d)  # the columns, then the diagonals
        a, b, c, d = quarters(a, b[[1, 2, 3, 0]], c[[2, 3, 0, 1]], d[[3, 0, 1, 2]])
        b, c, d = b[[3, 0, 1, 2]], c[[2, 3, 0, 1]], d[[1, 2, 3, 0]]
    return (np.concatenate((a, b, c, d)) + start).T.astype("<u4")


def chacha20(key: bytes, counter: int, nonce: bytes, data: bytes) -> bytes:
    if len(data) >= _BIG:
        import numpy as np

        stream = _stream_np(key, counter, nonce, -(-len(data) // 64)).tobytes()
        return (np.frombuffer(data, np.uint8) ^ np.frombuffer(stream, np.uint8, len(data))).tobytes()
    key_words, nonce_words = struct.unpack("<8I", key), struct.unpack("<3I", nonce)
    out = bytearray(len(data))
    for i in range(0, len(data), 64):
        stream = _block(key_words, counter + i // 64, nonce_words)
        chunk = data[i:i + 64]
        out[i:i + len(chunk)] = (int.from_bytes(chunk, "little") ^ int.from_bytes(stream[:len(chunk)], "little")
                                 ).to_bytes(len(chunk), "little")
    return bytes(out)


def poly1305(key: bytes, msg: bytes) -> bytes:
    r = int.from_bytes(key[:16], "little") & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:], "little")
    p, acc = (1 << 130) - 5, 0
    for i in range(0, len(msg), 16):
        acc = (acc + int.from_bytes(msg[i:i + 16] + b"\x01", "little")) * r % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")


def _pad16(n: int) -> bytes:
    return b"\x00" * (-n % 16)


def aead_seal(key: bytes, nonce: bytes, plain: bytes, aad: bytes = b"") -> bytes:
    """ChaCha20-Poly1305: the cipher text with its 16-byte tag after it."""
    mac_key = chacha20(key, 0, nonce, b"\x00" * 32)
    cipher = chacha20(key, 1, nonce, plain)
    tag = poly1305(mac_key, aad + _pad16(len(aad)) + cipher + _pad16(len(cipher))
                   + struct.pack("<QQ", len(aad), len(cipher)))
    return cipher + tag


def aead_open(key: bytes, nonce: bytes, sealed: bytes, aad: bytes = b"") -> bytes | None:
    if len(sealed) < 16:
        return None
    cipher, tag = sealed[:-16], sealed[-16:]
    mac_key = chacha20(key, 0, nonce, b"\x00" * 32)
    want = poly1305(mac_key, aad + _pad16(len(aad)) + cipher + _pad16(len(cipher))
                    + struct.pack("<QQ", len(aad), len(cipher)))
    if not hmac.compare_digest(tag, want):
        return None
    return chacha20(key, 1, nonce, cipher)


# Frames -------------------------------------------------------------------------------------------------------

HELLO, DATA = b"H", b"D"


def hello_frame(seal_key: bytes, direction: bytes, side_random: bytes) -> bytes:
    """A side's fresh 16 random bytes for this connection, sealed with the seal key and a random nonce."""
    import os

    nonce = os.urandom(12)
    head = MAGIC + HELLO + direction + nonce
    return head + aead_seal(seal_key, nonce, side_random, head)


def open_hello(seal_key: bytes, direction: bytes, frame: bytes) -> bytes | None:
    if len(frame) != len(MAGIC) + 2 + 12 + 16 + 16 or frame[:4] != MAGIC or frame[4:6] != HELLO + direction:
        return None
    head = frame[:18]
    got = aead_open(seal_key, frame[6:18], frame[18:], head)
    return got if got is not None and len(got) == 16 else None


def session_key(seal_key: bytes, pc_random: bytes, phone_random: bytes) -> bytes:
    """This connection's own key: both sides' fresh randoms mixed in, so counting from 1 is always safe (a crash,
    a restored backup or a reinstall can't repeat a nonce) and nothing from an older connection opens in this one."""
    return hkdf(seal_key, b"session" + pc_random + phone_random)


def _nonce(direction: bytes, counter: int) -> bytes:
    return direction * 4 + struct.pack(">Q", counter)


def seal(key: bytes, direction: bytes, counter: int, text: str) -> bytes:
    """One data frame, sealed with the connection's session key."""
    if direction not in (FROM_PC, FROM_PHONE) or counter < 1:
        raise ValueError("direction P or F and a counter from 1")
    head = MAGIC + DATA + direction + struct.pack(">Q", counter)
    return head + aead_seal(key, _nonce(direction, counter), text.encode("utf-8"), head)


@dataclass
class Opener:
    """Opens the other side's data frames for one connection's key, refusing a counter it has already seen."""

    key: bytes
    direction: bytes  # the side whose frames this opens (FROM_PHONE on the PC)
    highest: int = 0
    seen: set[int] = field(default_factory=set)

    def open(self, frame: bytes) -> str | None:
        """The text, or None for a frame that isn't sealed with this key, is from the wrong side or was replayed."""
        if not isinstance(frame, (bytes, bytearray)) or not HEAD_BYTES + TAG_BYTES <= len(frame) <= MOST_FRAME:
            return None
        frame = bytes(frame)
        if frame[:4] != MAGIC or frame[4:6] != DATA + self.direction:
            return None
        counter = struct.unpack(">Q", frame[6:HEAD_BYTES])[0]
        if counter < 1 or counter in self.seen or counter <= self.highest - WINDOW:
            return None
        plain = aead_open(self.key, _nonce(self.direction, counter), frame[HEAD_BYTES:], frame[:HEAD_BYTES])
        if plain is None:
            return None
        try:
            text = plain.decode("utf-8")
        except UnicodeDecodeError:
            return None
        self.seen.add(counter)
        if counter > self.highest:
            self.highest = counter
            self.seen = {c for c in self.seen if c > self.highest - WINDOW}
        return text


def seal_alert(secret: bytes, kind: str, details: dict, at: int) -> str:
    """An alert for the notification (base64url): its kind and details only, never words, so the phone writes them
    in its own language (Poppy). Its own key (HKDF info "alert") and a random nonce each, because alerts arrive
    late, out of order and one by one in the phone's notification code."""
    import base64
    import json
    import os

    nonce = os.urandom(12)
    plain = json.dumps({"k": kind, "d": dict(details or {}), "at": int(at)}, separators=(",", ":")).encode("utf-8")
    raw = nonce + aead_seal(hkdf(secret, b"alert"), nonce, plain, b"SCA2alert")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def open_alert(secret: bytes, note: str) -> dict | None:
    import base64
    import json

    try:
        raw = base64.urlsafe_b64decode(note + "=" * (-len(note) % 4))
    except ValueError:
        return None
    plain = aead_open(hkdf(secret, b"alert"), raw[:12], raw[12:], b"SCA2alert") if len(raw) > 28 else None
    try:
        return json.loads(plain) if plain is not None else None
    except ValueError:
        return None


SALT = b"sprigcast-away-v1"


def hkdf(secret: bytes, info: bytes, size: int = 32) -> bytes:
    """HKDF-SHA256 (RFC 5869) with the relay's salt: the same names on the PC, the phone and in the room's README."""
    prk = hmac.new(SALT, secret, hashlib.sha256).digest()
    out, block, i = b"", b"", 1
    while len(out) < size:
        block = hmac.new(prk, block + info + bytes([i]), hashlib.sha256).digest()
        out += block
        i += 1
    return out[:size]


@dataclass(frozen=True)
class Names:
    """Everything one phone's link is made from its 32-byte secret (integrations/away-link/README.md)."""

    room: str  # 64 lowercase hex letters, the room's name in the URL
    pc_token: str  # base64url, the PC's Bearer token (the room keeps only its SHA-256)
    phone_token: str
    seal_key: bytes  # seals every relayed frame and alert note; never sent

    @property
    def pc_hash(self) -> str:
        return hashlib.sha256(self.pc_token.encode("ascii")).hexdigest()

    @property
    def phone_hash(self) -> str:
        return hashlib.sha256(self.phone_token.encode("ascii")).hexdigest()


def names(secret: bytes) -> Names:
    import base64

    def b64u(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    if len(secret) != KEY_BYTES:
        raise ValueError("a link secret is 32 bytes")
    return Names(room=hkdf(secret, b"room").hex(), pc_token=b64u(hkdf(secret, b"pc")),
                 phone_token=b64u(hkdf(secret, b"phone")), seal_key=hkdf(secret, b"seal"))


def room(secret: bytes) -> str:
    """The relay room's name, made from the secret (so the relay never sees it)."""
    return names(secret).room
