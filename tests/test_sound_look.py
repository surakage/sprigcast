"""A sound the engine reads itself is looked at in full only when its settings changed, and a few times a second in
between: a tester's weak PC spent 17 to 19% of a core looking at 7 unchanged sounds on every block (2026-12-27)."""

import pytest

from sprigcast import sprigcore
from sprigcast.audio import native_mixer as nm

pytestmark = pytest.mark.skipif(not sprigcore.available(), reason="libsprigcore isn't built here")


class Mic:
    kind = "audio_input"
    engine_reads_here = True
    audio_chain = None
    asleep = False

    def __init__(self, sid="mic"):
        self.id = sid
        self.settings = {"volume_db": 0.0, "tracks": ["stream", "recording"]}

    @property
    def gain(self):
        return 0.0 if self.settings.get("muted") else 10 ** (self.settings["volume_db"] / 20)

    def native_capture(self):
        return ("", False)

    def engine_captures(self, on):
        pass

    def read_block(self, n):
        raise AssertionError("the engine reads it")


class Capture:
    def direct(self, *a):
        pass

    def close(self):
        pass


@pytest.fixture
def mixer(monkeypatch):
    monkeypatch.delenv("SPRIGCAST_SOUND_LOOK_ALWAYS", raising=False)
    m = nm.NativeMixer(lambda levels: None)  # never started: its blocks are fed by hand
    monkeypatch.setattr(m._engine, "capture", lambda *a: Capture())
    sent = []
    real = m._engine.set_source
    monkeypatch.setattr(m._engine, "set_source", lambda sid, **s: (sent.append(s), real(sid, **s))[1])
    looks = []
    filters = m._filters
    monkeypatch.setattr(m, "_filters", lambda source, *a: (looks.append(source.id), filters(source, *a))[1])
    m.sent, m.looks = sent, looks
    yield m
    m._engine.close()


def test_an_unchanged_sound_is_looked_at_on_every_eighth_block_only(mixer):
    mixer.set_sources([Mic("a"), Mic("b")])
    mixer._feed(1)
    mixer.looks.clear()
    for _ in range(nm.LOOK_EVERY * 4):
        mixer._feed(1)
    assert sorted(mixer.looks) == ["a"] * 4 + ["b"] * 4
    assert not mixer.sent


@pytest.mark.parametrize("change, key, value", [
    (lambda s: s.update(muted=True), "gain", 0.0),
    (lambda s: s["tracks"].remove("stream"), "tracks", ("recording", "vod", "clean")),  # changed inside the list
    (lambda s: s.update(monitor=True), "monitor", True)])
def test_a_changed_setting_reaches_the_engine_on_the_next_block(mixer, change, key, value):
    mic = Mic()
    mixer.set_sources([mic])
    for _ in range(3):
        mixer._feed(1)
    change(mic.settings)
    mixer._feed(1)
    assert mixer.sent and mixer.sent[-1][key] == value


def test_a_bloom_switch_reaches_it_on_the_next_block(mixer):
    mixer.set_sources([Mic()])
    for _ in range(3):
        mixer._feed(1)
    mixer.bloom_out = frozenset({"mic"})
    mixer._feed(1)
    assert mixer.sent[-1]["bloom_out"] is True


def test_new_filters_and_a_capture_that_ended_are_seen_at_once(mixer):
    mic = Mic()
    mixer.set_sources([mic])
    mixer._feed(1)
    mixer._feed(1)
    mixer.looks.clear()
    mic.audio_chain = type("Chain", (), {"processors": []})()
    mixer._feed(1)
    assert mixer.looks == ["mic"]
    mixer._known[id(mic)].capture = None
    mixer.looks.clear()
    assert not mixer._as_it_was(mic, mixer._known[id(mic)])


def test_the_off_switch_looks_every_block(monkeypatch, mixer):
    mixer._look_always = True
    mixer.set_sources([Mic()])
    for _ in range(5):
        mixer._feed(1)
    assert mixer.looks == ["mic"] * 5


def test_every_sounds_engine_id_is_listed_once_until_one_comes_or_goes(mixer):
    """Made again for each filter chain at each look, the list took a sixth of the sound thread's Python on a garden like
    the user's Main (2027-01-01)."""
    a, b = Mic("a"), Mic("b")
    mixer.set_sources([a, b])
    mixer._feed(1)
    ids = mixer._engine_ids()
    assert set(ids) == {"a", "b"} and mixer._engine_ids() is ids
    mixer.set_sources([a, Mic("c")])
    mixer._feed(1)
    now = mixer._engine_ids()
    assert set(now) == {"a", "c"} and now["a"] == ids["a"] and now["c"] not in ids.values()
    assert set(mixer._engine_ids(pushed=False)) <= set(now)
