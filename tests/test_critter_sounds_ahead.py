"""Critter Catch makes its stage sounds on a thread of its own as the leaf comes: the first sparkle made on the
window thread held it 317 ms as a critter spawned (Maple's Mac, build 21: numpy's first FFT)."""


def test_the_stage_sounds_are_made_ahead_off_the_window_thread(monkeypatch):
    from sprigcast.store import critter_catch as cc

    monkeypatch.setattr(cc, "_SFX", {})
    monkeypatch.setattr(cc, "_warming", [])
    made_on = []
    real = cc.sfx

    def watched(name):
        import threading

        made_on.append(threading.current_thread().name)
        return real(name)

    monkeypatch.setattr(cc, "sfx", watched)
    cc.warm_sounds()
    cc._warming[0].join(10)
    assert set(cc._SFX) == set(cc.SFX_NAMES)
    assert set(made_on) == {"critter-sounds"}
    cc.warm_sounds()  # once a run
    assert len(cc._warming) == 1


def test_every_stage_sound_is_in_the_list_made_ahead():
    import inspect

    from sprigcast.store import critter_catch as cc

    import re

    made = set(re.findall(r'name == "(\w+)"', inspect.getsource(cc.sfx)))
    assert made == set(cc.SFX_NAMES)


def test_the_off_switch_makes_them_when_heard(monkeypatch):
    from sprigcast.store import critter_catch as cc

    monkeypatch.setattr(cc, "_SFX", {})
    monkeypatch.setattr(cc, "_warming", [])
    monkeypatch.setenv("SPRIGCAST_CRITTER_SOUNDS_WHEN_HEARD", "1")
    cc.warm_sounds()
    assert not cc._warming and not cc._SFX
