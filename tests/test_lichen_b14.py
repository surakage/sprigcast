"""Lichen's Ubuntu checks on 0.6 test build 14 (2026-12-15)."""
import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _add_box(lib):
    from PySide6.QtCore import QPoint, QRect

    top_left = lib.add.mapTo(lib, QPoint(0, 0))
    return QRect(top_left, lib.add.size())


def test_blooms_sprigs_add_stays_whole_with_wider_type(qapp):
    """The green + by Blooms came out a sliver in the narrow column with Ubuntu's type. (Left column 12-27: one
    list, the Blooms bar's quiet + is 24 px; one plain list 12-28: 28 px, Petal ONE-PANEL-SPEC.) Wider type never squeezes it or pushes it past the card."""
    from PySide6.QtGui import QFont

    from sprigcast.app.library import Library, LibraryTree

    lib = Library(LibraryTree())
    font = QFont(lib.font())
    font.setPointSizeF(font.pointSizeF() * 1.4)  # a desktop's wider type
    lib.setFont(font)
    lib.resize(208, 500)
    lib.show()
    for _ in range(3):
        qapp.processEvents()
    add = _add_box(lib)
    assert add.width() == 28 and add.height() == 28 and add.right() <= lib.width() - 4
    lib.close()


def test_blooms_sprigs_add_keeps_30_px_when_the_buttons_have_wider_type(qapp):
    """(Lichen, Ubuntu build 15) the + came out 13 px with the desktop's wider button font (Cantarell). The +
    keeps its size whatever the button type."""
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
    add = _add_box(lib)
    assert add.width() == 28 and add.right() <= lib.width() - 4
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
