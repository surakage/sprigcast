"""Critter Faces' gallery (user 2026-12-24: "set it up like a store or similar that show how it looks the name tapping
enables and disables", "also a preview windows")."""

import sys
import time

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
    monkeypatch.setattr(module, "_file", lambda: tmp_path / "critter-faces.json")  # (never the real settings folder)
    module._SAVED.clear()
    module.WEARERS.clear()
    del module._CAMERAS[:]
    module.PICK.clear()
    module.SEEN["at"] = float("-inf")
    faces.forget()
    yield module
    faces.forget()
    module.PICK.clear()


class Engine:
    """Hands over the camera's own picture, with the filter on it: red, its right half green."""

    def __init__(self):
        self.asked = 0

    def grab_source(self, source_id, back, limit=1920, **_):
        assert source_id == "cam"
        self.asked += 1
        picture = np.zeros((90, 160, 4), np.uint8)
        picture[..., 0] = picture[..., 3] = 255
        picture[:, 80:] = (0, 255, 0, 255)
        back(picture)


def window(cf, engine=None, **settings):
    from PySide6.QtWidgets import QWidget

    from sprigcast.app.face_filters_window import FaceFiltersWindow

    host = QWidget()
    host.engine = engine
    cf.save({**cf.CritterFaces.defaults, "filter": "", "beauty": "", **settings})  # the tool's own settings
    w = FaceFiltersWindow(host, host=host, cf=cf)
    w.kept = host  # the parent, alive as long as the window
    return w, cf, host


def test_every_filter_has_a_tile_with_its_picture(cf):
    from sprigcast.app import face_filters_window as g

    g.PICTURES.clear()
    w, _leaf, _host = window(cf)
    assert set(w.tiles) == {k for k, _ in cf.FILTERS} | {k for k, _ in cf.BEAUTY}
    while w._to_draw:
        w._draw_one()
    assert all(not g.PICTURES[key].isNull() for key in w.tiles)
    assert w.tiles["lion"].text() == "Lion"


def test_a_tap_puts_a_filter_on_and_another_takes_it_off(cf):
    w, _cf, _host = window(cf)
    w.tiles["bunny"].click()
    assert cf.settings()["filter"] == "bunny" and w.tiles["bunny"].isChecked()
    assert cf._SETTINGS["filter"] == "bunny"  # on the camera right away
    w.tiles["fresh"].click()  # a beauty look goes with it
    assert (cf.settings()["filter"], cf.settings()["beauty"]) == ("bunny", "fresh")
    assert w.on_words.text() == "Bunny + Fresh"
    w.tiles["fox"].click()  # one filter at a time
    assert cf.settings()["filter"] == "fox" and not w.tiles["bunny"].isChecked()
    w.tiles["fox"].click()
    assert cf.settings()["filter"] == "" and not w.tiles["fox"].isChecked() and cf.settings()["beauty"] == "fresh"
    w.off.click()
    assert cf.settings()["beauty"] == "" and w.on_words.text() == "Nothing On"
    assert cf.CritterFaces.load_settings()["filter"] == ""  # the same settings its page in Tools > Plugins shows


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


def test_the_preview_is_the_camera_with_the_filter_else_an_example(cf):
    engine = Engine()
    w, _cf, _host = window(cf, engine, filter="fox")
    assert engine.asked == 0 and "example" in w.where.text() and not w.preview.image.isNull()
    now = time.monotonic()
    cf.put_on(["cam"])
    cf.WEARERS["cam"].draw([{"box": (.6, .3, .2, .3), "eyes": ((.65, .4), (.75, .4)), "score": .9, "time": now}], 160, 90, now)
    assert cf.camera_shown()[0] == "cam" and cf.camera_shown()[1] is not None
    w.look()
    w.look()
    assert engine.asked >= 1 and "Your camera" in w.where.text()
    image = w.preview.image
    assert 0 < image.width() <= 160 and 0 < image.height() <= 90
    assert image.pixelColor(image.width() - 3, 5).getRgb()[:3] == (0, 255, 0)  # round the face, in the camera's right half
    cf.put_on([])


def test_the_close_up_stays_inside_the_camera():
    from sprigcast.app.face_filters_window import close_up

    for x, y, gap in ((.05, .05, .03), (.5, .5, .1), (.98, .95, .02)):
        face = {"eyes": ((x - gap / 2, y), (x + gap / 2, y))}
        left, top, wide, high = close_up(face, (0, 0, 1280, 720), 1280, 720, 1.4)
        assert left >= 0 and top >= 0 and left + wide <= 1281 and top + high <= 721 and abs(wide / high - 1.4) < .02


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


def test_its_page_in_tools_plugins_opens_it(cf, monkeypatch):
    from sprigcast.app import face_filters_window as g

    assert g.plugin() is cf  # found as a tool: it has no leaf to find it by
    opened = []
    monkeypatch.setattr(cf, "_open_gallery", opened.append)
    words, method = cf.CritterFaces.page_buttons[0]
    getattr(cf.CritterFaces, method)("the window")
    assert words == "Filter Gallery" and opened == ["the window"]