"""A new theme painted in place on Apply, with no restart (user 2026-12-04)."""

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _set_theme(name):
    from sprigcast.app import theme

    theme._settings().setValue(theme.THEME_KEY, name)


def test_color_map_pairs_names_and_keeps_fixed_colors():
    from sprigcast.app import restyle, theme

    before = {"PANEL": ["#111111"], "STYLE": ["#111111", "#222222"], "WHITE": ["#ffffff"]}
    after = {"PANEL": ["#eeeeee"], "STYLE": ["#eeeeee", "#dddddd"], "WHITE": ["#fffffe"]}
    mapping = restyle.color_map(before, after)
    assert mapping["#111111"] == "#eeeeee" and mapping["#222222"] == "#dddddd"
    assert "#ffffff" in theme.FIXED_COLORS and "#ffffff" not in mapping
    assert restyle.swap("background: #111111; color: #333333", mapping) == "background: #eeeeee; color: #333333"


def test_a_new_theme_repaints_open_widgets_and_icons(app):
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app import icons, restyle, theme

    _set_theme("slothbloom")
    restyle.apply_new_look(app)  # start from the dark look
    dark_panel, dark_text = theme.PANEL.lower(), theme.TEXT.lower()
    button = QPushButton("Go")
    button.setStyleSheet(f"QPushButton {{ background: {theme.PANEL}; color: {theme.TEXT}; }}")
    button.setIcon(icons.icon("gear", theme.TEXT))
    before_icon = button.icon().cacheKey()
    try:
        _set_theme("morning")
        assert restyle.apply_new_look(app)
        assert theme.PANEL.lower() != dark_panel  # the module itself is the new theme's
        sheet = button.styleSheet().lower()
        assert theme.PANEL.lower() in sheet and dark_panel not in sheet
        assert theme.TEXT.lower() in sheet and dark_text not in sheet
        assert button.icon().cacheKey() != before_icon  # drawn again in the new ink
    finally:
        _set_theme("slothbloom")
        restyle.apply_new_look(app)
    assert theme.PANEL.lower() == dark_panel


def test_on_new_look_hooks_run_and_let_their_widget_go(app):
    from sprigcast.app import restyle

    class Painter:
        def __init__(self):
            self.runs = 0

        def repaint(self):
            self.runs += 1

    p = Painter()
    restyle.on_new_look(p.repaint)
    restyle._run_hooks()
    assert p.runs == 1
    del p
    restyle._run_hooks()  # its reference is gone: dropped, nothing raised
