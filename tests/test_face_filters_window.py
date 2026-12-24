"""Critter Faces' gallery (user 2026-12-24: "set it up like a store or similar that show how it looks the name tapping
enables and disables", "also a preview windows")."""

import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core import faces, painted

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def cf(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "critter_faces")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_critter_faces"]
    module.PICK.clear()
    module.SEEN["at"] = float("-inf")
    faces.forget()
    yield module
    faces.forget()
    module.PICK.clear()


class Engine:
    """Hands over what's on air: green, with a red camera in its right half."""

    def __init__(self):
        self.asked = 0

    def grab_source(self, source_id, back, limit=1920, **_):
        assert source_id is None
        self.asked += 1
        picture = np.zeros((90, 160, 4), np.uint8)
        picture[..., 1] = picture[..., 3] = 255
        picture[:, 80:] = (255, 0, 0, 255)
        back(picture)


def window(cf, engine=None, **settings):
    from PySide6.QtWidgets import QWidget

    from sprigcast.app.face_filters_window import FaceFiltersWindow

    host = QWidget()
    host.engine = engine
    leaf = SimpleNamespace(kind="critter_faces", settings={"filter": "", "beauty": "", **settings})
    host.collection = SimpleNamespace(sources=[leaf])
    host.sent = []
    host._settings_changed = lambda found: host.sent.append([dict(s.settings) for s in found])
    w = FaceFiltersWindow(host, host=host, cf=cf)
    w.kept = host  # the parent, alive as long as the window
    return w, leaf, host


def test_every_filter_has_a_tile_with_its_picture(cf):
    from sprigcast.app import face_filters_window as g

    g.PICTURES.clear()
    w, _leaf, _host = window(cf)
    assert set(w.tiles) == {k for k, _ in cf.FILTERS} | {"soft", "fresh", "glam"}
    while w._to_draw:
        w._draw_one()
    assert all(not g.PICTURES[key].isNull() for key in w.tiles)
    assert w.tiles["lion"].text() == "Lion"


def test_a_tap_puts_a_filter_on_and_another_takes_it_off(cf):
    w, leaf, host = window(cf)
    w.tiles["bunny"].click()
    assert leaf.settings["filter"] == "bunny" and w.tiles["bunny"].isChecked()
    assert host.sent[-1][0]["filter"] == "bunny"  # on the stream right away
    w.tiles["fresh"].click()  # a beauty look goes with it
    assert (leaf.settings["filter"], leaf.settings["beauty"]) == ("bunny", "fresh")
    assert w.on_words.text() == "Bunny + Fresh"
    w.tiles["fox"].click()  # one filter at a time
    assert leaf.settings["filter"] == "fox" and not w.tiles["bunny"].isChecked()
    w.tiles["fox"].click()
    assert leaf.settings["filter"] == "" and not w.tiles["fox"].isChecked() and leaf.settings["beauty"] == "fresh"
    w.off.click()
    assert leaf.settings["beauty"] == "" and w.on_words.text() == "Nothing On"


def test_take_all_off_takes_a_viewers_pick_too(cf):
    w, _leaf, _host = window(cf)
    cf.wear("apple", "Fern", 30)
    w.look()
    assert "Fern" in w.where.text() and w.off.isEnabled()
    w.off.click()
    assert not cf.PICK


def test_a_kind_shows_its_own_shelf(cf):
    w, _leaf, _host = window(cf)
    w.show_kind("Fruit")
    assert [t for t, shelf in w.shelves.items() if not shelf.isHidden()] == ["Fruit"]
    w.show_kind("")
    assert not any(shelf.isHidden() for shelf in w.shelves.values())


def test_the_preview_is_the_camera_on_air_else_an_example(cf):
    engine = Engine()
    w, _leaf, _host = window(cf, engine, filter="fox")
    assert engine.asked == 0 and "example" in w.where.text() and not w.preview.image.isNull()
    now = time.monotonic()
    faces.publish([{"box": (.6, .3, .2, .3), "eyes": ((.65, .4), (.75, .4)), "score": .9, "source": "cam", "canvas": "main",
                    "leaf": ((.5, 0), (1, 0), (.5, 1), (1, 1))}], now=now)
    cf.SEEN["at"] = now  # the leaf is on air
    w.look()
    w.look()
    assert engine.asked >= 1 and "Your camera" in w.where.text()
    image = w.preview.image
    assert 0 < image.width() <= 80 and 0 < image.height() <= 90  # inside the camera's part
    assert image.pixelColor(5, 5).getRgb()[:3] == (255, 0, 0)


def test_the_close_up_stays_inside_the_camera():
    from sprigcast.app.face_filters_window import camera_part, close_up

    for x, y, gap in ((.05, .05, .03), (.5, .5, .1), (.98, .95, .02)):
        face = {"eyes": ((x - gap / 2, y), (x + gap / 2, y)), "leaf": ((0, 0), (1, 0), (0, 1), (1, 1))}
        part = camera_part(face, 1280, 720)
        left, top, wide, high = close_up(face, part, 1280, 720, 1.4)
        assert left >= 0 and top >= 0 and left + wide <= 1281 and top + high <= 721 and abs(wide / high - 1.4) < .02
    assert camera_part({"eyes": ()}, 1280, 720) is None


def test_only_what_changes_something_is_shown(cf):
    w, _leaf, _host = window(cf)
    assert w.tune.isHidden()
    w.tap("apple")
    assert not w.tune.isHidden() and not w.behind.isHidden() and w.tuning["beauty_amount"][1].isHidden()
    w.tap("apple")
    w.tap("glam")
    assert not w.tuning["beauty_amount"][1].isHidden() and w.behind.isHidden()


def test_it_fits_small_and_large_screens(cf, monkeypatch):
    from PySide6.QtCore import QRect

    from sprigcast.app import card
    from sprigcast.app import face_filters_window as g

    for wide, high in ((1024, 728), (1366, 728), (1920, 1040)):
        for module in (card, g):
            monkeypatch.setattr(module, "screen_room", lambda _w, r=QRect(0, 0, wide, high): r)
        w, _leaf, _host = window(cf)
        w.show()
        assert w.width() <= wide and w.height() <= high, (wide, high, w.size())
        page = w.area.widget()
        assert page.minimumSizeHint().width() <= w.area.viewport().width()  # nothing cut off at the right
        assert w.kinds.sizeHint().width() <= w.area.width()
        w.close()


def test_settings_and_the_leafs_menu_open_it(cf, monkeypatch):
    opened = []
    monkeypatch.setattr(cf, "_open_gallery", opened.append)
    rows = {}
    host = SimpleNamespace(w="the window")
    cf._menu(SimpleNamespace(host=host), SimpleNamespace(kind="critter_faces"), lambda name, fn: rows.update({name: fn}))
    cf._menu(SimpleNamespace(host=host), SimpleNamespace(kind="camera"), lambda name, fn: rows.update(other=fn))
    assert list(rows) == ["Open the Gallery…"]
    rows["Open the Gallery…"]()
    assert opened == ["the window"]
    assert cf.CritterFacesSource.card_buttons["Filter"][0][0] == "Open the Gallery"
