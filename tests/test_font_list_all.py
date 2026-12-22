"""A plugin's Font list holds every font installed on this computer (user 2026-12-22 "add all the fonts available to
windows mac and linux in the list"): the short list first, the rest A-Z after a line, added when the list first
opens so the window still opens fast."""

import pytest

pytest.importorskip("PySide6.QtWidgets")


def test_every_installed_font_is_added_once_when_the_list_opens():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.card import combo
    from sprigcast.app.settings_dialog import BUNDLED_FAMILIES, FontBox
    from sprigcast.core import system_fonts

    everything = system_fonts.installed()
    assert list(everything) == sorted(everything, key=str.lower)
    assert not any(f.startswith(("@", ".")) for f in everything)
    box = combo(cls=FontBox)
    box.setEditable(True)
    box.addItem("SprigCast's Own", "")
    short = everything[0] if everything else "Arial"
    box.addItem(short, short)
    box.setCurrentIndex(1)
    assert box.count() == 2  # nothing more until it's opened
    box._all_fonts()
    box._all_fonts()  # once only
    names = [box.itemData(i) for i in range(box.count()) if box.itemData(i)]
    assert len(names) == len(set(n.lower() for n in names))  # the short list's fonts aren't listed twice
    assert set(everything) | set(BUNDLED_FAMILIES) <= set(names)
    assert box.currentText() == short  # the picked font stays picked


def test_a_typed_font_stays_when_the_rest_are_added():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.card import combo
    from sprigcast.app.settings_dialog import FontBox

    box = combo(cls=FontBox)
    box.setEditable(True)
    box.addItem("SprigCast's Own", "")
    box.setEditText("My Own Font")
    box._all_fonts()
    assert box.currentText() == "My Own Font"
