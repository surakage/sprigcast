"""The 3D critters (critter_models): their films hold every picture of every move, and Chat Walkers shows them."""

import numpy as np
import pytest

from sprigcast import critter_models, critter_rig


@pytest.fixture(autouse=True)
def app(monkeypatch):
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(critter_models, "_BROKEN", set())
    critter_rig._STRIPS.clear()
    critter_rig._ZIPPED.clear()
    yield QApplication.instance() or QApplication([])
    critter_rig._STRIPS.clear()
    critter_rig._ZIPPED.clear()


def modelled():
    critter_models.info("-")
    return [n for n in critter_models._INDEX if n != "-"]


def test_every_film_has_every_picture_of_every_move():
    names = modelled()
    assert {"pilfurr", "burrbit", "lichenail"} <= set(names)
    for name in names:
        known, r = critter_models.info(name), critter_rig.rig(name)
        assert r is not None, name
        assert {a: n for a, n in known["actions"]} == {a: len(critter_rig.poses(r, a)) for a in critter_rig.ACTIONS}, name
        assert len(known["heads"]) == sum(n for _a, n in known["actions"])
        assert (critter_models.folder() / f"{name}.webm").stat().st_size < 320 * 1024, f"{name}'s film is too big"
    assert len(names) == 151 and sum(f.stat().st_size for f in critter_models.folder().glob("*.webm")) < 24e6
    assert {f.stem for f in critter_models.folder().glob("*.webm")} == set(names)


def test_every_film_can_be_read():
    for name in modelled():
        pictures, heads = critter_models.frames(name, "idle")
        assert len(pictures) == len(heads) == 26
        first = pictures[0]
        assert (first[..., 3] == 0).mean() > 0.2 and (first[..., 3] > 200).mean() > 0.03, name  # cut out, and there


def test_a_strip_comes_from_the_film_and_stands_as_tall_as_the_drawing():
    drawn = critter_rig._painted(critter_rig.rig("pilfurr"), False, 72, True, "wave")
    made = critter_rig.strip("pilfurr", False, 72, True, "wave")
    assert made.frames == drawn.frames and made.image.width() <= critter_rig.ACROSS
    assert abs(made.tall - drawn.tall) <= 2 and 0 < made.ax < made.w and made.h * 0.7 < made.ay <= made.h
    assert abs(made.heads[0][1] - made.tall) < 12
    assert made.image != drawn.image


def test_the_other_way_is_its_mirror_and_a_glimmer_has_other_colours():
    right, left = (critter_rig.strip("burrbit", False, 60, way, "guard") for way in (True, False))
    assert left.w == right.w and abs(left.ax - (right.w - right.ax)) < 0.01 and left.heads[0][0] == -right.heads[0][0]

    def picture(s):
        image = s.image
        return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)[:s.h, :s.w]

    assert (picture(left)[:, ::-1] == picture(right)).all()
    glimmer = picture(critter_rig.strip("burrbit", True, 60, True, "guard"))
    assert (glimmer[..., 3] == picture(right)[..., 3]).all()
    assert np.abs(glimmer.astype(int) - picture(right)).mean() > 5


def test_a_film_that_cannot_be_read_leaves_the_critter_drawn(monkeypatch, caplog):
    monkeypatch.setattr(critter_models, "_read", lambda *a: (_ for _ in ()).throw(OSError("no AV1 here")))
    made = critter_rig.strip("pilfurr", False, 72, True, "idle")
    assert made is not None and made.frames == 26 and "drawn instead" in caplog.text
    assert critter_models.info("pilfurr") is None  # not tried again


def test_a_critter_without_a_film_is_drawn():
    assert critter_models.frames("auroray", "idle") is None or "auroray" in modelled()
    assert critter_models.frames("nobody", "idle") is None and critter_models.frames("pilfurr", "swim") is None


def test_a_move_pushed_out_by_others_comes_back_without_its_film(monkeypatch):
    first = critter_rig.strip("pilfurr", False, 72, True, "walk")
    monkeypatch.setattr(critter_rig, "MOST_BYTES", first.image.sizeInBytes())
    critter_rig.strip("burrbit", False, 72, True, "walk")
    key = ("pilfurr", False, 72, True, "walk")
    assert key not in critter_rig._STRIPS and len(critter_rig._ZIPPED[key][2]) < first.image.sizeInBytes() / 2
    monkeypatch.setattr(critter_models, "frames", lambda *a: pytest.fail("its film was read again"))
    again = critter_rig.strip("pilfurr", False, 72, True, "walk")
    assert again.image == first.image and again.heads == first.heads and again.key == first.key and again.w == first.w


