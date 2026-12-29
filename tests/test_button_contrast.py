"""Every button reads as a button: its edge stands out from the card, pop-up or panel behind it."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from sprigcast.app import theme  # noqa: E402

MIN_EDGE = 1.8  # the button's edge against what's behind it (the old flat pills were 1.0-1.1)


def _lum(hex_or_colour) -> float:
    from PySide6.QtGui import QColor

    c = QColor(hex_or_colour)

    def ch(x: int) -> float:
        x /= 255
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def _ratio(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app, "slothbloom")
    return app


@pytest.mark.parametrize("surface", ["BG", "CHROME", "PANEL", "CARD", "RAISED"])
def test_button_edge_and_fill_read_on_every_surface(surface):
    back = getattr(theme, surface)
    assert _ratio(theme.BUTTON_EDGE, back) >= MIN_EDGE
    assert _ratio(theme.BUTTON, back) >= 1.15  # the fill itself is a step lighter too


def test_shared_styles_all_draw_an_edge():
    for style in (theme.PILL_STYLE, theme.SMALL_PILL_STYLE, theme.LINK_STYLE, theme.button_style()):
        # (user 2026-12-29 "whole button 3d") the shape is the edge: no drawn rim, its 1 px of room kept, a face well
        # apart from the pane and the 3D finish over it (high contrast keeps the rim)
        assert theme.MARK_3D in style and "border: 1px solid transparent" in style
        assert "border: none" not in style
    assert _ratio(theme.BUTTON_FILL, theme.PANEL) >= MIN_EDGE


def _edge_contrast(top, button: QPushButton) -> float:
    img = top.grab().toImage()
    r = QRect(button.mapTo(top, button.rect().topLeft()), button.size())
    y = r.center().y()
    outside = img.pixelColor(r.left() - 3, y)
    side = max(_ratio(img.pixelColor(x, y), outside) for x in range(r.left(), r.left() + 3))
    # (V1) A raised button stands off its panel by its lit top line and lighter body, over a dark rim: the top
    # edge counts as much as the side one.
    x = r.center().x()
    above = img.pixelColor(x, r.top() - 3)
    top_edge = max(_ratio(img.pixelColor(x, yy), above) for yy in range(r.top(), r.top() + 4))
    return max(side, top_edge)


def test_sign_in_error_cancel_stands_out(app):
    from sprigcast.app.signin_dialog import SignInDialog
    from sprigcast.output.oauth_loopback import SignInError

    def refused(_service):
        raise SignInError("Sign-in was refused.")

    dialog = SignInDialog("youtube", begin=refused, open_url=lambda u: True)
    dialog.show()
    app.processEvents()
    assert dialog.why.text() == "Sign-in was refused."
    assert _edge_contrast(dialog, dialog.cancel_button) >= MIN_EDGE
    dialog.reject()


def test_card_pop_up_cancel_stands_out(app):
    from sprigcast.app.card import CardDialog

    dialog = CardDialog("Rename bloom")
    dialog.add_buttons("Rename")
    dialog.show()
    app.processEvents()
    cancel = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Cancel")
    assert _edge_contrast(dialog, cancel) >= MIN_EDGE
    dialog.reject()


def test_every_x_button_is_the_one_round_drawn_cross():
    """User 2026-11-19: "fix the shape of the x that closes, across the app". The letter × sat small and off
    centre and its button took the letter's shape; every × is now theme.make_cross: a circle, a drawn cross."""
    import os
    import pathlib
    import re

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QPushButton

    QApplication.instance() or QApplication([])
    from sprigcast.app import theme

    button = theme.make_cross(QPushButton("×"), 30)
    assert button.text() == "" and not button.icon().isNull()
    assert (button.minimumSize(), button.maximumSize()) == (button.size(), button.size())
    assert button.width() == button.height() == 30 and "border-radius: 15px" in button.styleSheet()
    app = pathlib.Path(theme.__file__).parent
    lettered = [f"{path.name}:{n}" for path in sorted(app.glob("*.py"))
                for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                if re.search(r'Q(Push|Tool)Button\(\s*"[×✕✖xX]"', line)]
    assert lettered == []
