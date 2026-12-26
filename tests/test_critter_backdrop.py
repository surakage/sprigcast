"""The battle backdrop follows the season and the time of day, is painted once per look, and agrees with Pond Cast."""
import datetime as dt

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast import critter_backdrop as bd  # noqa: E402
from sprigcast import pond_game  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def app():
    yield QApplication.instance() or QApplication([])


def pixels(image):
    return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine()).copy()


def test_the_months_agree_with_pond_cast_and_the_hours_make_four_times_of_day():
    for month in range(1, 13):
        for south in (False, True):
            assert bd.season_of(month, south) == pond_game.season_of(month, south)
    assert [bd.time_of_day(h) for h in (4, 5, 7, 8, 16, 17, 19, 20, 23, 0)] == \
        ["night", "dawn", "dawn", "day", "day", "dusk", "dusk", "night", "night", "night"]
    assert bd.when(dt.datetime(2026, 12, 26, 6, 30)) == ("winter", "dawn")
    assert bd.when(dt.datetime(2026, 7, 4, 21, 0), south=True) == ("winter", "night")


def test_every_look_paints_the_whole_picture_and_each_one_differs():
    seen = set()
    for season in bd.SEASONS:
        for part in bd.TIMES:
            name, image = bd.picture(240, 112, (season, part))
            assert (image.width(), image.height()) == (240, 112)
            data = pixels(image)
            assert data[:, 3:240 * 4:4].min() == 255, (season, part)  # no see-through holes
            seen.add(data.tobytes())
            assert name == bd.key(240, 112, (season, part))
    assert len(seen) == 16


def test_the_picture_is_kept_and_its_key_only_changes_with_the_look_or_the_size():
    a = bd.picture(320, 150, ("fall", "dusk"))
    b = bd.picture(320, 150, ("fall", "dusk"))
    assert a[0] == b[0] and a[1] is b[1]  # painted once, not every turn
    assert bd.picture(320, 150, ("fall", "night"))[0] != a[0]
    assert bd.picture(321, 150, ("fall", "dusk"))[0] != a[0]
    assert bd.picture(320, 150, ("mud", "noon"))[0] == bd.key(320, 150, ("summer", "day"))  # odd names fall back


def test_something_moves_in_every_look_and_stays_small_and_kept():
    for season in bd.SEASONS:
        for part in bd.TIMES:
            look = (season, part)
            now, later = bd.life_pieces(960, 450, look, 0.0), bd.life_pieces(960, 450, look, 2.0)
            assert now and len(now) == len(later) <= 90, look
            assert [x for _k, _i, x, _y in now] != [x for _k, _i, x, _y in later], look  # they move
            keys = {k for k, *_ in now + later}
            assert len(keys) <= 40, look  # a few small pictures, reused
            for _k, image, x, y in now:
                assert image.width() <= 48 and -60 < x < 1020 and -60 < y < 520, look
    assert bd.life_kind(("winter", "dusk")) == "snow" and bd.life_kind(("summer", "night")) == "firefly"
    a, b = bd.life_pieces(960, 450, ("fall", "day"), 1.0)[0], bd.life_pieces(960, 450, ("fall", "day"), 1.0)[0]
    assert a[0] == b[0] and a[1] is b[1]
