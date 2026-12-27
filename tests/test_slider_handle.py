"""(user 2026-12-27 "slider is clipped make sure this is not an issue across the app again") every slider's round
handle has a square box that sits whole inside the slider, with room above and below, in the app's own look and in
the pop-ups' (theme.v1_controls), in both themes."""

from __future__ import annotations

from types import SimpleNamespace as N

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QSlider, QStyle, QStyleOptionSlider, QVBoxLayout, QWidget  # noqa: E402

from sprigcast.core.source import Source  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _handle(slider: QSlider):
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    return slider.style().subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle,
                                         slider)


def _check(slider: QSlider) -> None:
    handle = _handle(slider)
    assert handle.width() == handle.height(), f"{slider.accessibleName()}: handle {handle} is not round"
    if slider.orientation() == Qt.Orientation.Horizontal:
        assert handle.top() >= 1 and handle.bottom() <= slider.height() - 2, \
            f"{slider.accessibleName()}: handle {handle} cut by a slider {slider.height()} px tall"
    else:
        assert handle.left() >= 1 and handle.right() <= slider.width() - 2


@pytest.mark.parametrize("mode", ["slothbloom", "morning"])
def test_every_slider_handle_is_whole(app, mode):
    from PySide6.QtCore import QSettings

    from sprigcast.app import theme

    QSettings().setValue("general/theme", mode)
    theme.apply_theme(app)
    try:
        host = QWidget()
        host.setStyleSheet(theme.v1_controls())  # the pop-ups' knob
        lay = QVBoxLayout(host)
        plain = QSlider(Qt.Orientation.Horizontal)
        lay.addWidget(plain)
        tall = QSlider(Qt.Orientation.Vertical)
        lay.addWidget(tall)
        loose = QSlider(Qt.Orientation.Horizontal)  # the app's own look, outside any pop-up
        loose.show()
        host.show()
        app.processEvents()
        for slider in (plain, tall, loose):
            _check(slider)

        from sprigcast.app.settings_dialog import SettingsDialog

        cls = type("SliderTest", (Source,), {"__module__": "sprigcast.store.slider_test", "kind": "slider_test",
                                             "defaults": {"wait": 60, "loud": 100.0},
                                             "ranges": {"wait": (0, 600, 5, "s"), "loud": (0.0, 100.0, 0.5, "%")}})
        garden = N(scenes=[], sources=[], bloom_key=lambda i: i)
        dialog = SettingsDialog("Slider Test", dict(cls.defaults), dict(cls.defaults), None, cls=cls,
                                collection=garden)
        dialog.show()
        app.processEvents()
        sliders = [s for s in dialog.findChildren(QSlider) if s.isVisible()]
        assert sliders
        for slider in sliders:
            _check(slider)
        dialog.close()
        host.close()
        loose.close()
    finally:
        QSettings().remove("general/theme")
        theme.apply_theme(app)


def test_zero_word_hides_its_unit(app):
    """(Petal, Mallow) a box showing its zero word ("No Delay") shows no unit after it; the unit keeps its room."""
    from PySide6.QtWidgets import QAbstractSpinBox, QLabel

    from sprigcast.app.settings_dialog import SettingsDialog

    cls = type("ZeroTest", (Source,), {"__module__": "sprigcast.store.zero_test", "kind": "zero_test",
                                       "defaults": {"delay": 0}, "ranges": {"delay": (0, 60, 1, "s")},
                                       "zero_words": {"delay": "No Delay"}})
    garden = N(scenes=[], sources=[], bloom_key=lambda i: i)
    dialog = SettingsDialog("Zero Test", dict(cls.defaults), dict(cls.defaults), None, cls=cls, collection=garden)
    dialog.show()
    app.processEvents()
    box = dialog.fields["delay"]
    assert isinstance(box, QAbstractSpinBox) and box.text() == "No Delay"
    unit = next(u for u in box.parentWidget().findChildren(QLabel) if u.text().strip() == "s")
    width = unit.width()
    assert unit.styleSheet().rstrip().endswith("color: transparent;")
    box.setValue(5)
    app.processEvents()
    assert not unit.styleSheet().rstrip().endswith("color: transparent;")
    assert unit.width() == width
    dialog.close()
