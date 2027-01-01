"""Alert effects (core/alert_effects.py): celebrations over the whole canvas, set off by an alert or one of its
versions, drawn by the Alert Effects sprig, with their sound under the alert's."""

import os
import sys
import time

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core import alert_effects as ae
from sprigcast.core import drawn, painted
from sprigcast.core.source import create_source
from sprigcast.events import StreamEvent

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def qt():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def al(tmp_path, monkeypatch, qt):
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "alerts")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_alerts"]
    module._PAUSED[0] = False
    monkeypatch.setattr(module.AlertsSource, "_ready_place", lambda self, showing, now: True)
    yield module
    module._WALLS.clear()
    plugin_store.remove(tmp_path / "plugins", "alerts")


def cheer(amount):
    return StreamEvent("cheer", "twitch", user="Fern", user_id="1", amount=amount)


@pytest.mark.parametrize("effect", sorted(ae.KNOWN))
@pytest.mark.parametrize("w, h", [(1920, 1080), (1080, 1920)])
def test_each_effect_draws_and_ends(qt, effect, w, h):
    seen = 0
    for t in np.arange(0, 6.0 + 3.2, 0.25):
        d = drawn.Drawn(w, h)
        ae.draw(d, effect, float(t), w, h, 6.0, seed=5, amount=1000)
        seen = max(seen, len(d.places))
        assert len(d.places) < 700  # light: a list of a few hundred pictures at most
    assert seen > 10
    d = drawn.Drawn(w, h)
    ae.draw(d, effect, 9.5, w, h, 6.0, seed=5)
    assert not d.places and not ae.busy(effect, 9.5, 6.0)


@pytest.mark.parametrize("w, h", [(1920, 1080), (1080, 1920)])
def test_fireworks_burst_inside_the_canvas(qt, w, h):
    """(user rule: no clipping) every burst's sparks stay on the canvas; only the rockets start at its bottom."""
    for t in np.arange(1.0, 7.0, 0.2):
        d = drawn.Drawn(w, h)
        ae.draw(d, "fireworks", float(t), w, h, 6.0, seed=11)
        for place in d.places:
            if place.key == "streak:#ffe9b8":  # a rocket, on its way up from the bottom
                continue
            x, y = place.transform[4], place.transform[5]
            assert -0.02 * w <= x <= 1.02 * w and -0.02 * h <= y <= 1.02 * h


def test_gems_take_the_bits_colour():
    assert ae.gem_colour(1) != ae.gem_colour(100) != ae.gem_colour(1000) != ae.gem_colour(5000) != ae.gem_colour(10000)


@pytest.mark.parametrize("effect", sorted(ae.KNOWN))
def test_each_effect_has_a_sound_under_the_alert(effect):
    sound = ae.track(effect, 6.0, 48000, seed=3)
    assert sound is not None and sound.shape[1] == 2 and sound.dtype == np.float32
    assert 0.05 < np.abs(sound).max() <= ae.LOUD + 1e-6
    assert len(sound) / 48000 < 6.0 + 3.0
    assert ae.track("", 6.0) is None


def test_fireworks_sound_and_pictures_go_by_the_same_rockets():
    booms = [at for at, name, _x in ae.cues("fireworks", 6.0, 9) if name == "boom"]
    assert booms == [leave + up for leave, _f, _b, _h, up in ae.rockets(6.0, 9)]


