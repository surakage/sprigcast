"""SprigCast's own color picker, and the settings form's swatches, sliders, looks and preview."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QLabel, QSlider


@pytest.fixture()
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ColorPickerTest")
    QSettings().clear()
    yield app
    QSettings().clear()


def test_codes_read_and_written_with_the_see_through_part_last():
    from sprigcast.app.color_picker import color_of, hex_of

    half = color_of("#ff5fa280")
    assert (half.red(), half.green(), half.blue(), half.alpha()) == (255, 95, 162, 128)
    assert hex_of(half) == "#ff5fa280" and hex_of(half, alpha=False) == "#ff5fa2"
    assert hex_of(color_of("#3FCF8E")) == "#3fcf8e" and hex_of(color_of("3fcf8eff")) == "#3fcf8e"
    assert color_of("#fff").isValid() and not color_of("#12345").isValid() and not color_of("green").isValid()
    assert not color_of("").isValid()


def test_the_picker_keeps_bars_code_and_square_in_step(app):
    from sprigcast.app.color_picker import BRAND, ColorPicker, recent

    pick = ColorPicker("#ff5fa2cc")
    assert pick.text() == "#ff5fa2cc" and pick.hex.text() == "#ff5fa2cc"
    assert pick.opacity_note.text() == "80%"
    pick.opacity_bar.moved.emit(1.0)
    assert pick.text() == "#ff5fa2" and pick.opacity_note.text() == "100%"
    pick.hex.setText("#00ff00")
    pick.hex.textEdited.emit("#00ff00")
    assert pick.color().green() == 255 and abs(pick.hue - 1 / 3) < 0.01 and pick.hex.text() == "#00ff00"
    pick.hex.textEdited.emit("#00ff")  # half typed: nothing moves, the box keeps it
    assert pick.color().green() == 255
    pick.square.moved.emit(0.0, 0.5)  # a gray keeps the hue the square is on
    assert pick.color().red() == pick.color().green() == pick.color().blue() and abs(pick.hue - 1 / 3) < 0.01
    pick._show(QColor(BRAND[1]))
    assert pick.text() == BRAND[1]
    pick.now.click()  # back to the color it opened with
    assert pick.text() == "#ff5fa2cc"
    pick.accept()
    assert recent()[0] == "#ff5fa2cc"
    solid = ColorPicker("#ff5fa280", alpha=False)  # where see-through isn't taken: no Opacity, a solid color
    assert solid.text() == "#ff5fa2" and solid.opacity_bar.parent() is None


def test_recent_colors_newest_first_no_repeats(app):
    from sprigcast.app.color_picker import RECENT_MOST, recent, remember

    for i in range(RECENT_MOST + 3):
        remember(f"#0000{i:02x}")
    remember("#000005")
    got = recent()
    assert len(got) == RECENT_MOST and got[0] == "#000005" and got.count("#000005") == 1


def test_settings_form_swatches_slider_looks_and_preview(app, monkeypatch):
    from sprigcast.app import color_picker
    from sprigcast.app.color_picker import Swatch
    from sprigcast.app.settings_dialog import SettingsDialog

    class Glow:
        defaults = {"shape": "straight", "start_color": "#3fcf8e", "middle_color": "", "angle": 90, "width": 1920}
        choices = {"shape": (("round", "Round"), ("straight", "Straight"))}
        ranges = {"angle": (0, 360, 1, "°")}
        looks = {"Dusk": {"shape": "round", "start_color": "#b388ff", "angle": 45, "not_a_field": 1}}
        preview = True

    class Grab:
        every_ms = 100

        def __init__(self):
            self.shown = []

        def show(self, settings):
            self.shown.append(dict(settings))

        def __call__(self, _id, back, raw, limit, **_more):
            back(None)

        def stop(self):
            pass

    grab = Grab()
    dlg = SettingsDialog("Glow", Glow.defaults, {**Glow.defaults, "volume": 0.5}, None, cls=Glow, grab=grab)
    dlg.show()
    app.processEvents()
    assert dlg.preview is not None  # the Preview card
    dlg.preview_timer.timeout.emit()
    assert grab.shown[-1]["angle"] == 90 and grab.shown[-1]["volume"] == 0.5  # what the form doesn't show rides along
    slider = dlg.findChild(QSlider)
    slider.setValue(200)
    assert dlg.values()["angle"] == 200 and dlg.fields["angle"].suffix() == ""  # (user 2026-12-03) unit beside it
    assert any(label.text() == "°" for label in dlg.findChildren(QLabel))
    dlg.fields["angle"].setValue(30)
    assert slider.value() == 30
    dlg.look_buttons["Dusk"].click()
    assert dlg.values() == {"shape": "round", "start_color": "#b388ff", "middle_color": "", "angle": 45, "width": 1920}
    swatches = dlg.findChildren(Swatch)
    assert [s.color.isValid() for s in swatches] == [True, False]  # the empty one shows as none
    monkeypatch.setattr(color_picker, "pick_color", lambda *a, **k: QColor(255, 0, 0, 128))
    swatches[1].click()
    assert dlg.values()["middle_color"] == "#ff000080" and swatches[1].color.alpha() == 128
    dlg.fields["middle_color"].clear()
    assert not swatches[1].color.isValid()
    monkeypatch.setattr(color_picker, "pick_color", lambda *a, **k: QColor())  # cancelled: left as it was
    swatches[0].click()
    assert dlg.values()["start_color"] == "#b388ff"
    plain = SettingsDialog("Glow", Glow.defaults, dict(Glow.defaults), None, cls=Glow)  # no engine: no preview
    assert getattr(plain, "preview", None) is None
    dlg.close()


def test_color_codes_show_six_digits_and_keep_see_through():
    """(user 2026-12-24 "yes", Petal) the code box shows #rrggbb; a see-through colour says how solid it is."""
    from sprigcast.app import settings_dialog as sd

    assert sd._six_digits("#11223380") == "#112233"
    assert sd._six_digits("#abc") == "#aabbcc"
    assert sd._six_digits("gold") == "gold"
    assert sd._solid_share("#11223380") == 50
    assert sd._solid_share("#112233") is None and sd._solid_share("") is None
    assert sd._with_alpha("#445566", "#11223380") == "#44556680"  # the see-through part stays
    assert sd._with_alpha("#44556640", "#11223380") == "#44556640"  # 8 digits pasted win
    assert sd._with_alpha("#445566", "#112233") == "#445566"
    assert sd._with_alpha("", "#11223380") == ""
    assert sd._with_alpha("#44", "#112233") == "#44"  # not a colour: stays as typed
