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


def test_a_menu_made_at_start_opens_in_the_apps_font(qapp):
    """The Leaves + Add menu is made once at start: when the system gave menus its own font it kept that one. It
    takes the app's font again as it opens."""
    from PySide6.QtGui import QFont

    from sprigcast.app import theme
    from sprigcast.app.menu_look import click_list

    theme.apply_theme(qapp)
    menu = click_list(None)
    menu.addAction("Camera")
    menu.setFont(QFont("DejaVu Serif", 11))
    menu.aboutToShow.emit()
    assert menu.font().family() == qapp.font().family()
    menu.deleteLater()