def test_zipped_moves_have_a_limit_and_an_off_switch(monkeypatch):
    monkeypatch.setattr(critter_rig, "MOST_BYTES", 1)
    monkeypatch.setattr(critter_rig, "MOST_ZIPPED", 0)
    for name in ("pilfurr", "burrbit"):
        critter_rig.strip(name, False, 72, True, "guard")
    assert len(critter_rig._STRIPS) == 1 and not critter_rig._ZIPPED
    monkeypatch.setattr(critter_rig, "MOST_ZIPPED", 400_000)
    for action in ("idle", "walk", "wave", "jump", "sleep"):
        critter_rig.strip("pilfurr", False, 72, True, action)
    assert critter_rig._ZIPPED and sum(len(z) for _s, _size, z in critter_rig._ZIPPED.values()) <= 400_000


def test_walkers_off_air_give_their_moves_back(monkeypatch):
    given = []
    monkeypatch.setattr(critter_rig.pacing, "give_back_freed_later", given.append)
    first = critter_rig.strip("pilfurr", False, 72, True, "walk")
    now = critter_rig._LAST[0]
    critter_rig.rest(now + critter_rig.REST_S - 1)
    assert critter_rig._STRIPS and not critter_rig._ZIPPED  # just drawn: all stays as it is
    critter_rig.rest(now + critter_rig.REST_S + 0.1)
    assert not critter_rig._STRIPS and len(critter_rig._ZIPPED) == 1
    monkeypatch.setattr(critter_models, "frames", lambda *a: pytest.fail("its film was read again"))
    assert critter_rig.strip("pilfurr", False, 72, True, "walk").image == first.image  # back on air
    critter_rig.rest(critter_rig._LAST[0] + critter_rig.FORGET_S + 0.1)
    assert not critter_rig._STRIPS and not critter_rig._ZIPPED


def test_the_painting_thread_puts_them_away_by_itself(monkeypatch):
    import time

    monkeypatch.setattr(critter_rig, "REST_S", 0.1)
    monkeypatch.setattr(critter_rig, "FORGET_S", 0.1)
    monkeypatch.setattr(critter_rig, "LOOK_S", 0.05)
    end = time.monotonic() + 20
    while critter_rig.ready("pilfurr", False, 72, True, "guard") is None and time.monotonic() < end:
        time.sleep(0.01)
    assert critter_rig._STRIPS
    while (critter_rig._STRIPS or critter_rig._ZIPPED) and time.monotonic() < end:
        time.sleep(0.01)
    assert not critter_rig._STRIPS and not critter_rig._ZIPPED


def test_walkers_make_room_for_the_stage_films(monkeypatch):
    size = critter_rig.strip("pilfurr", False, 72, True, "walk").image.sizeInBytes()
    monkeypatch.setattr(critter_rig, "MOST_BYTES", size * 10)
    monkeypatch.setattr(critter_rig, "LEAST_BYTES", 1)
    monkeypatch.setattr(critter_rig.critter_stage, "held", lambda: size * 10)
    critter_rig.strip("burrbit", False, 72, True, "walk")
    assert list(critter_rig._STRIPS) == [("burrbit", False, 72, True, "walk")]


def test_every_drawing_is_read_from_the_file_as_it_is():
    import gzip
    import json
    import zlib

    text = gzip.decompress(critter_rig.RIGS.read_bytes()).decode()
    assert {k: json.loads(zlib.decompress(v)) for k, v in critter_rig._drawings(text).items()} == json.loads(text)


def test_an_alerts_cheer_never_pushes_walkers_moves_out():
    critter_rig._BRIEF.clear()
    names = modelled()[:5]
    walk = critter_rig.strip(names[0], False, 48, True, "walk")
    for name in names:
        assert critter_rig.strip(name, False, 120, True, "cheer", brief=True) is not None
    assert list(critter_rig._STRIPS) == [(names[0], False, 48, True, "walk")]  # (and nothing zipped)
    assert critter_rig._STRIPS[(names[0], False, 48, True, "walk")] is walk and not critter_rig._ZIPPED
    assert len(critter_rig._BRIEF) == critter_rig.BRIEF_MOST
    kept = critter_rig._BRIEF[(names[-1], False, 120, True, "cheer")]
    assert critter_rig.strip(names[-1], False, 120, True, "cheer", brief=True) is kept  # kept while its alert shows
    critter_rig._BRIEF.clear()


def test_a_move_the_other_way_is_the_kept_one_turned_round(monkeypatch):
    """Mike, build 17: each walker that turned round had its film read again, on a PC with its CPU full."""
    critter_rig._STRIPS.clear()
    critter_rig._ZIPPED.clear()
    read = critter_rig.strip("burrbit", False, 60, False, "walk")
    critter_rig._STRIPS.clear()
    critter_rig.strip("burrbit", False, 60, True, "walk")
    monkeypatch.setattr(critter_rig, "_modelled", lambda *a: pytest.fail("the film was read again"))
    turned = critter_rig.strip("burrbit", False, 60, False, "walk")
    assert turned.image == read.image and turned.key == read.key
    assert (turned.w, turned.h, turned.frames, turned.ay) == (read.w, read.h, read.frames, read.ay)
    assert turned.ax == pytest.approx(read.ax) and np.allclose(turned.heads, read.heads)
