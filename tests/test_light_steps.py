"""A Sprout's Lights step: a look for some seconds, then back, whatever else changes the lights meanwhile."""

from __future__ import annotations

import time

import pytest
from test_lights_end_to_end import add, lamps, settle, stale  # noqa: F401 (lamps is a fixture)

from sprigcast import key_lights as kl
from sprigcast import light_steps as ls
from sprigcast import light_viewers as lv

FLASH = {"brightness": 100, "kelvin": 7000, "for_s": 3}


@pytest.fixture
def held(lamps, monkeypatch):  # noqa: F811
    """Two Key Lights and a color light, with steps ended by hand (`ls.end`), not by the clock."""
    for told in (kl.HELD, ls._BEGAN, ls._ENDS, ls._TIMERS):
        told.clear()
    ls._COUNT[0] = 0

    class Never:
        def __init__(self, *_args):
            pass

        def start(self):
            pass

        def cancel(self):
            pass

    monkeypatch.setattr(ls.threading, "Timer", Never)
    add(*lamps)
    return lamps


def _finish() -> None:
    settle()
    ls.end(ls._COUNT[0])
    settle()


def test_nothing_to_offer_without_a_light(lamps):  # noqa: F811
    assert not ls.available() and ls.run(FLASH) == "No lights added"


def test_a_flash_goes_back_by_the_clock(lamps):  # noqa: F811
    ls._BEGAN.clear()
    a, *_ = lamps
    add(a)
    before = dict(a.state)
    began = time.monotonic()
    assert ls.run({**FLASH, "for_s": 1}) == ""
    settle()
    assert a.state == {"on": 1, "brightness": 100, "temperature": 143}
    while a.state != before and time.monotonic() - began < 4:
        time.sleep(0.01)
    assert a.state == before and 0.95 < time.monotonic() - began < 1.6


def test_only_the_lights_picked_and_only_what_is_set(held):
    a, b, strip = held
    ids = [x.id for x in kl.lights()]
    assert ls.run({"lights": [ids[0]], "brightness": 90, "for_s": 2}) == ""
    settle()
    assert (a.state["brightness"], b.state["brightness"]) == (90, 40) and a.state["temperature"] == 200
    _finish()
    assert ls.run({"lights": ["gone"], "for_s": 2}) == "No lights added"  # not every light instead
    assert ls.shows_color() and not ls.shows_color([ids[0]])
    assert ls.run({"color": "#ff0000", "for_s": 2, "lights": [ids[1], ids[2]]}) == ""
    settle()
    assert "hue" in strip.state and "hue" not in b.state
    _finish()
    assert "hue" not in strip.state and strip.state["brightness"] == 40


def test_it_goes_back_to_how_the_light_really_was(held):
    a, *_ = held
    stale()
    a.state.update(on=0, brightness=77, temperature=299)  # Control Center, since
    ls.run({**FLASH, "color": "#ff0000"})
    _finish()
    assert a.state == {"on": 0, "brightness": 77, "temperature": 299}


def test_what_changes_during_a_step_is_kept(held):
    a, b, _strip = held
    ids = [x.id for x in kl.lights()]
    ls.run(FLASH)
    settle()
    kl.run_hotkey(f"light:{ids[0]}:off")
    kl.set_rule("w1", kl.USE)  # "As They Are Now" isn't the flash
    assert kl.store().rules["w1"]["looks"][ids[1]].brightness == 40
    _finish()
    assert not a.on and a.state["brightness"] == 40 and b.on and b.state["brightness"] == 40


def test_a_step_inside_a_viewers_color(held):
    a, *_ = held
    s = lv.set_settings(on=True, back_s=30, only_live=False)
    lv.ask("warm", "x", now=100.0, s=s)
    ls.run(FLASH)
    _finish()
    assert a.state["temperature"] == 344  # the viewer's white again
    ls.run(FLASH, now=time.monotonic() + 5)
    lv.go_back(now=200.0)  # its time was up during the flash
    _finish()
    assert (a.state["temperature"], a.state["brightness"]) == (200, 40)


def test_a_viewers_color_inside_a_step(held):
    a, *_ = held
    s = lv.set_settings(on=True, back_s=30, only_live=False)
    ls.run(FLASH)
    lv.ask("warm", "x", now=100.0, s=s)
    _finish()
    assert (a.state["temperature"], a.state["brightness"]) == (344, 40)
    lv.go_back(now=200.0)
    settle()
    assert (a.state["temperature"], a.state["brightness"]) == (200, 40)  # not the flash


def test_a_newer_step_takes_over_and_nothing_strobes(held):
    a, *_ = held
    now = time.monotonic()
    assert ls.run(FLASH, now=now) == ""
    assert ls.run({"on": False, "for_s": 5}, now=now + 0.5) == "Lights are still changing"
    assert ls.run({"on": False, "for_s": 5}, now=now + 1.5) == ""
    settle()
    ls.end(1)  # the first one's time: the second still has the lights
    settle()
    assert not a.on
    _finish()
    assert a.on and a.state["brightness"] == 40
    assert ls.clean({"for_s": 0.05})["for_s"] == 1.0


def test_stop_puts_every_light_back_at_once(lamps):  # noqa: F811
    ls._BEGAN.clear()
    a, b, _strip = lamps
    ids = add(a, b)
    before = [dict(x.state) for x in (a, b)]
    ls.run({**FLASH, "for_s": 60, "lights": [ids[0]]})
    ls.run({"on": False, "for_s": 90, "lights": [ids[1]]})
    settle()
    assert a.state["brightness"] == 100 and not b.on
    ls.stop()
    settle()
    assert [x.state for x in (a, b)] == before
    assert not ls._TIMERS and not ls._ENDS and not kl.HELD
    ls.stop()  # nothing on: nothing happens


def test_zero_seconds_stays(held):
    a, *_ = held
    ls.run({"brightness": 65, "for_s": 0})
    settle()
    assert a.state["brightness"] == 65 and not kl.HELD and not ls._ENDS


def test_a_saved_step_is_made_safe():
    assert ls.clean(None) == {**ls.DEFAULTS, "for_s": 3.0}
    odd = ls.clean({"lights": "x", "brightness": "loud", "kelvin": 99999, "color": "red", "for_s": "x", "more": 1})
    assert odd == {"lights": [], "on": True, "brightness": None, "kelvin": 10000, "color": "", "for_s": 3.0}
