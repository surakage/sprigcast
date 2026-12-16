"""Lichen's Ubuntu checks on 0.6 test build 14 (2026-12-15)."""
import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_blooms_sprigs_add_stays_whole_with_wider_type(qapp):
    """The green + beside Blooms | Sprigs came out a sliver in the narrow column with Ubuntu's type: the tabs take
    the small list's padding when the roomy one doesn't fit, so the + keeps its whole 30 px."""
    from PySide6.QtGui import QFont

    from sprigcast.app.library import Library, LibraryTree

    lib = Library(LibraryTree())
    font = QFont(lib.font())
    font.setPointSizeF(font.pointSizeF() * 1.4)  # a desktop's wider type
    lib.setFont(font)
    lib.resize(208, 500)
    lib.show()
    qapp.processEvents()
    assert lib.small
    qapp.processEvents()
    add = lib.add.geometry()
    assert add.width() == 30 and add.right() <= lib.width() - 8
    lib.setFont(QFont(qapp.font()))
    lib.resize(290, 500)
    qapp.processEvents()
    assert not lib.small  # room again: the roomy tabs come back
    lib.close()


def test_blooms_sprigs_add_keeps_30_px_when_the_buttons_have_wider_type(qapp):
    """(Lichen, Ubuntu build 15) the + still came out 13 px: the tab buttons had the desktop's wider button font
    (Cantarell), not the card's. The tabs give way, never the +."""
    from PySide6.QtGui import QFont

    from sprigcast.app.library import Library, LibraryTree

    was = qapp.font("QPushButton")
    wide = QFont(was)
    wide.setPointSizeF(wide.pointSizeF() * 1.4)
    qapp.setFont(wide, "QPushButton")  # the desktop's wider button type
    lib = Library(LibraryTree())
    lib.resize(208, 500)
    lib.show()
    for _ in range(3):
        qapp.processEvents()
    add = lib.add.geometry()
    assert add.width() == 30 and add.right() <= lib.width() - 8
    assert lib.tabs_pill.geometry().right() < add.left()
    from PySide6.QtGui import QFontMetrics

    for button in lib.tab_buttons.values():  # the words whole: smaller type, never cut
        bold = QFont(button.font())
        bold.setWeight(QFont.Weight.Bold)
        assert QFontMetrics(bold).horizontalAdvance(button.text()) <= button.width()
    lib.close()
    qapp.setFont(was, "QPushButton")


def test_a_menu_made_at_start_opens_in_the_apps_font(qapp):
    """The Leaves + Add menu is made once at start: when the system gave menus its own font it kept that one. It
    takes the app's font again as it opens."""
    from PySide6.QtGui import QFont

    from sprigcast.app import theme
    from sprigcast.app.menu_look import click_list

    sheet, palette, font = qapp.styleSheet(), qapp.palette(), qapp.font()
    theme.apply_theme(qapp)
    try:
        menu = click_list(None)
        menu.addAction("Camera")
        menu.setFont(QFont("DejaVu Serif", 11))
        menu.aboutToShow.emit()
        assert menu.font().family() == qapp.font().family()
        menu.deleteLater()
    finally:  # the app's look goes back: later tests (the 1024-wide window's tools) see the plain one
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)
        qapp.setFont(font)
