"""Settings → Look: what a theme looks like before you pick it.

LookPreview paints a small piece of SprigCast (the side menu, a titled section, a button, the action button, a
Live pill, a text box and a level bar) in any theme and color preset, at any text size. ThemeTile is a small
one you click to pick that theme. Nothing here restyles the app: the colors come from theme.palette().
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr

# The System theme is Windows' own look, which SprigCast doesn't draw: a plain light window stands for it.
SYSTEM_COLORS = {
    "BG": "#f3f3f3", "CHROME": "#e6e6e6", "PANEL": "#ffffff", "SECTION": "#ffffff", "SECTION_EDGE": "#c9c9c9",
    "FIELD": "#ffffff", "FIELD_EDGE": "#8a8a8a", "BUTTON": "#e1e1e1", "BUTTON_EDGE": "#adadad",
    "TEXT": "#1b1b1b", "TEXT_BRIGHT": "#000000", "MUTED": "#6b6b6b", "LABEL": "#3a3a3a", "ACCENT": "#0067c0",
    "ACCENT_TEXT": "#ffffff", "SELECT_BG": "#cce4f7", "SELECT_TEXT": "#003e73", "TRACK": "#d6d6d6",
    "WARN": "#c9a400", "BAD": "#c42b1c", "LIVE": theme.LIVE, "LIVE_EDGE": theme.LIVE_EDGE, "EDGE": "#d0d0d0",
    "EDGE_STRONG": "#b0b0b0",
}


_palettes: dict[tuple, dict[str, str]] = {}  # worked out once each: five themes a visit were most of the page's 300 ms


def colors_for(theme_name: str, preset: str = "default") -> dict[str, str]:
    if theme_name == "system":
        return dict(SYSTEM_COLORS)
    key = (theme_name, preset, len(theme._NIGHT_CANOPY))  # colors named later in theme.py make it anew
    if key not in _palettes:
        _palettes[key] = theme.palette(theme_name, preset)
    return dict(_palettes[key])


def paint_look(p: QPainter, box: QRectF, colors: dict[str, str]) -> None:
    """A small piece of the app in `colors`, filling `box`, with bars for its words."""
    c = lambda name: QColor(colors[name])  # noqa: E731
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    radius = min(16.0, box.height() * 0.12)
    frame = QPainterPath()
    frame.addRoundedRect(box, radius, radius)
    p.setClipPath(frame)
    p.fillRect(box, c("BG"))
    u = box.height() / 12  # one row of the picture
    # The side menu: three choices, the middle one picked.
    side = QRectF(box.left(), box.top(), box.width() * 0.2, box.height())
    p.fillRect(side, c("CHROME"))
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(3):
        row = QRectF(side.left() + u * 0.7, side.top() + u * (1.1 + i * 1.9), side.width() - u * 1.4, u * 1.5)
        picked = i == 1
        if picked:
            p.setBrush(c("SELECT_BG"))
            p.drawRoundedRect(row, row.height() / 2, row.height() / 2)
        ink = c("SELECT_TEXT" if picked else "MUTED")
        p.setBrush(ink)
        bar = QRectF(row.left() + u * 0.6, row.center().y() - u * 0.2, row.width() * 0.55, u * 0.4)
        p.drawRoundedRect(bar, bar.height() / 2, bar.height() / 2)
    # A titled section card.
    card = QRectF(side.right() + u, box.top() + u, box.right() - side.right() - 2 * u, box.height() - 2 * u)
    p.setPen(QPen(c("SECTION_EDGE"), 1))
    p.setBrush(c("SECTION"))
    p.drawRoundedRect(card, u * 1.1, u * 1.1)
    inner = card.adjusted(u, u * 0.8, -u, -u * 0.8)
    leaf = QRectF(inner.left(), inner.top(), u * 1.2, u * 1.2)
    theme.paint_leaf(p, leaf, True, colors["ACCENT"], vein=colors["SECTION"], width=max(1.0, u * 0.12))
    title = QRectF(leaf.right() + u * 0.5, inner.top(), inner.width() - leaf.width(), u * 1.2)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c("TEXT"))
    p.drawRoundedRect(QRectF(title.left(), title.center().y() - u * 0.25, inner.width() * 0.4, u * 0.5), u * 0.25, u * 0.25)
    p.setBrush(c("MUTED"))
    p.drawRoundedRect(QRectF(inner.left(), inner.top() + u * 2.0, inner.width() * 0.75, u * 0.4), u * 0.2, u * 0.2)
    # A row of buttons: a plain one, the action one, and the Live pill (pink in every theme).
    top = inner.top() + u * 3.4
    height = u * 1.9
    gap = u * 0.6
    wide = (inner.width() - 2 * gap) / 3
    for i, (fill, edge, ink) in enumerate((("BUTTON", "BUTTON_EDGE", "TEXT"),
                                           ("ACCENT", "ACCENT", "ACCENT_TEXT"),
                                           ("LIVE", "LIVE_EDGE", None))):
        rect = QRectF(inner.left() + i * (wide + gap), top, wide, height)
        p.setPen(QPen(c(edge), 1))
        p.setBrush(c(fill))
        p.drawRoundedRect(rect, height / 2, height / 2)
        text = QColor("#ffffff") if ink is None else c(ink)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(text)
        bar = QRectF(0, 0, rect.width() * 0.45, u * 0.4)
        bar.moveCenter(rect.center())
        p.drawRoundedRect(bar, bar.height() / 2, bar.height() / 2)
    # A text box and a level bar in the good, warning and bad colors.
    field = QRectF(inner.left(), top + height + u * 0.7, inner.width() * 0.42, u * 1.7)
    p.setPen(QPen(c("FIELD_EDGE"), 1))
    p.setBrush(c("FIELD"))
    p.drawRoundedRect(field, u * 0.6, u * 0.6)
    meter = QRectF(field.right() + u, field.center().y() - u * 0.3, inner.right() - field.right() - u, u * 0.6)
    p.setPen(Qt.PenStyle.NoPen)
    clip = QPainterPath()
    clip.addRoundedRect(meter, meter.height() / 2, meter.height() / 2)
    p.setClipPath(frame.intersected(clip))
    p.fillRect(meter, c("TRACK"))
    x = meter.left()
    for name, share in (("ACCENT", 0.5), ("WARN", 0.2), ("BAD", 0.1)):
        p.fillRect(QRectF(x, meter.top(), meter.width() * share + 1, meter.height()), c(name))
        x += meter.width() * share
    p.restore()


class LookPreview(QWidget):
    """The Preview card: Go Live, Record, a switch, a level and the four status colors, in what's picked on the page."""

    H = 132

    def __init__(self, theme_name: str, preset: str = "default", text_size: str = "normal", spacing: str = "normal",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumSize(260, self.H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(tr("Preview"))
        self.theme_name, self.preset, self.text_size, self.spacing = theme_name, preset, text_size, spacing
        self.colors = colors_for(theme_name, preset)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(380, self.H)

    def show_theme(self, theme_name: str) -> None:
        self.theme_name = theme_name
        self._again()

    def show_preset(self, preset: str) -> None:
        self.preset = preset
        self._again()

    def show_text_size(self, text_size: str) -> None:
        self.text_size = text_size
        self._again()

    def show_spacing(self, spacing: str) -> None:
        self.spacing = spacing
        self._again()

    def _again(self) -> None:
        self.colors = colors_for(self.theme_name, self.preset)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        from sprigcast.core.lang import tt

        c = {name: QColor(value) for name, value in self.colors.items() if str(value).startswith("#")}
        words = theme.TEXT_SIZES.get(self.text_size, ("", 1.0))[1]
        room = theme.SPACINGS.get(self.spacing, ("", 1.0))[1]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(c["SECTION_EDGE"], 1))
        p.setBrush(c["SECTION"])
        p.drawRoundedRect(box, 12, 12)
        side, gap = 14 * room, 10 * room
        font = QFont(self.font())
        font.setPixelSize(round(13 * words))
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        measure = p.fontMetrics()
        tall, line_h = 32.0, max(18.0, measure.height())
        y = box.top() + (box.height() - tall - 2 * line_h - 2 * gap) / 2
        x = box.left() + side
        for name, fill, edge, ink in (("Go Live", "ACCENT", "ACCENT", "ACCENT_TEXT"), ("Record", "BUTTON", "BUTTON_EDGE", "TEXT")):
            pill = QRectF(x, y, measure.horizontalAdvance(tt(name)) + 30, tall)
            p.setPen(QPen(c[edge], 1))
            p.setBrush(c[fill])
            p.drawRoundedRect(pill, tall / 2, tall / 2)
            p.setPen(c[ink])
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, tt(name))
            x = pill.right() + gap
        track = QRectF(box.right() - side - 40, y + (tall - 22) / 2, 40, 22)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c["ACCENT"])
        p.drawRoundedRect(track, 11, 11)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(track.right() - 19, track.top() + 3, 16, 16))
        y += tall + gap
        mic, level = tt("Mic"), "-12 dB"
        row = QRectF(box.left() + side, y, box.width() - 2 * side, line_h)
        p.setPen(c["TEXT_BRIGHT"])
        p.drawText(row, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, mic)
        p.setPen(c["MUTED"])
        p.drawText(row, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, level)
        left, right = measure.horizontalAdvance(mic) + 12, measure.horizontalAdvance(level) + 12
        bar = QRectF(row.left() + left, row.center().y() - 3.5, row.width() - left - right, 7)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c["TRACK"])
        p.drawRoundedRect(bar, 3.5, 3.5)
        p.setBrush(c["ACCENT"])
        p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * 0.68, 7), 3.5, 3.5)
        y += line_h + gap
        chips = (("Live", "LIVE"), ("Good", "ACCENT"), ("Look Here", "WARN"), ("Problem", "BAD"))
        need = sum(measure.horizontalAdvance(tt(n)) + 18 for n, _c in chips)
        if need + 3 * 8 > row.width():  # large text, longer words: smaller here, never cut
            font.setPixelSize(max(9, int(font.pixelSize() * (row.width() - 3 * 8 - 72) / max(1, need - 72))))
            p.setFont(font)
            measure = p.fontMetrics()
            need = sum(measure.horizontalAdvance(tt(n)) + 18 for n, _c in chips)
        apart = min(16.0, (row.width() - need) / 3)
        x = row.left()
        for name, color in chips:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c[color])
            p.drawEllipse(QRectF(x, y + (line_h - 11) / 2, 11, 11))
            p.setPen(c["MUTED"])
            wide = measure.horizontalAdvance(tt(name))
            p.drawText(QRectF(x + 18, y, wide + 2, line_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tt(name))
            x += 18 + wide + apart
        p.end()


class ThemeTile(QAbstractButton):
    """One theme to pick: a small picture of it over its name."""

    def __init__(self, theme_name: str, label: str, preset: str = "default", parent: QWidget | None = None):
        super().__init__(parent)
        self.theme_name, self.label = theme_name, label
        self.colors = colors_for(theme_name, preset)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setAccessibleName(tr("{label} theme", label=label))  # each its own: all six were announced as "Theme" (2026-11-20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(92, 108)
        self.setMaximumSize(150, 108)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(tr(theme.THEME_ABOUT.get(theme_name, "Windows' own look")))

    def show_preset(self, preset: str) -> None:
        self.colors = colors_for(self.theme_name, preset)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, hover = self.isChecked(), self.underMouse()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(theme.TEXT_BRIGHT if on else theme.EDGE_STRONG if hover or self.hasFocus() else theme.PANE_LINE),
                      2 if on else 1))
        p.setBrush(QColor(theme.RAISED) if on or hover else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 13, 13)
        picture = QRectF(r.left() + 8, r.top() + 8, r.width() - 16, 66)
        paint_look(p, picture, self.colors)
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        name = self.label.split(" (")[0]
        p.drawText(QRectF(r.left() + 4, picture.bottom() + 4, r.width() - 8, r.bottom() - picture.bottom() - 8),
                   Qt.AlignmentFlag.AlignCenter, name)
        p.end()
