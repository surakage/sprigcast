"""A card plugin's Style tab: Looks, Before and After, Font File; Tools → Brand Kit (app/card_style.py)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import card_style  # noqa: E402
from sprigcast.core import style  # noqa: E402


def _forget(module: str) -> None:
    """A store plugin imported straight from sprigcast.store leaves the + menu, the API and hotkeys again, so it
    doesn't stay registered for the tests that add it from the store (test_countdown)."""
    import sys

    from sprigcast.control.native import unregister_actions
    from sprigcast.core.source import unregister_module

    from sprigcast import plugin_hooks

    unregister_module(module)
    unregister_actions(module)
    sys.modules.pop(module, None)
    plugin_hooks._HOTKEYS[:] = [h for h in plugin_hooks._HOTKEYS if h[0].__module__ != module]
    plugin_hooks._ITEM_MENUS[:] = [m for m in plugin_hooks._ITEM_MENUS if m.__module__ != module]


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _show_before_after(form):
    """Opens the tab (and sub-tab) the Before and After card sits on, as clicking them does."""
    from sprigcast.app.settings_dialog import _FitTabs

    form._pick_tab(form.tabs.count() - 1)  # Style
    inner = form.tabs.currentWidget().findChild(_FitTabs)
    for index in range(inner.count() if inner is not None else 0):
        form._fit_page(inner, index)
        if form.extras.after.isVisibleTo(form):
            break
    form.extras.refresh()


@pytest.fixture
def form(app, monkeypatch):
    from PySide6.QtCore import QSettings

    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store.countdown import CountdownSource

    QSettings().remove(style.MY_LOOKS_KEY)
    QSettings().remove(style.BRAND_KEY)
    monkeypatch.setattr(style, "_brand", None)
    dialog = SettingsDialog("Countdown", dict(CountdownSource.defaults), dict(CountdownSource.defaults), None,
                            cls=CountdownSource)
    yield dialog
    dialog.deleteLater()
    style._brand = {}
    style.parse_look.cache_clear()
    style._resolve.cache_clear()
    _forget("sprigcast.store.countdown")


def test_a_card_plugin_gets_looks_before_after_and_a_font_file(form):
    assert form.extras is not None
    names = [form.extras.picker.itemData(i) for i in range(form.extras.picker.count())]
    assert set(style.LOOKS) <= set(names) and card_style.BRAND not in names  # no kit yet: no Brand
    # (user 2026-12-09) grouped: a heading over each kind, which can't be picked
    picker = form.extras.picker
    headings = [i for i in range(picker.count()) if str(picker.itemData(i) or "").startswith(card_style.HEADING)]
    assert [picker.itemText(i) for i in headings][:5] == ["SPRIGCAST", "SIMPLE", "BOLD", "SEASONS", "HOLIDAYS"]
    assert not any(picker.model().item(i).isEnabled() for i in headings)
    assert picker.itemData(headings[3] + 1) == "Seasonal (Auto)"
    assert form.extras.picker.currentData() == "Night Canopy"  # what a new card is
    assert "show_badge" not in form.fields and "font_file" not in form.fields
    assert form.values()["font_file"] == ""
    assert form.extras.before.pixmap().isNull()  # (2026-12-08) not drawn while its tab isn't shown: opens quicker
    _show_before_after(form)
    assert not form.extras.before.pixmap().isNull()


def test_picking_a_look_fills_the_form_and_redraws_after(form):
    _show_before_after(form)
    before = form.extras.after.pixmap().cacheKey()
    form.extras._use("Night Canopy Pixel")
    values = form.values()
    assert values["text_color"] == "#ffd866" and values["custom_look"] == style.NIGHT_CANOPY_PIXEL
    assert values["corners"] == "square"
    form.extras.refresh()
    assert form.extras.after.pixmap().cacheKey() != before


def test_save_as_my_look_and_forget_it(form, monkeypatch):
    form.extras._use("Neon")
    monkeypatch.setattr(card_style, "ask_text", lambda *a, **k: ("  My   Neon ", True))
    form.extras.save_mine()
    assert "My Neon" in style.my_looks() and form.extras.picker.currentData() == "My Neon"
    form.extras.forget("My Neon")
    assert "My Neon" not in style.my_looks()


def test_a_look_shared_as_a_file_loads_back(form, tmp_path, monkeypatch):
    form.extras._use("Cozy")
    target = tmp_path / "cozy.sprigcast-look"
    monkeypatch.setattr(card_style.QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    form.extras.share()
    assert target.is_file()
    form.extras._use("Plain")
    monkeypatch.setattr(card_style.QFileDialog, "getOpenFileName", lambda *a, **k: (str(target), ""))
    form.extras.load()
    assert form.values()["custom_look"] == style.LOOKS["Cozy"]["custom_look"]


def test_reset_style_drops_the_font_file(form):
    form.extras.font_file.set_path("/fonts/Pixel.ttf")
    assert form.values()["font_file"] == "/fonts/Pixel.ttf"
    form._reset_style(form.styled)
    assert form.values()["font_file"] == ""


def test_three_colours_fit_the_pop_up(form):
    from PySide6.QtWidgets import QApplication

    form._show_page(1, fit=False)
    form.show()
    QApplication.processEvents()
    from PySide6.QtWidgets import QLabel, QWidget

    colours = [w for w in form.findChildren(QWidget, "sectionCard")
               if [label.text() for label in w.findChildren(QLabel)][:1] == ["Colors"]][0]
    assert colours.minimumSizeHint().width() <= 440 - 44 - 8  # the pop-up less its sides and a scroll bar


def test_brand_kit_saves_and_brand_joins_the_looks(app, monkeypatch):
    from PySide6.QtCore import QSettings

    QSettings().remove(style.BRAND_KEY)
    monkeypatch.setattr(style, "_brand", None)
    card = card_style.BrandKitCard(None)
    try:
        card.name.setText("Sloth Den")
        card.colour_rows[0][1].setText("#1f3a2b")
        card.colour_rows[1][0].setText("gold")  # a colour word: said so
        card.colour_rows[1][1].setText("#e7b84a")
        card._refresh()
        assert "gold" in card.note.text()
        card.colour_rows[1][0].setText("honey")
        card.accept()
        assert style.brand()["colors"] == {"brand-1": "#1f3a2bff", "honey": "#e7b84aff"}
        assert card_style.BRAND in card_style.every_look()
    finally:
        card.deleteLater()
        style._brand = {}
        style.parse_look.cache_clear()
        style._resolve.cache_clear()
