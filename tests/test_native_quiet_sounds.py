"""Silent sounds Python makes (a plugin with nothing to play): the engine queues the silence itself, so a quiet
plugin costs no call into it, and what's heard stays the same, sample for sample."""

from __future__ import annotations

import numpy as np
import pytest
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

from sprigcast.audio.mixer import BLOCK
from sprigcast.audio.native_mixer import NativeMixer

pytestmark = pytest.mark.usefixtures("player_lib")


class Effects:
    """A plugin's sound: bursts, silent between them."""

    __module__ = "sprigcast.store.pretend"

    def __init__(self, sid, bursts):
        self.id, self.name, self.kind, self.gain, self.settings = sid, sid, "alerts", 1.0, {}
        self.bursts, self.n = bursts, 0

    def read_block(self, n):
        n_now, self.n = self.n, self.n + 1
        if n_now not in self.bursts:
            return np.zeros((n, 2), np.float32)
        return (np.random.default_rng(n_now).standard_normal((n, 2)) * 0.1).astype(np.float32)


@pytest.fixture
def mixers():
    made = []

    def make(sources, push_silence=False):
        mixer = NativeMixer(lambda levels: None, clocked=False)
        mixer._push_silence = push_silence
        mixer.set_sources(sources)
        made.append(mixer)
        return mixer

    yield make
    for mixer in made:
        mixer._engine.close()


@pytest.mark.parametrize("cushion", [0, BLOCK * 2])
def test_a_quiet_sound_plays_the_same(mixers, cushion):
    heard = []
    for push_silence in (True, False):
        mixer = mixers([Effects("chime", {0, 1, 5, 6, 7, 20, 40}), Effects("pop", {6, 21, 22})], push_silence)
        got = []
        mixer.add_tap(got.append)
        for i in range(60):
            mixer.tick()
            if i == 0 and cushion:
                for sound in mixer._known.values():
                    mixer._engine.cushion(sound.id, cushion)
        heard.append((np.array(got), [mixer._engine.levels(s.id)[3] for s in mixer._known.values()]))
    (was, short_was), (now, short_now) = heard
    assert was.any() and np.array_equal(was, now)
    assert short_was == short_now


def test_a_quiet_sound_is_not_pushed(mixers):
    mixer = mixers([Effects("chime", {10})])
    pushed = []
    push = mixer._engine.push
    mixer._engine.push = lambda *a: (pushed.append(mixer._fed), push(*a))
    for _ in range(20):
        mixer.tick()
    assert len(pushed) == 1  # the one block with something in it


def test_a_sound_that_wakes_late_is_not_later_still(mixers):
    """The engine went on queueing silence while Python was held up: that doesn't delay the sound that comes then."""
    mixer = mixers([])
    engine = mixer._engine
    sid = engine.add_source(gain=1.0, tracks=("stream",))
    tap = engine.add_tap([0])
    engine.push(sid, np.zeros((BLOCK, 2), np.float32))
    assert engine.quiet(sid)
    engine.tick(5)
    for _ in range(4):  # four blocks at once, as after a hold (CATCH_UP)
        engine.push(sid, np.full((BLOCK, 2), 0.25, np.float32))
    while engine.take(tap, 1) is not None:
        pass
    engine.tick(6)
    loud = []
    while (got := engine.take(tap, 1)) is not None:
        loud.append(float(np.abs(got[1]).max()) > 0.2)
    assert loud.index(True) <= 1 and sum(loud) >= 4


def test_levels_of_several_sounds_in_one_call(mixers):
    mixer = mixers([Effects("chime", set(range(9))), Effects("pop", set())])
    mixer.tick()
    mixer.tick()
    ids = [sound.id for sound in mixer._known.values()]
    many = mixer._engine.levels_of([*ids, 9999, 0])
    assert many[0][0] > -40 and many[1][0] <= -60 and many[2][0] <= -60 and many[3][0] > -40


