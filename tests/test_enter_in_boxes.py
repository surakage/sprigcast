"""(user 2026-12-17) Enter in Stream Details' Tags added nothing and closed the pop-up: Enter stays in a box
that takes it (a tag box, a search with its list), and the pop-up stays open."""

import pytest


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_enter_in_a_tag_box_adds_the_tag_and_keeps_the_pop_up_open(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QCompleter, QLineEdit, QPushButton

    from sprigcast.app.card import CardDialog
    from sprigcast.app.tag_field import TagBox

    dialog = CardDialog("Stream Details")
    dialog.add_close()
    tags = TagBox("twitch")
    dialog.body.addWidget(tags)
    search = QLineEdit()
    search.setCompleter(QCompleter(["Just Chatting"]))
    dialog.body.addWidget(search)
    save = QPushButton("Save")  # a pop-up's button: autoDefault, so an Enter the box let through pressed it
    save.clicked.connect(dialog.accept)
    dialog.body.addWidget(save)
    dialog.show()
    QApplication.processEvents()
    tags.box.setFocus()
    QTest.keyClicks(tags.box, "cozy")
    QTest.keyClick(tags.box, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert dialog.isVisible() and tags.tags() == ["cozy"]
    search.setFocus()
    QTest.keyClick(search, Qt.Key.Key_Enter)
    QApplication.processEvents()
    assert dialog.isVisible()
    dialog.close()
