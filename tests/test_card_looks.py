"""Card looks beyond colours (user 2026-12-04: "allow streamers to edit the same extent so they can create their own
unique version", "not just for pixels", their own brand): core/style.py's lines, Looks, Brand kit, shared files."""

import json
import os
import zipfile

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core import cards, style  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


class Store(dict):
    """Stands in for QSettings."""

    def value(self, key, default=None):
        return self.get(key, default)

    def setValue(self, key, value):
        self[key] = value


@pytest.fixture
def kit(monkeypatch):
    store = Store()
    monkeypatch.setattr(style, "_brand", None)
    yield store
    style._brand = {}
    style.parse_look.cache_clear()
    style._resolve.cache_clear()


def _pixels(look_text: str, width: int = 520, **settings):
    look = cards.look_of({"custom_look": look_text, **settings})
    image = cards.paint(width, cards.Words("4:37", "Starting soon", small_on_top=True, vine=0.5), look=look)
    data = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4)
    return look, data[:, :image.width()].copy()


def test_every_new_line_is_read(app):
    look = style.resolve({"custom_look": """
        corners: pixel 6; border: 6 #d8b24c double; inner: 6 #0b1a12; glow: 10 #4fc3f7
        small-colour: #4fc3f7; big-shadow: pixel #0b1a12; bar: blocks 18 6; bar-track: #183526
        card: gradient #2a1b3d #0b0614 90; opacity: 80%; shadow: 0 6 12 #000000aa
        big-font: Pixelify Sans; big-weight: 900; small-italic: on; letter-spacing: 2px; text-transform: uppercase
        text-align: left; big-outline: 2 black; small-position: below; bar-color: gradient #ff0 #f0f
        bar-ends: square; bar-position: top; padding: 12px 20px"""})
    assert look.problems == ()
    assert (look.corners, look.pixel, look.border_width, look.border_style) == ("pixel", 6.0, 6.0, "double")
    assert (look.inner_width, look.glow_radius, look.label) == (6.0, 10.0, "#4fc3f7ff")
    assert look.digits == "pixel" and look.bar == "blocks" and look.bar_track == "#183526ff"
    assert look.gradient == ("#2a1b3dff", "#0b0614ff", 90.0) and look.opacity == 0.8
    assert look.shadow_spec == (0.0, 6.0, 12.0, "#000000aa") and not look.shadow
    assert (look.big_font, look.big_weight, look.small_italic) == ("Pixelify Sans", 900, True)
    assert look.big_spacing == look.small_spacing == 2.0 and look.big_case == look.small_case == "upper"
    assert (look.align, look.big_outline, look.small_position) == ("left", (2.0, "#000000ff"), "bottom")
    assert look.bar_gradient == ("#ffff00ff", "#ff00ffff") and look.bar_ends == "square"
    assert look.bar_position == "top" and look.padding == 12.0


def test_more_corners_borders_and_text_shadows():
    each = style.resolve({"custom_look": "corners: 40 14 40 14; border: 3 pink dashed; big-shadow: 0 3 4 #000"})
    assert each.corner_each == (40.0, 14.0, 40.0, 14.0) and each.border_style == "dashed"
    assert each.digits == "drop 0 3 4"
    cut = style.resolve({"custom_look": "corners: cut 18; border: gradient 4 #ff3df2 #7df9ff; big-glow: #ff3df2"})
    assert (cut.corners, cut.pixel, cut.border_width) == ("cut", 18.0, 4.0)
    assert cut.border_gradient == ("#ff3df2ff", "#7df9ffff") and cut.digits == "glow"


@pytest.mark.parametrize("text", [
    "corners: pixel 900", "bar: blocks -5", "opacity: 0", "card-image: http://evil/x.png", "card-image: notes.txt",
    "big-weight: 950", "align: sideways", "big-shadow: 1 2 3 4 5 #000", "border: gradient #fff", "padding: wide",
])
def test_bad_lines_are_named_and_never_break_a_card(app, text):
    look = cards.look_of({"custom_look": text})
    cards.paint(400, cards.Words("1:00", "x", vine=0.3), look=look)  # draws, whatever the line said
    assert look.problems or text.startswith("corners: pixel")  # a too-big step is held to 24 instead


