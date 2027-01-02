"""critter_rig: every Village Critter moves (user 2026-12-22), painted once per action."""

import json
import time

import numpy as np
import pytest

from PySide6.QtWidgets import QApplication

from sprigcast import critter_rig as cr


@pytest.fixture(autouse=True)
def _app():
    return QApplication.instance() or QApplication([])


def _names():
    rows = json.loads((cr.RIGS.parent / "village.json").read_text(encoding="utf-8"))
    return [str(r[1]).lower() for r in rows]


def _frame(strip, i):
    pixels = np.frombuffer(strip.image.constBits(), np.uint8).reshape(strip.image.height(), strip.image.width(), 4)
    x, y, w, h = (int(v) for v in strip.crop(i))
    return pixels[y:y + h, x:x + w]


def test_every_village_critter_has_pieces_and_moves():
    names = _names()
    assert len(names) == 151
    for name in names:
        r = cr.rig(name)
        assert r is not None and r.ground > r.top and r.half > 0, name
        shown = cr.strip(name, False, 40, True, "hit")  # (a short one: it's painted for all 151)
        assert shown.frames == 3 * cr.BETWEEN and shown.image.width() <= cr.ACROSS, name
        assert not np.array_equal(_frame(shown, 0), _frame(shown, 5)), name  # it does move
        assert 20 <= shown.tall <= 41, name  # never bigger than the walkers' size


@pytest.mark.parametrize("name", ["burrbit", "anvilope", "lichenail", "beaconclaw", "pyrelark", "cascadrake"])
def test_every_action_paints_and_is_kept(name):
    for action in cr.ACTIONS:
        s = cr.strip(name, False, 48, True, action)
        assert len(s.heads) == s.frames and all(_frame(s, i)[..., 3].max() > 200 for i in range(s.frames)), action
    made = cr.MADE[0]
    assert cr.strip(name, False, 48, True, "wave") is cr.strip(name, False, 48, True, "wave") and cr.MADE[0] == made


@pytest.mark.parametrize("side", [48, 180])
def test_the_knocked_out_crumbles_away_to_nothing(side):
    """(streamer 2026-12-22: "dissolve off screen ... particle dust")"""
    for right in (True, False):
        dust = cr.strip("cinderpup", False, side, right, "dust")
        solid = [int((_frame(dust, i)[..., 3] > 0).sum()) for i in range(dust.frames)]
        middle = [np.flatnonzero(_frame(dust, i)[..., 3].max(axis=0) > 0).mean() for i in (0, 16)]
        lying = _frame(cr.strip("cinderpup", False, min(side, cr.DUST_SIDE), right, "ko"), -1)
        assert solid[0] == int((lying[..., 3] > 0).sum()) or solid[0] > 0.97 * (lying[..., 3] > 8).sum()  # whole at first
        assert solid[-1] == 0 and solid[8] > 0  # nothing left at last
        assert middle[1] < middle[0] if right else middle[1] > middle[0]  # blown away from who hit it
        assert dust.w * dust.h * 4 * dust.frames < 9e6  # small to keep, however big the walkers


def test_both_ways_are_mirror_pictures_and_a_glimmer_has_its_colours():
    right, left = (_frame(cr.strip("mushmop", False, 48, way, "idle"), 0) for way in (True, False))
    assert abs(right.shape[1] - left.shape[1]) <= 2
    plain, glimmer = cr.strip("mushmop", False, 48, True, "idle"), cr.strip("mushmop", True, 48, True, "idle")
    assert plain.key != glimmer.key and not np.array_equal(_frame(plain, 0), _frame(glimmer, 0))


def test_ready_paints_on_its_own_thread():
    assert cr.ready("cobbletort", False, 44, True, "dance") is None
    until = time.monotonic() + 10
    while (made := cr.ready("cobbletort", False, 44, True, "dance")) is None and time.monotonic() < until:
        time.sleep(0.01)
    assert made is not None and made.frames == 16 * cr.BETWEEN
    assert cr.ready("nobody", False, 44, True, "walk") is None and cr.strip("nobody", False, 44, True, "walk") is None


def test_a_strip_goes_on_in_rows_and_never_past_what_old_cards_take():
    made = cr.strip("salsalamander", False, 250, True, "dance")
    assert made.image.width() <= cr.ACROSS and made.image.height() <= 8192
    assert made.image.height() == made.h * -(-made.frames // (made.image.width() // made.w))
    assert _frame(made, made.frames - 1)[..., 3].max() > 200  # the last one, on the last row


def test_poses_go_round_smoothly():
    r = cr.rig("burrbit")
    for action in cr.ACTIONS:
        shown = cr.poses(r, action)
        assert len(shown) == len(cr.ACTIONS[action](r)) * cr.BETWEEN, action
    walk = cr.poses(r, "walk")
    assert walk[-1].step == pytest.approx(15 / 16)  # between the last and the first again, not back through them all


def test_a_head_that_looks_at_you_turns_and_its_face_stays_on_it():
    front, side = cr.rig("burrbit"), cr.rig("anvilope")
    assert front.look > 0 and side.look == 0
    for turn in (1.2, -1.2):
        for item in (i for i in front.items if i.face):
            moved = cr._slide(front, item.box, cr.Pose(turn=turn), 1.0)
            assert moved * turn >= 0 and abs(moved) <= front.look * 1.2


def test_a_critter_met_long_ago_keeps_only_its_width(monkeypatch):
    """Each drawing read out holds about 0.2 MB: a long stream that met all 151 held 29 MB more."""
    from sprigcast import critter_rig

    monkeypatch.setattr(critter_rig, "RIGS_MOST", 3)
    critter_rig.rig("burrbit")
    wide = critter_rig.half("burrbit")
    for name in [n for n in critter_rig._RAW if n != "burrbit"][:6]:
        assert critter_rig.rig(name) is not None
    assert len(critter_rig._RIGS) <= 3 and "burrbit" not in critter_rig._RIGS
    assert critter_rig.half("burrbit") == wide != 0.45
    assert critter_rig.rig("burrbit") is not None  # (read out again when it is next painted)
    assert critter_rig.rig("no such critter") is None
