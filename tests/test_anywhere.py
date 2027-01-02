"""Control From Anywhere: sealed frames and the away allow-list (control/anywhere.py)."""

import os

from sprigcast.control import anywhere as aw

KEY = bytes(range(32))


def test_chacha20_poly1305_matches_rfc_8439():
    key = bytes(range(0x80, 0xa0))
    nonce = bytes.fromhex("070000004041424344454647")
    aad = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
    plain = (b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, "
             b"sunscreen would be it.")
    sealed = aw.aead_seal(key, nonce, plain, aad)
    assert sealed[:16].hex() == "d31a8d34648e60db7b86afbc53ef7ec2"
    assert sealed[-16:].hex() == "1ae10b594f09e26a7e902ecbd0600691"
    assert aw.aead_open(key, nonce, sealed, aad) == plain
    assert aw.aead_open(key, nonce, sealed, b"other") is None


def _session():
    seal = aw.names(KEY).seal_key
    pc, phone = os.urandom(16), os.urandom(16)
    assert aw.open_hello(seal, aw.FROM_PC, aw.hello_frame(seal, aw.FROM_PC, pc)) == pc
    assert aw.open_hello(seal, aw.FROM_PC, aw.hello_frame(seal, aw.FROM_PHONE, phone)) is None
    return aw.session_key(seal, pc, phone)


def test_a_sealed_frame_opens_once_and_only_with_its_key():
    key = _session()
    frame = aw.seal(key, aw.FROM_PHONE, 1, '{"do": "bloom.show", "bloom": "BRB"}')
    assert b"bloom" not in frame  # the relay can't read it
    opener = aw.Opener(key, aw.FROM_PHONE)
    assert opener.open(frame) == '{"do": "bloom.show", "bloom": "BRB"}'
    assert opener.open(frame) is None  # played again
    assert aw.Opener(_session(), aw.FROM_PHONE).open(frame) is None  # another connection's key
    assert aw.Opener(key, aw.FROM_PC).open(frame) is None  # the wrong side


def test_a_changed_byte_or_an_old_counter_is_refused():
    key = _session()
    opener = aw.Opener(key, aw.FROM_PHONE)
    frame = bytearray(aw.seal(key, aw.FROM_PHONE, 5, "hello"))
    frame[20] ^= 1
    assert opener.open(bytes(frame)) is None
    assert opener.open(aw.seal(key, aw.FROM_PHONE, 200, "new")) == "new"
    assert opener.open(aw.seal(key, aw.FROM_PHONE, 100, "too old")) is None
    assert opener.open(aw.seal(key, aw.FROM_PHONE, 199, "late but fine")) == "late but fine"


def test_long_and_non_ascii_text_round_trips_quickly():
    import time
    key = _session()
    text = "Away since 10:42 PM · é ñ 🌿 " * 1200  # ~36 KB, a Peek picture's size
    began = time.perf_counter()
    frame = aw.seal(key, aw.FROM_PC, 1, text)
    assert aw.Opener(key, aw.FROM_PC).open(frame) == text
    assert time.perf_counter() - began < 2.0


def test_alert_notes_open_alone_and_only_with_the_secret():
    note = aw.seal_alert(KEY, "frames", {"what": "stream"}, 1798779600)
    assert "Twitch" not in note and len(note) < 2048
    assert aw.open_alert(KEY, note) == {"k": "frames", "d": {"what": "stream"}, "at": 1798779600}
    assert aw.open_alert(os.urandom(32), note) is None


def test_the_allow_list():
    assert aw.rule("bloom.show") == aw.ALLOWED
    assert aw.rule("break.pause") == aw.ALLOWED
    assert aw.rule("away.start") == aw.ALLOWED
    assert aw.rule("stream.stop") == aw.NEEDS_HOLD
    assert aw.rule("chat.send") == aw.rule("chat.timeout") == aw.ALLOWED
    assert aw.rule("chat.ban") == aw.rule("chat.clear") == aw.NEEDS_HOLD
    assert aw.rule("lights.set") == aw.rule("alerts.settings") == aw.ALLOWED and aw.rule("clip.save") == aw.HOME_ONLY
    for never in ("screenshot.take", "phone.streamKeys", "source.set", "automod.set", "places.list2",
                  "chat.announce", "chat.moderate", "leaf.record", "clip.save", "made.up", "", None):
        assert aw.rule(never) == aw.HOME_ONLY


