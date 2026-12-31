"""The 3D finish of the app's raised buttons (user 2026-12-29 "whole button 3d but the icon line art style", "dont make
it too shiny and make sure everything is aligned evenly inside the buttons")."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from sprigcast.app import bevel, icons, theme


@pytest.fixture
def app():
    found = QApplication.instance() or QApplication([])
    theme.fit_widgets()
    return found


def _alpha(state, x, y, w=120, h=36, r=18.0):
    return QColor(bevel._draw(w, h, r, 2.0, state).pixelColor(int(x * 2), int(y * 2)))


def test_light_on_top_dark_at_the_foot_and_clear_in_the_middle():
    top, middle, foot = (_alpha(bevel.READY, 60, y) for y in (1, 18, 35))
    assert top.lightness() > 200 and 0 < top.alphaF() < 0.2  # a soft light, not a white line
    assert middle.alpha() == 0  # never over the words
    assert foot.lightness() < 40 and foot.alphaF() > 0.3
    assert _alpha(bevel.READY, 0, 0).alpha() == 0  # outside the round corner


def test_both_sides_are_the_same():
    for y in (6, 18, 30):
        assert abs(_alpha(bevel.READY, 1, y).alpha() - _alpha(bevel.READY, 118.6, y).alpha()) <= 1


def test_pressed_darkens_the_whole_face_and_off_is_quieter():
    assert _alpha(bevel.PRESSED, 60, 18).alphaF() > 0.1
    assert _alpha(bevel.OFF, 60, 35).alphaF() < _alpha(bevel.READY, 60, 35).alphaF()


def test_drawings_are_kept_but_not_without_end(app):
    first = bevel.picture(100, 30, 15.0, 1.5)
    assert bevel.picture(100, 30, 15.0, 1.5) is first and first.width() == 150
    for w in range(20, 20 + bevel.KEEP + 30):
        bevel.picture(w, 30, 15.0, 1.0)
    assert len(bevel._KEPT) <= bevel.KEEP


def test_a_raised_button_wears_the_finish_and_a_plain_one_does_not(app):
    host = QWidget()
    host.resize(300, 80)
    raised = QPushButton("", host)
    raised.setStyleSheet(theme.button_style(15, "0px"))
    raised.setGeometry(10, 10, 100, 30)
    host.show()
    app.processEvents()
    pic = raised.grab().toImage()
    middle, foot = pic.pixelColor(50, 15).lightness(), pic.pixelColor(50, 28).lightness()
    assert foot < middle * 0.85


def test_high_contrast_stays_flat(app, monkeypatch):
    monkeypatch.setattr(theme, "colors_in_use", "contrast")
    assert bevel.flat()


def test_an_off_button_keeps_one_quiet_look(app):
    for style in (theme.SAVE_COLORS, theme.REMOVE_PILL, theme.button_style()):
        off = style[style.index(":disabled"):]
        assert theme.OFF_FILL in off and theme.OFF_INK in off
    assert theme.contrast(theme.OFF_INK, theme.OFF_FILL) >= 3 if hasattr(theme, "contrast") else True


@pytest.mark.parametrize("name", ["add", "pencil", "gear", "info", "chat"])
def test_a_small_line_button_sits_in_its_middle(app, name):
    seen = {}

    class Spy:
        def __init__(self, p):
            self.p = p

        def __getattr__(self, what):
            return getattr(self.p, what)

        def drawPixmap(self, at, pix):  # noqa: N802
            seen.setdefault("all", []).append((at, pix))
            self.p.drawPixmap(at, pix)
    from PySide6.QtGui import QPainter

    pix = QPixmap(QSize(52, 52))
    pix.setDevicePixelRatio(2.0)
    p = QPainter(pix)
    icons._line_button(Spy(p), name, "#ffffff", 26, 2.0)
    p.end()
    at, line = seen["all"][-1]
    dx, dy = icons.ink_offset(line)
    side = line.width() / line.devicePixelRatio()
    assert abs(at.x() + side / 2 + dx - 13) < 0.3 and abs(at.y() + side / 2 + dy - 13) < 0.3




def test_only_the_picked_side_of_live_and_build_is_raised(app):
    from PySide6.QtWidgets import QToolButton

    from sprigcast.app import lift

    host = QWidget()
    host.resize(300, 80)
    sides = []
    for i in range(2):
        side = QToolButton(host)
        side.setCheckable(True)
        side.setProperty(lift.RAISED_PICK, True)
        side.setStyleSheet(theme.raise_up("QToolButton { border-radius: 14px; }"))
        side.setGeometry(10 + i * 100, 10, 90, 30)
        sides.append(side)
    sides[0].setChecked(True)
    host.show()
    app.processEvents()
    assert lift._lifted(sides[0]) and not lift._lifted(sides[1])


def test_the_shadows_never_ask_a_window_that_makes_its_parts_when_asked(app):
    """(Dew, build 15) the shadows' look for a flat section's bar, getattr(window, "flat_title"), went to Settings'
    __getattr__, which made every page to find it: the window held 2.4 s as it first painted."""
    from PySide6.QtGui import QPaintEvent

    from sprigcast.app import lift

    asked = []

    class Makes(QWidget):
        def __getattr__(self, name):
            asked.append(name)
            raise AttributeError(name)

    host = Makes()
    host.resize(120, 60)
    button = QPushButton(host)
    button.setProperty("liftRadius", 8)
    lifter = lift._Lifter()
    lifter.mode = "dark"
    lifter.hosts[id(host)] = [button]
    lifter.eventFilter(host, QPaintEvent(host.rect()))
    assert "flat_title" not in asked and "paint_bar" not in asked, asked
