"""Version 1 drops the bottom status bar: what it said shows in a small card at the bottom middle of the window
while there's something to say, the old-engine warning stays in it while it holds, and nothing takes a strip of
height when all is quiet."""

from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QWidget

from sprigcast.app.notes import Notes


def _window():
    app = QApplication.instance() or QApplication([])
    w = QMainWindow()
    w.setCentralWidget(QWidget())
    w.resize(1000, 700)
    w.notes = Notes(w)
    w.show()
    app.processEvents()
    return app, w


def test_a_message_shows_in_the_card_and_the_status_bar_takes_no_room():
    app, w = _window()
    try:
        assert not w.statusBar().isVisible() and not w.notes.isVisible()
        w.statusBar().showMessage("Undone. Ctrl+Y puts it back.", 3000)
        app.processEvents()
        assert w.notes.isVisible() and w.notes.text() == "Undone. Ctrl+Y puts it back."
        geo = w.notes.geometry()
        assert geo.bottom() < w.height() and abs(geo.center().x() - w.width() // 2) <= 1  # bottom middle, inside
        assert w.statusBar().currentMessage() == "Undone. Ctrl+Y puts it back."  # callers still read it there
        w.resize(600, 500)
        app.processEvents()
        assert w.notes.geometry().right() < w.width()  # a narrow (snapped) window: it follows and fits
        w.statusBar().clearMessage()
        app.processEvents()
        assert not w.notes.isVisible()
    finally:
        w.close()


def test_a_lasting_note_stays_until_it_hides_itself():
    app, w = _window()
    try:
        label = QLabel("Old engine in use (safe mode)")
        label.hide()
        w.notes.add_lasting(label)
        app.processEvents()
        assert not w.notes.isVisible()
        label.show()
        app.processEvents()
        assert w.notes.isVisible()
        w.statusBar().showMessage("Saved.", 1000)
        w.statusBar().clearMessage()
        app.processEvents()
        assert w.notes.isVisible()  # the message went, the warning stays
        label.hide()
        app.processEvents()
        assert not w.notes.isVisible()
    finally:
        w.close()
