"""(Petal, overnight 01-02) a pop-up head's line icon is about 20 px tall, its left edge in line with the words under
it and 12 px before the title (it was 14 px in the middle of a 30 px box, 10 px right of the body)."""

from PySide6.QtWidgets import QApplication, QLabel


def test_the_head_icon_lines_up_with_the_body():
    QApplication.instance() or QApplication([])
    from sprigcast.app.card import CardDialog

    for tile in (("mixer", "orange"), ("chat", "teal"), ("in", "blue")):
        d = CardDialog("Add a Sound")
        words = QLabel("Words under the head")
        d.body.addWidget(words)
        d.flat_shell(tile)
        d.add_buttons("Save")
        d.show()
        QApplication.processEvents()
        mark = d.findChild(QLabel, "popHeadMark")
        x = lambda w: w.mapTo(d, w.rect().topLeft()).x()  # noqa: E731
        assert 17 <= max(mark.width(), mark.height()) <= 22, tile
        assert x(mark) == x(words), tile
        assert x(d.heading) - x(mark) - mark.width() == 12, tile
        d.close()