def test_a_version_sets_off_its_effect_and_the_sprig_draws_it(al, monkeypatch):
    rows = [{"id": "big", "for": "twitch:cheer", "rule": "exactly", "value": 1000,
             "set": {"effect": "fireworks", "effect_sound": True}}]
    alerts = create_source("alerts", "a", {"versions": rows, "min_bits": 1})
    fx = create_source("alert_effects", "fx", {})
    assert fx.size == (1920, 1080) and create_source("alert_effects", "fx2", {"follows": "fx"}).size == (1080, 1920)
    al._WALLS.add(alerts)
    alerts.offer(cheer(50))  # the everyday Bits alert: no effect
    alerts.video_frame()
    assert alerts.effect_now() is None and fx.video_frame() is None
    alerts._skip = True
    alerts.video_frame()
    alerts._ended_at = 0
    alerts.offer(cheer(1000))
    alerts.video_frame()
    playing = alerts.effect_now()
    assert playing is not None and playing[0] == "fireworks" and playing[4] == 1000
    monkeypatch.setattr(drawn, "ENGINE", True)
    out = fx.video_frame()
    assert isinstance(out, drawn.Drawn)
    for _ in range(100):  # its sound is made on a helper, then mixed under the alert's
        if alerts._fx_sound is not None:
            break
        time.sleep(0.02)
    assert alerts._fx_sound is not None and alerts.read_block(48000).any()


def test_effect_sound_off_keeps_it_quiet(al):
    alerts = create_source("alerts", "a", {"follow_effect": "hearts", "follow_effect_sound": False})
    al._WALLS.add(alerts)
    alerts.offer(StreamEvent("follow", "twitch", user="Fern", user_id="1"))
    alerts.video_frame()
    assert alerts.effect_now()[0] == "hearts"
    time.sleep(0.1)
    assert alerts._fx_sound is None and not alerts.read_block(4800).any()


def test_the_effects_sprig_covers_wide_and_tall_canvases(al):
    """Its own sprig fills each canvas edge to edge: a vertical one gets a tall twin, never a wide picture squeezed
    into its middle."""
    from test_control_api import _collection

    from sprigcast.core.scene import SourceConfig

    col = _collection()
    col.sources.append(SourceConfig(id="fx", kind="alert_effects", name="Alert Effects", settings={}))
    cls = al.AlertEffectsSource
    part = col.own_sprig(col.scene("chat-h"), "fx", cls.own_sprig, "Alert Effects")
    seen = set()
    for shape in col.shapes(part):
        canvas = col.canvas(shape.canvas)
        tall = canvas.height > canvas.width
        item = shape.items[0]
        config = next(s for s in col.sources if s.id == item.source)
        size = create_source("alert_effects", config.id, dict(config.settings)).size
        assert (size[1] > size[0]) == tall
        assert abs(size[0] * item.scale - canvas.width) < 2 and abs(size[1] * item.scale - canvas.height) < 2
        assert abs(item.x) < 1 and abs(item.y) < 1
        seen.add(tall)
    assert seen == {False, True}


def test_the_preview_shows_the_effect_and_plays_its_sound(al):
    """(user 2026-12-27 "make sure the preview actually works") Test and the still Preview show the Effect too."""
    rows = [{"id": "big", "for": "twitch:cheer", "rule": "exactly", "value": 1000, "set": {"effect": "fireworks"}}]
    settings = {"versions": rows}
    film = al.AlertsSource.film(settings, "twitch:cheer:#big")
    assert film.effect == "fireworks" and film.seconds == film.alert_seconds + al.EFFECT_TAIL_S
    one, later = film.picture(0.2), film.picture(film.alert_seconds + 1.0)
    assert (one.width(), one.height()) == (later.width(), later.height()) == (al.PREVIEW_W, al.PREVIEW_H)
    sound = film.sound()
    assert sound is not None and sound.any()
    still = al.AlertsSource.sample(settings, 1.0, "twitch:cheer:#big")
    assert (still.width(), still.height()) == (al.PREVIEW_W, al.PREVIEW_H)
    plain = al.AlertsSource.film(settings, "twitch:cheer")  # the everyday Bits alert: just its card, as before
    assert not plain.effect and plain.picture(0.5).width() != al.PREVIEW_W
    rows[0]["set"]["effect_sound"] = False
    assert al.AlertsSource.film(settings, "twitch:cheer:#big").sound() is None
