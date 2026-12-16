"""The Stand By card (user 2026-12-11): a joke "PLEASE STAND BY" card shown in place of a camera."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from sprigcast.app import stand_by_menu  # noqa: E402
from sprigcast.core import stand_by  # noqa: E402

app = QApplication.instance() or QApplication([])


class Leaf:
    def __init__(self, kind, settings=None):
        self.kind, self.settings = kind, settings or {}


def test_every_style_paints_wide_and_tall_and_is_kept():
    for style in stand_by.STYLES:
        for w, h in ((1280, 720), (608, 1080), (320, 180)):
            image = stand_by.paint(style, stand_by.JOKES[3], w, h)
            assert (image.width(), image.height()) == (w, h)
    again = stand_by.paint("dark", stand_by.JOKES[3], 320, 180)
    assert again is stand_by.paint("dark", stand_by.JOKES[3], 320, 180)  # drawn once per size


def test_the_words_are_on_the_card():
    image = stand_by.paint("bars", "", 1280, 720)
    middle = {image.pixelColor(x, 470).name() for x in range(0, 1280, 4)}
    assert "#ffd640" in middle or len(middle) > 2  # the yellow title in the black band


def test_kept_pictures_stay_few():
    for w in range(100, 140):
        stand_by.paint("light", "", w, 100)
    assert len(stand_by._PAINTED) <= stand_by.MOST_KEPT


def test_jokes_never_repeat_back_to_back():
    seen = [stand_by.next_joke() for _ in range(30)]
    assert all(a != b for a, b in zip(seen, seen[1:]))


def test_cameras_and_phones_can_stand_by_text_cannot():
    assert stand_by_menu.can_stand_by(Leaf("camera"))
    assert stand_by_menu.can_stand_by(Leaf("android_screen"))
    assert stand_by_menu.can_stand_by(Leaf("browser", {"phone": "abc"}))
    assert not stand_by_menu.can_stand_by(Leaf("browser"))
    assert not stand_by_menu.can_stand_by(Leaf("text"))


def test_menu_switches_stand_by_and_picks_a_joke_unless_own_line():
    leaf, calls = Leaf("camera"), []
    menu = QMenu()
    stand_by_menu.fill(menu, leaf, lambda: calls.append(1), lambda now: ("", False))
    toggle = next(a for a in menu.actions() if a.text() == "Stand By")
    toggle.setChecked(True)
    assert leaf.settings["stand_by"] and leaf.settings["stand_by_line"] in stand_by.JOKES and calls
    toggle.setChecked(False)
    assert not leaf.settings["stand_by"]
    own = Leaf("camera", {"stand_by_own": True, "stand_by_line": "Back in five"})
    stand_by_menu.set_on(own, True)
    assert own.settings["stand_by_line"] == "Back in five"


def test_menu_style_and_own_line():
    leaf = Leaf("camera")
    menu = QMenu()
    stand_by_menu.fill(menu, leaf, lambda: None, lambda now: ("Snack break", True))
    card = next(a.menu() for a in menu.actions() if a.menu() is not None)
    next(a for a in card.actions() if a.text() == "Canopy Light").trigger()
    assert leaf.settings["stand_by_style"] == "light"
    next(a for a in card.actions() if a.text().startswith("Your Own Line")).trigger()
    assert leaf.settings["stand_by_own"] and leaf.settings["stand_by_line"] == "Snack break"


def test_surprise_me_picks_a_new_style_each_time():
    leaf = Leaf("camera", {"stand_by_style": "random"})
    looks = []
    for _ in range(12):
        stand_by_menu.set_on(leaf, True)
        looks.append(leaf.settings["stand_by_look"])
        assert stand_by.shown(leaf.settings)[0] == looks[-1] in stand_by.STYLES
    assert all(a != b for a, b in zip(looks, looks[1:])) and len(set(looks)) > 2
    assert stand_by.shown({"stand_by_style": "paused"}) == ("paused", "")


def test_privacy_covers_are_choices_with_their_pictures_and_words():
    """(user 2026-12-16) ten privacy cover pictures, each its own Stand By card, drawn wide and tall."""
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.instance() or QGuiApplication([])
    from sprigcast.core import stand_by

    assert len(stand_by.PICTURES) == 10 and set(stand_by.PICTURES) <= set(stand_by.STYLES)
    for key in stand_by.PICTURES:
        assert key in stand_by.STYLE_NAMES and key in stand_by.WORDS
        picture = stand_by.sticker(key)
        assert picture is not None and max(picture.width(), picture.height()) <= 512
        for w, h in ((640, 360), (360, 640)):
            image = stand_by.paint(key, "", w, h)
            assert (image.width(), image.height()) == (w, h)
            middle = image.pixelColor(w // 4 if w > h else w // 2, h // 2 if w > h else h // 3)
            assert middle.name() != "#14211b"  # the sticker is drawn, not just the background