def test_a_plugins_changed_volume_is_heard_at_the_next_block(mixers):
    source = Effects("chime", set(range(60)))
    mixer = mixers([source])
    mixer._clocked = True  # (the looks of a running mixer: settled sounds aren't looked at every block)
    got = []
    mixer.add_tap(got.append)
    for i in range(24):
        if i == 13:
            source.settings["mono"] = True
        mixer.tick()
    same = [np.array_equal(b[:, 0], b[:, 1]) for b in got if b.any()]
    assert not any(same[:10]) and all(same[-6:])


@pytest.mark.parametrize("why", ["muted", "off air", "asleep"])
def test_a_silent_pond_leaves_the_sounds_to_the_one_you_hear(mixers, monkeypatch, why):
    """(Dew, 0.7 build 13: Pond Cast's preview showed a whole catch, silent) Each sound is given once, and a second
    pond, awake but muted or off air, took it."""
    import time

    from sprigcast.store import pond_cast as pc

    monkeypatch.setattr(pc, "_HEARD", {})
    monkeypatch.setattr(pc, "POND", pc.pg.Pond())
    silent, on_air = (pc.PondCastSource(sid, {**pc.PondCastSource.defaults, "idle_life": False, "monitor": True})
                      for sid in ("pond-1", "pond-2"))
    silent.settings["muted"] = why == "muted"
    silent.asleep = why == "asleep"
    twin = pc.PondCastSource("pond-3", dict(on_air.settings))

    def loudest(sources) -> float:
        pc._HEARD.clear()
        now = time.monotonic()
        pc.POND.now = {"key": "twitch:1", "name": "Ivy", "place": "twitch", "start": now, "bite_at": now + 9.0}
        mixer = mixers(sources)
        mixer.bloom_out = frozenset({"pond-1"} if why == "off air" else ())
        got = []
        mixer.add_tap(lambda block: got.append(np.array(block)))
        for _ in range(12):
            mixer.tick()
        return float(np.abs(np.array(got)).max())

    alone = loudest([on_air])
    assert alone > 0.05
    on_air._playing.clear()
    assert loudest([silent, on_air]) == pytest.approx(alone, abs=1e-4)
    on_air._playing.clear()
    assert loudest([twin, on_air]) == pytest.approx(alone, abs=1e-4)  # both heard: still once, not twice as loud


@pytest.mark.parametrize("why", ["muted", "off air", "asleep"])
@pytest.mark.parametrize("name", ["acorn_toss", "critter_memes", "doodle_patch"])
def test_a_silent_copy_leaves_the_sounds_to_the_one_you_hear(mixers, monkeypatch, name, why):
    """As Pond Cast above: these three gave each sound to whichever copy asked first."""
    import importlib
    import time

    plugin = importlib.import_module(f"sprigcast.store.{name}")
    cls = next(c for c in vars(plugin).values()
               if isinstance(c, type) and c.__module__ == plugin.__name__ and hasattr(c, "read_block"))
    silent, on_air, twin = (cls(sid, {**cls.defaults, "monitor": True}) for sid in ("s-1", "s-2", "s-3"))
    silent.settings["muted"] = why == "muted"
    silent.asleep = why == "asleep"

    def loudest(sources) -> float:
        for source in sources:
            source._playing.clear()
        now = time.monotonic()
        if name == "acorn_toss":
            monkeypatch.setattr(plugin, "THROWS", [plugin.Throw("acorn", 0.5, 0.5, now)])
        else:
            monkeypatch.setattr(plugin, "_POPS" if name == "critter_memes" else "_CHIMES", [now])
            monkeypatch.setattr(plugin, "_HEARD", {})
        mixer = mixers(sources)
        mixer.bloom_out = frozenset({"s-1"} if why == "off air" else ())
        got = []
        mixer.add_tap(lambda block: got.append(np.array(block)))
        for _ in range(12):
            mixer.tick()
        return float(np.abs(np.array(got)).max())

    try:
        alone = loudest([on_air])
        assert alone > 0.02
        assert loudest([silent, on_air]) == pytest.approx(alone, abs=1e-4)
        assert loudest([twin, on_air]) == pytest.approx(alone, abs=1e-4)  # both heard: still once, not twice as loud
    finally:
        for source in (silent, on_air, twin):
            source.stop()