def test_the_medal_holds_the_cards_mark_or_its_logo(app):
    """User 2026-12-04 took the icons off the old card ("takes up space"); on the medallion card (user 2026-12-24
    "i prefer this design") the medal is the card's left end whatever is in it, so a mark or a logo costs no room."""
    look = cards.look_of({})
    words = cards.Words("4:37", "Starting soon", badge="sprig")
    plain = cards.card_width([words], look)
    assert cards.card_width([cards.Words("4:37", "Starting soon")], look) == plain
    assert cards.card_width([cards.Words("4:37", "Starting soon", art="logo.svg")], look) == plain
    assert not cards.paint(plain, words, look=look).isNull()


@pytest.mark.parametrize("name", list(style.LOOKS))
def test_every_ready_made_look_draws(app, name):
    settings = style.apply_look({}, style.LOOKS[name])
    look = cards.look_of(settings)
    assert look.problems == (), name
    image = cards.paint(cards.card_width([cards.Words("4:37", "Starting soon", vine=1.0)], look),
                        cards.Words("4:37", "Starting soon", vine=0.4), look=look)
    assert image.width() > 200 and not image.isNull()


def test_the_pixel_look_is_drawn_the_way_its_lines_say(app):
    look, px = _pixels("corners: pixel 6; border: 6 #d8b24c; inner: 6 #0b1a12; bar: blocks 18 6",
                       card_color="#0b1a12e6")
    h, w = px.shape[:2]
    m = cards.EDGE
    assert px[m + 1, m + 1, 3] == 0  # the stepped corner is cut out
    border = px[h // 2, m + 2]
    assert border[3] > 200 and border[2] > 150 and border[0] < 120  # gold border inside the card (BGRA: blue first)


def test_a_bundled_font_loads_for_the_night_canopy_look(app):
    assert style.bundled_family("pixelify sans") == "Pixelify Sans"
    assert "Pixelify Sans" in style.resolve(style.apply_look({}, style.LOOKS["Night Canopy Pixel"])).families()


def test_a_font_file_without_installing_it(app, tmp_path):
    src = style.Path(style.__file__).parents[1] / "data" / "fonts" / "PixelifySans-Bold.ttf"
    picked = tmp_path / "picked" / "MyFont.ttf"
    picked.parent.mkdir()
    picked.write_bytes(src.read_bytes())
    kept = style.add_font_file(picked, tmp_path / "Fonts")
    assert kept.parent == tmp_path / "Fonts" and style.file_family(str(kept)) == "Pixelify Sans"
    look = style.resolve({"font_file": str(kept)})
    assert look.families()[0] == "Pixelify Sans"
    with pytest.raises(ValueError):
        style.add_font_file(tmp_path / "notes.txt", tmp_path / "Fonts")


def test_my_looks_are_kept_and_shared_as_a_file(app, tmp_path):
    store = Store()
    mine = {"text_color": "#ffffff", "custom_look": "corners: cut 12\nglow: 8 pink", "font": "Georgia"}
    style.save_my_look("Pink Cut", mine, store)
    assert style.my_looks(store)["Pink Cut"]["custom_look"] == "corners: cut 12\nglow: 8 pink"
    with pytest.raises(ValueError):
        style.save_my_look("Neon", mine, store)  # a ready-made look's name
    shared = style.export_look(tmp_path / "pink.sprigcast-look", "Pink Cut", mine)
    name, look = style.import_look(shared, tmp_path / "in")
    assert name == "Pink Cut" and look["custom_look"] == mine["custom_look"] and look["font"] == "Georgia"
    assert style.forget_my_look("Pink Cut", store) == {}
    bad = tmp_path / "bad.sprigcast-look"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("look.json", json.dumps({"sprigcast": "look", "look": {"font_file": "../../evil.ttf"}}))
        z.writestr("files/evil.ttf", b"x")
    name, look = style.import_look(bad, tmp_path / "in2")
    assert look["font_file"] == str(tmp_path / "in2" / "evil.ttf")  # by name only, inside the folder


def test_the_brand_kit_is_used_by_name_everywhere(app, kit, tmp_path):
    style.set_brand({"colors": {"brand-1": "#102030", "brand-2": "#ff7eb6", "berry": "#aa3366", "x": "bogus"},
                     "title_font": "Georgia", "frame": str(tmp_path / "frame.png")}, kit)
    assert style.brand(kit)["colors"] == {"brand-1": "#102030ff", "brand-2": "#ff7eb6ff", "berry": "#aa3366ff"}
    look = style.resolve({"card_color": "brand-1", "custom_look": "accent: berry; big-font: brand-title; "
                                                                   "card-image: brand-frame stretch"})
    assert (look.card, look.accent) == ("#102030ff", "#aa3366ff")
    assert look.families(look.big_font)[0] == "Georgia"
    assert look.card_image == str(tmp_path / "frame.png") and look.card_image_fit == "stretch"
    style.set_brand({"colors": {"brand-1": "#000000"}}, kit)  # change the kit: every card follows
    assert style.resolve({"card_color": "brand-1"}).card == "#000000ff"
    shared = style.export_brand(tmp_path / "kit.sprigcast-brand")
    assert style.import_brand(shared, tmp_path / "in")["colors"] == {"brand-1": "#000000ff"}
    assert style.brand_look()["card_color"] == "brand-1"


def test_colours_from_a_logo(app, tmp_path):
    from PySide6.QtGui import QColor, QImage

    image = QImage(40, 40, QImage.Format.Format_ARGB32)
    image.fill(QColor("#e04060"))
    for x in range(10):
        for y in range(40):
            image.setPixelColor(x, y, QColor("#2080e0"))
    image.save(str(tmp_path / "logo.png"))
    found = style.colours_from_image(tmp_path / "logo.png")
    red, blue = (QColor(c) for c in found[:2])  # most used first; edges blend into a few more
    assert red.red() > 200 and red.blue() < 140 and blue.blue() > 200 and blue.red() < 80


@pytest.fixture
def countdown_module():
    import sys

    from sprigcast.control.native import unregister_actions
    from sprigcast.core.source import unregister_module
    from sprigcast.store import countdown

    yield countdown
    unregister_module("sprigcast.store.countdown")  # imported straight: off the + menu again for test_countdown
    unregister_actions("sprigcast.store.countdown")
    sys.modules.pop("sprigcast.store.countdown", None)
    from sprigcast import plugin_hooks

    module = "sprigcast.store.countdown"
    plugin_hooks._HOTKEYS[:] = [h for h in plugin_hooks._HOTKEYS if h[0].__module__ != module]
    plugin_hooks._ITEM_MENUS[:] = [m for m in plugin_hooks._ITEM_MENUS if m.__module__ != module]


def test_just_numbers_draws_the_time_alone(countdown_module):
    """User 2026-12-05: the numbers by themselves, no card, bar or small words."""
    countdown = countdown_module
    base = countdown.CountdownSource.defaults
    settings = style.apply_look(dict(base), style.LOOKS["Just Numbers"], base)
    look = style.resolve(settings, base)
    assert {"vine", "label"} <= look.hidden
    image = countdown.paint_fitted("4:37", "", settings, True, 0.5, True)
    corner = image.pixelColor(2, 2)
    assert corner.alpha() == 0  # no card behind the numbers


def test_a_brand_colour_named_like_a_colour_word_is_kept_under_its_own_name():
    kit = style._clean_brand({"colors": {"gold": "#e7b84a", "honey": "#f2c14e"}})
    assert kit["colors"] == {"gold-brand": "#e7b84aff", "honey": "#f2c14eff"}


def test_night_canopy_pixel_numbers_are_press_start_2p():
    """User, V1 build 7 on the PC (2026-12-05): Pixelify's 5 read as an S or an 8 in the big numbers. The Look draws
    them in Press Start 2P (SIL OFL, shipped unmodified) and keeps Pixelify Sans for the small words."""
    from importlib import resources

    from sprigcast.core import style

    rules = style.LOOKS["Night Canopy Pixel"]["custom_look"]
    assert "big-font: Press Start 2P" in rules and "small-font: Pixelify Sans" in rules
    fonts = resources.files("sprigcast.data").joinpath("fonts")
    assert fonts.joinpath(style.BUNDLED_FONTS["press start 2p"]).is_file()
    assert 'Reserved Font Name "Press Start 2P"' in fonts.joinpath("PressStart2P-OFL.txt").read_text()
