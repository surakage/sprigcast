"""Control From Anywhere: sealed frames and the away allow-list (control/anywhere.py)."""

import os

from sprigcast.control import anywhere as aw

KEY = bytes(range(32))


def test_a_sealed_frame_opens_once_and_only_with_its_key():
    frame = aw.seal(KEY, aw.FROM_PHONE, 1, '{"do": "bloom.show", "bloom": "BRB"}')
    assert b"bloom" not in frame  # the relay can't read it
    opener = aw.Opener(KEY, aw.FROM_PHONE)
    assert opener.open(frame) == '{"do": "bloom.show", "bloom": "BRB"}'
    assert opener.open(frame) is None  # played again
    assert aw.Opener(os.urandom(32), aw.FROM_PHONE).open(frame) is None
    assert aw.Opener(KEY, aw.FROM_PC).open(frame) is None  # the wrong side


def test_a_changed_byte_or_an_old_counter_is_refused():
    opener = aw.Opener(KEY, aw.FROM_PHONE)
    frame = bytearray(aw.seal(KEY, aw.FROM_PHONE, 5, "hello"))
    frame[15] ^= 1
    assert opener.open(bytes(frame)) is None
    assert opener.open(aw.seal(KEY, aw.FROM_PHONE, 200, "new")) == "new"
    assert opener.open(aw.seal(KEY, aw.FROM_PHONE, 100, "too old")) is None
    assert opener.open(aw.seal(KEY, aw.FROM_PHONE, 199, "late but fine")) == "late but fine"


def test_long_and_non_ascii_text_round_trips():
    text = "Away since 10:42 PM · é ñ 🌿 " * 300
    assert aw.Opener(KEY, aw.FROM_PC).open(aw.seal(KEY, aw.FROM_PC, 1, text)) == text


def test_the_allow_list():
    assert aw.rule("bloom.show") == aw.ALLOWED
    assert aw.rule("break.pause") == aw.ALLOWED
    assert aw.rule("away.start") == aw.ALLOWED
    assert aw.rule("stream.stop") == aw.NEEDS_HOLD
    for never in ("screenshot.take", "phone.streamKeys", "source.set", "automod.set", "places.list2",
                  "chat.send", "leaf.record", "clip.save", "made.up", "", None):
        assert aw.rule(never) == aw.HOME_ONLY


def test_refusals_cover_step_lists_and_the_hold():
    assert aw.refusal({"do": "bloom.show"}) is None
    assert aw.refusal({"id": 3, "do": "stream.stop"})["error"]["code"] == "needs_hold"
    assert aw.refusal({"do": "stream.stop", "held": True}) is None
    steps = {"id": 4, "steps": [{"do": "sound.mute"}, {"do": "screenshot.take"}]}
    assert aw.refusal(steps)["error"]["code"] == "home_only"


def test_the_room_name_comes_from_the_key():
    assert aw.room(KEY) == aw.room(bytes(KEY)) and aw.room(KEY) != aw.room(os.urandom(32))
    assert len(aw.room(KEY)) == 32
