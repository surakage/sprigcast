"""Lichen's build 19 Ubuntu clips (GNOME's 11 pt text): names a step smaller or on two lines before "…",
the inspector's Also pill under a long name, Build's tool row refit when a part grows."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QBoxLayout, QPushButton, QWidget  # noqa: E402

from sprigcast.app.card import NameRow, ShrinkEdit  # noqa: E402
from sprigcast.app.fit import draw_name, fit_font  # noqa: E402

app = QApplication.instance() or QApplication([])


def test_fit_font_shrinks_a_little_and_no_more():
    font = QFont()
    font.setPixelSize(20)
    text = "Starting soon (vertical)"
    whole = QFontMetrics(font).horizontalAdvance(text)
    assert fit_font(font, text, whole + 5) is font  # fits: untouched
    smaller = fit_font(font, text, whole * 0.9)
    assert smaller.pixelSize() < 20 and QFontMetrics(smaller).horizontalAdvance(text) <= whole * 0.9
    least = fit_font(font, text, 10)
    assert least.pixelSize() >= round(20 * 0.82) - 1  # never tiny: the caller's "…" takes over


def test_draw_name_uses_two_lines_when_the_row_is_tall_enough():
    font = QFont()
    font.setPixelSize(14)
    image = QImage(200, 60, QImage.Format.Format_ARGB32)
    image.fill(0)
    p = QPainter(image)
    drawn, sizes = [], set()
    real = p.drawText

    def record(rect, flags, text):
        drawn.append(text)
        sizes.add(p.font().pixelSize())
        real(rect, flags, text)

    p.drawText = record
    draw_name(p, QRectF(0, 0, 90, 44), "Starting soon (vertical)", font)
    p.end()
    assert len(drawn) == 2 and "…" not in "".join(drawn) and sizes == {14}  # as big as the names that fit one line


def test_also_pill_goes_under_a_long_name_and_back():
    name = ShrinkEdit(18, 13)
    pill = QPushButton("Also in Horizontal")
    row = NameRow(name, pill)
    holder = QWidget()
    row.setParent(holder)
    name.setText("Bloom panel")
    row.resize(500, 40)
    holder.show()
    app.processEvents()
    assert row._box.direction() == QBoxLayout.Direction.LeftToRight
    name.setText("A very long leaf name for the bloom panel")
    row.resize(240, 80)
    app.processEvents()
    assert row._box.direction() == QBoxLayout.Direction.TopToBottom
    name.setText("Short")
    app.processEvents()
    assert row._box.direction() == QBoxLayout.Direction.LeftToRight
    holder.close()


def test_tools_bar_asks_for_a_refit_when_a_part_grows():
    from sprigcast.app.build_stage import ToolsBar

    bar = ToolsBar()
    button = QPushButton("Fit")
    bar.row.addWidget(button)
    asks = []
    bar.resize(120, 40)
    bar.show()
    app.processEvents()
    bar.resized.connect(lambda: asks.append(1))
    button.setText("A much longer word than the bar has room for")
    for _ in range(5):
        app.processEvents()
    assert len(asks) == 1  # once for the new width, not forever
    bar.close()
