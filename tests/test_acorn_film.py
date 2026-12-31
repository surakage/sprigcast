"""Acorn Toss's Test in its settings (Dew, 0.7 test build 11: every pick showed one still picture of splats)."""

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")

from sprigcast import acorn_specials
from sprigcast.app.source_preview import SampleGrab, _as_array
from sprigcast.core import faces
from sprigcast.store import acorn_toss as acorns


@pytest.fixture(autouse=True)
def app():
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])
    acorns.rest()


def test_every_test_moves_and_sounds_and_touches_nothing_real(monkeypatch):
    asked = []
    monkeypatch.setattr(faces, "want", lambda *a, **k: asked.append(a))
    cls = acorns.AcornTossSource
    before = (list(acorns.THROWS), list(acorns.PLAYING), list(acorns._TROUBLE_WAITING))
    for sid, _name, _place in cls.simulations({}):
        film = cls.film({}, sid)
        looks = [_as_array(film.picture(film.seconds * k), cls) for k in (0.0, 0.1, 0.3, 0.5, 0.7)]
        assert len({a.shape for a in looks}) == 1 and any((looks[0] != a).any() for a in looks[1:]), sid
        sound = film.sound()
        assert sound.shape == (int(film.seconds * 48000), 2) and 0.1 < np.abs(sound).max() <= 1.0, sid
    assert (list(acorns.THROWS), list(acorns.PLAYING), list(acorns._TROUBLE_WAITING)) == before and not asked
    assert cls.film({}, "twitch:nothing") is None


def test_every_special_can_be_drawn_in_a_test(monkeypatch):
    monkeypatch.setattr(acorns, "PREVIEWS", tuple((sid, sid) for sid in acorn_specials.IDS))
    for sid in acorn_specials.IDS:
        film = acorns.AcornTossSource.film({}, f"twitch:sp:{sid}")
        assert not film.picture(film.seconds / 2).isNull(), sid


def test_a_test_goes_by_the_settings_as_they_are_now():
    cls = acorns.AcornTossSource
    only = {f"on_{i}": i == "pie" for i, _n, _c, _s in acorns.ITEMS}
    assert {t.item for t in cls.film(only, "twitch:throw").throws} == {"pie"}
    assert {t.item for t in cls.film(only, "twitch:sp:barrage").throws} == {"pie"}
    assert cls.film({"sound": False}, "twitch:throw").sound() is None
    assert np.abs(cls.film({"sound_level": 0}, "twitch:throw").sound()).max() == 0
    small, huge = (cls.film({**only, "size_pick": s}, "twitch:throw") for s in ("small", "huge"))
    huge.throws = small.throws
    empty = _as_array(small.picture(0.0), cls).astype(int)
    covered = [(np.abs(_as_array(f.picture(3.0), cls).astype(int) - empty).max(axis=2) > 12).sum() for f in (small, huge)]
    assert covered[1] > 3 * covered[0]


def test_the_settings_preview_plays_it():
    grab, seen = SampleGrab(acorns.AcornTossSource), []
    grab.on_air = lambda: True  # pictures only
    grab.show({})
    grab.simulate("twitch:throw")
    assert grab.film is not None and grab.seconds() == grab.film.seconds
    for back in (0.0, 1.5):
        grab._film_at -= back
        grab._film_due = 0.0
        grab("x", seen.append, False, 0)
    assert seen[0].shape == seen[1].shape and (seen[0] != seen[1]).any()
    grab.stop()


def test_its_sounds_leave_room_under_full_scale(monkeypatch):
    """(Dew, 0.7 build 14) a recording of its Preview peaked at +2.7 dB: at 100% nothing goes over -4 dB, with a
    Barrage's 24 landings on top of each other or a throw's own volume at 200%, and it's still heard."""
    cls = acorns.AcornTossSource
    monkeypatch.setattr(acorns, "PREVIEWS", tuple((sid, sid) for sid in acorn_specials.IDS))

    def peak(settings, sid):
        return float(np.abs(cls.film(settings, sid).sound()).max())

    loud = {f"vol_{i}": 200 for i, _n, _c, _s in acorns.ITEMS}
    peaks = {sid: peak({}, sid) for sid in ("twitch:throw", *(f"twitch:sp:{k}" for k in acorn_specials.IDS))}
    assert max(peaks.values()) <= 0.631 and peak(loud, "twitch:sp:barrage") <= 0.631
    assert all(v > 0.1 for v in peaks.values())
    assert 0.631 < peak({"sound_level": 200}, "twitch:sp:barrage") <= 1.0
    block = acorns._loudness(np.full((8, 2), 9.0, dtype=np.float32), cls.defaults)  # what the stream reads, too
    assert block.dtype == np.float32 and block.max() <= 0.631
    one = np.full((8, 2), 0.5, dtype=np.float32)  # the same sound for both: a Test picks its throws at random
    half, full = (acorns._loudness(one, {**cls.defaults, "sound_level": n}).max() for n in (50, 100))
    assert 0.4 * full < half < 0.6 * full