def test_refusals_cover_step_lists_and_the_hold():
    assert aw.refusal({"do": "bloom.show"}) is None
    assert aw.refusal({"id": 3, "do": "stream.stop"})["error"]["code"] == "needs_hold"
    assert aw.refusal({"do": "stream.stop", "held": True}) is None
    steps = {"id": 4, "steps": [{"do": "sound.mute"}, {"do": "screenshot.take"}]}
    assert aw.refusal(steps)["error"]["code"] == "home_only"
    both = {"do": "screenshot.take", "steps": [{"do": "bloom.show"}]}
    nested = {"steps": [{"do": "bloom.show", "steps": [{"do": "screenshot.take"}]}]}
    for bad in (both, nested, {"steps": {"do": "screenshot.take"}}, {"steps": ["screenshot.take"]}):
        assert aw.refusal(bad)["error"]["code"] == "home_only"


def test_hotkeys_are_judged_by_what_they_do():
    assert aw.refusal({"do": "hotkey.run", "hotkey": "scene:bloom-2"}) is None
    assert aw.refusal({"do": "hotkey.run", "hotkey": "toggle_stream"})["error"]["code"] == "needs_hold"
    assert aw.refusal({"do": "hotkey.run", "hotkey": "toggle_stream", "held": True}) is None
    for home in ("screenshot", "save_replay", "game:cap-1", "plugin:thing", None):
        assert aw.refusal({"do": "hotkey.run", "hotkey": home})["error"]["code"] == "home_only"
    assert aw.rule("sprouts.run") == aw.HOME_ONLY


def test_the_room_name_comes_from_the_key():
    assert aw.room(KEY) == aw.room(bytes(KEY)) and aw.room(KEY) != aw.room(os.urandom(32))
    assert len(aw.room(KEY)) == 64


def test_hkdf_matches_rfc_5869_case_1():
    import hashlib, hmac
    ikm, salt = bytes([0x0b] * 22), bytes(range(13))
    info = bytes(range(0xf0, 0xfa))
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    okm, t, i = b"", b"", 1
    while len(okm) < 42:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest(); okm += t; i += 1
    assert okm[:42].hex().startswith("3cb25f25faacd57a90434f64d0362f2a")
    old = aw.SALT
    try:
        aw.SALT = salt
        assert aw.hkdf(ikm, info, 42) == okm[:42]
    finally:
        aw.SALT = old


def test_names_are_different_for_each_use():
    n = aw.names(KEY)
    assert len({n.room, n.pc_token, n.phone_token}) == 3 and len(n.seal_key) == 32
    assert n.pc_hash != n.phone_hash


def test_a_long_text_is_sealed_the_same_way_as_a_short_one():
    """From _BIG bytes every block is worked out at once; byte for byte what one block at a time gives."""
    nonce = b"P" * 12
    for size in (aw._BIG - 1, aw._BIG, aw._BIG + 1, 1000, 4096, 9999):
        data = os.urandom(size)
        slow = b"".join(aw.chacha20(KEY, 1 + i // 64, nonce, data[i:i + 64]) for i in range(0, size, 64))
        assert aw.chacha20(KEY, 1, nonce, data) == slow
    sealed = aw.aead_seal(KEY, nonce, data, b"head")
    assert aw.aead_open(KEY, nonce, sealed, b"head") == data


def test_what_an_away_phone_may_do_in_chat():
    for name in ("chat.send", "chat.recent", "chat.status", "chat.checkNow", "chat.delete", "chat.timeout", "chat.pin",
                 "chat.unpin", "chat.modes.get", "chat.modes.set", "poll.start", "poll.end", "poll.status"):
        assert aw.rule(name) == aw.ALLOWED, name
    assert aw.rule("chat.ban") == aw.rule("chat.clear") == aw.NEEDS_HOLD
    assert aw.rule("lights.set") == aw.rule("alerts.settings") == aw.ALLOWED and aw.rule("clip.save") == aw.HOME_ONLY
    for name in ("chat.announce", "chatbot.run", "automod.rules"):
        assert aw.rule(name) == aw.HOME_ONLY, name
