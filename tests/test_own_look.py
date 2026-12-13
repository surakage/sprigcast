"""U4: menus, tool tips and lists keep SprigCast's font (and tips its colours) after the system changes its look."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtGui import QColor, QFont, QPalette  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolTip  # noqa: E402

from sprigcast.app import theme  # noqa: E402


@pytest.fixture
def app(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.delenv("SPRIGCAST_SYSTEM_FONT", raising=False)
    theme.apply_theme(app)
    if theme._applied != "slothbloom":
        pytest.skip("system look chosen")
    return app


def test_tips_use_the_app_font_and_colours(app):
    assert QToolTip.font() == app.font()
    assert QToolTip.palette().color(QPalette.ColorRole.ToolTipBase) == QColor(theme.PANEL)
    assert QToolTip.palette().color(QPalette.ColorRole.ToolTipText) == QColor(theme.TEXT)


def test_system_look_change_gives_the_font_back(app):
    system = QFont("Sans Serif", 9)
    for name in ("QMenu", "QTipLabel", "QTreeView"):
        app.setFont(system, name)
    QToolTip.setFont(system)
    black = QPalette()
    black.setColor(QPalette.ColorRole.ToolTipBase, QColor("#000000"))
    QToolTip.setPalette(black)
    theme.keep_own_look(app)
    for name in ("QMenu", "QTipLabel", "QTreeView"):
        assert QApplication.font(name) == app.font()
    assert QToolTip.font() == app.font()
    assert QToolTip.palette().color(QPalette.ColorRole.ToolTipBase) == QColor(theme.PANEL)


def test_desktop_font_on_the_app_gives_way_to_sprigcasts(app):
    """(Lichen, Ubuntu 24.04 GNOME, builds 9-10) the whole app came up in Ubuntu's font, and the leaf panel's rows
    were wider than its column."""
    from sprigcast.core.painted import brand_fonts

    brand = brand_fonts()
    if not brand:
        pytest.skip("SprigCast's font couldn't be loaded here")
    was = app.font()
    try:
        system = QFont("DejaVu Sans")
        system.setPointSizeF(was.pointSizeF())
        app.setFont(system)
        theme.keep_own_look(app)
        assert app.font().families()[0] == brand[0]
        assert QApplication.font("QLabel").families()[0] == brand[0]
    finally:
        app.setFont(was)
        theme._same_font_everywhere(app)
