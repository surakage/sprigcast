"""The helper watchdog (upgrade list S2): a helper over its limit for two looks in a row is restarted, at most once
per AGAIN_S, and left alone after GIVE_UP restarts."""

from sprigcast.core import watchdog


def test_the_limit_fits_the_pc():
    assert watchdog.limit_mb(4000) == watchdog.FLOOR_MB  # a 4 GB PC: never under the floor
    assert watchdog.limit_mb(8000) == 2000  # a quarter of an 8 GB PC
    assert watchdog.limit_mb(64000) == watchdog.CEILING_MB


def test_a_helper_is_restarted_only_after_staying_over():
    w = watchdog.Watch(1500)
    assert not w.feed("page helper", 900, 0)
    assert not w.feed("page helper", 2000, 60)  # one look over: a page loading
    assert not w.feed("page helper", 900, 120)
    assert not w.feed("page helper", 2000, 180)
    assert w.feed("page helper", 2100, 240)  # two in a row
    assert not w.feed("page helper", 2200, 300) and not w.feed("page helper", 2200, 360)  # not again within AGAIN_S


def test_it_gives_up_after_restarts_that_dont_help(caplog):
    w = watchdog.Watch(1500)
    now, done = 0.0, 0
    with caplog.at_level("WARNING"):
        for _ in range(40):
            now += 60
            done += w.feed("page helper", 3000, now)
    assert done == watchdog.GIVE_UP and "page helper" in w.gave_up
    assert any("left as it is" in r.getMessage() for r in caplog.records)
