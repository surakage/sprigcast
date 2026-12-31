"""(Petal, build 16) Enter in a pop-up's text box pressed an unrelated button (New Folder in Rewards, Mute in
Video, Apps in App Sound): it presses the pop-up's own default button, or nothing."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _pop(with_default: bool):
    from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.card import CardDialog

    d = CardDialog("Test")
    box, other = QLineEdit(), QPushButton("New Folder")
    d.body.addWidget(box) if hasattr(d, "body") else d.layout().addWidget(box)
    d.layout().addWidget(other)
    pressed = []
    other.clicked.connect(lambda: pressed.append("other"))
    if with_default:
        save = QPushButton("Save")
        save.setDefault(True)
        save.setProperty("enterPresses", True)
        save.clicked.connect(lambda: pressed.append("save"))
        d.layout().addWidget(save)
    d.show()
    box.setFocus()
    app.processEvents()
    return app, d, box, other, pressed


def _enter(widget):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.keyClick(widget, Qt.Key.Key_Return)


def test_enter_in_a_box_presses_nothing_without_a_default():
    app, d, box, other, pressed = _pop(False)
    try:
        _enter(box)
        assert pressed == []
    finally:
        d.close()


def test_enter_in_a_box_presses_save_and_a_focused_button_itself():
    app, d, box, other, pressed = _pop(True)
    try:
        _enter(box)
        assert pressed == ["save"]
        other.setFocus()
        app.processEvents()
        _enter(other)
        assert pressed == ["save", "other"]
    finally:
        d.close()
