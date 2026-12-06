"""(user 2026-12-05, Live Captions mockup) a plugin's own looks show as picture tiles on its Style page: picking one
fills the form in and saves the look's name; the look's drop-down and the shared card looks give way to them."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def _dialog(store_imports_undone, settings=None):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import sprigcast.store.live_captions as captions
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = captions.LiveCaptionsSource
    dialog = SettingsDialog("Live Captions", dict(cls.defaults), {**cls.defaults, **(settings or {})}, None, cls=cls)
    return captions, dialog


def test_captions_looks_are_tiles_that_fill_the_form(store_imports_undone):
    captions, dialog = _dialog(store_imports_undone)
    assert dialog.tile_key == "caption_style" and dialog.look_tiles is not None
    tiles = dialog.look_tiles.tiles
    assert list(tiles)[0] == "Leaf" and set(tiles) == set(captions.STYLE_NAMES.values())
    assert tiles["Leaf"].isChecked() and not tiles["Word Pop"].isChecked()
    assert all(not t.image.isNull() for t in tiles.values())  # each drawn by the captions painter
    assert not dialog.fields["caption_style"].isVisible() and not dialog.fields["corner_sizes"].isVisible()
    tiles["Word Pop"].click()
    values = dialog.values()
    assert values["caption_style"] == "word_pop" and values["all_caps"] is True and values["text_outline"] == 5
    assert tiles["Word Pop"].isChecked() and not tiles["Leaf"].isChecked()
    dialog.close()


def test_a_saved_look_opens_picked(store_imports_undone):
    _captions, dialog = _dialog(store_imports_undone, {"caption_style": "film"})
    assert dialog.look_tiles.tiles["Film"].isChecked()
    dialog.close()


def test_card_plugins_keep_the_shared_looks():
    from sprigcast.app import look_tiles

    assert look_tiles.look_key({"A": {"x": 1}}, {"x": 0}, {"x": ()}) is None  # one look: nothing to pick between
    assert look_tiles.look_key({"A": {"x": 1}, "B": {"x": 1}}, {"x": 0}, {"x": ()}) is None  # not a look's own
    assert look_tiles.look_key({"A": {"x": 1}, "B": {"x": 2}}, {"x": 0}, {"x": ()}) == "x"
