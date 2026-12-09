"""The bloom tiles on Live mode's screen: one card per bloom (with its last on-air picture), per canvas.

In Live mode the editing docks step aside; switching scenes is one click on a big button
(linked scenes on the other canvas follow, as everywhere else).
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QDrag,
    QFont,
    QFontMetrics,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QLabel,
    QLayout,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.terms import PARTS, cap
from sprigcast.core.scene import SceneCollection
from sprigcast.core.lang import tr, tt

BUTTON_HEIGHT = 30
BUTTON_WIDTH = (96, 190)  # each button fits its name between these, then wraps onto the next line
TILE_SIZE = (184, 150)  # a bloom tile: a 16:9 thumbnail with the name under it
BLOOM_MIME = "application/x-sprigcast-bloom"  # a bloom being dragged into a new place in its list


class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps to a new line when the row is full, like words."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect, move: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            if item.widget() is not None and item.widget().isHidden():
                continue  # a hidden one (filtered out) takes no room
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line > 0:
                x, y, line = rect.x(), y + line + self._spacing, 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line = max(line, hint.height())
        return y + line - rect.y()


def _compact(button: QPushButton, text: str) -> QPushButton:
    """A small button sized to its name (long names are shortened, the full name is in the tooltip)."""
    metrics = QFontMetrics(button.font())
    shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, BUTTON_WIDTH[1] - 24)
    button.setText(tr(shown))
    if shown != text:
        button.setToolTip(text + ("\n" + button.toolTip() if button.toolTip() else ""))
    width = min(BUTTON_WIDTH[1], max(BUTTON_WIDTH[0], metrics.horizontalAdvance(shown) + 28))
    button.setFixedSize(width, BUTTON_HEIGHT)
    return button


class BloomTile(QPushButton):
    """A bloom as a pill button: a dot in its folder colour, then its name.

    A pink ring and dot mean on air. The
    last on-air picture is kept (Build's bloom pills show it) but not drawn here: pills keep many
    blooms on screen at once."""

    streaming = False  # on air right now: the showing bloom wears pink (LivePanel.set_streaming)

    HEIGHT = 38
    TALL = 54  # two lines of name, for a list too narrow for it on one
    MEASURED = 400  # letters of a name ever measured: far more than two lines hold

    def __init__(self, name: str, colour: str | None = None):
        super().__init__(name)
        self.colour = colour
        self.thumb: QImage | None = None
        self.key = ""  # its hotkey (or 1-9 while SprigCast has focus), shown in a little chip on the right
        self.badge_kind = ""  # "horizontal", "vertical" or "both": the little shape drawn when the word won't fit
        self.editing = False  # Blooms' pencil is on: a grip and a dashed edge say it can be dragged (Dew's sweep 27)
        self.badge = ""  # where it is showing (Horizontal, Vertical, Both): a green tag on the right while it shows
        self.on_hover: Callable[[bool], None] | None = None  # pointed at (True) or left (False): its pages open ahead
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        font = self.font()
        font.setWeight(QFont.Weight.Bold)  # (V1 mockup: a bloom's name is heavy)
        self.setFont(font)
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.DemiBold)
        self.setFont(font)
        self.setFixedHeight(self.HEIGHT)
        self.wrap = False

    SMALLER = (12, 11)  # letter sizes tried before a word is broken in two

    def _name_font(self, width: float) -> QFont:
        """The name's font for `width`: a wrapping tile whose longest word doesn't fit on a line draws the name a
        little smaller before it breaks the word ("Startin / g soon" on a 1024 x 768 screen, where the two shapes'
        tiles stand side by side; sim PC, 2026-11-28)."""
        key = (self.text(), int(width), self.wrap)
        if getattr(self, "_font_for", None) == key:
            return self._name_font_now
        font = self.font()
        if self.wrap and width > 0:
            longest = max(self.text()[:self.MEASURED].split() or [""], key=len)
            if QFontMetrics(font).horizontalAdvance(longest) > width:
                for size in self.SMALLER:
                    font = QFont(self.font())
                    font.setPixelSize(size)
                    if QFontMetrics(font).horizontalAdvance(longest) <= width:
                        break
        font = theme.colour_emoji(font)  # an emoji in a name in its own colours
        self._font_for, self._name_font_now = key, font
        return font

    def _lines(self, width: float) -> list[str]:
        """The name in at most two lines for `width` (the last ends in "…" if it still doesn't fit). A narrow tile
        (NARROW) may take three: "🟠 Starting Soon" in two lines there was "🟠 / Startin…"."""
        metrics = QFontMetrics(self._name_font(width))
        text = self.text()
        if len(text) > self.MEASURED:  # two lines never show more: a 100,000 letter name measured letter by
            text = text[:self.MEASURED] + "…"  # letter froze the window for good (sim PC, 2026-11-28)
        if metrics.horizontalAdvance(text) <= width or not self.wrap:
            return [text]
        most = 3 if self.width() < self.NARROW else 2
        lines: list[str] = []
        rest = text
        while len(lines) < most - 1 and metrics.horizontalAdvance(rest) > width:
            first, rest = self._split(rest, metrics, width)
            lines.append(first)
        return lines + [metrics.elidedText(rest, Qt.TextElideMode.ElideRight, int(width))]

    @staticmethod
    def _split(text: str, metrics: QFontMetrics, width: float) -> tuple[str, str]:
        """(what fits on a line, the rest): by whole words, or a single long word broken where it runs out."""
        words = text.split()
        first = ""
        for i, word in enumerate(words):
            trial = f"{first} {word}".strip()
            if metrics.horizontalAdvance(trial) > width:
                if first:
                    return first, " ".join(words[i:])
                break
            first = trial
        low, cut = 1, len(text)  # the longest start that fits, found by halving
        while low < cut:
            middle = (low + cut + 1) // 2
            if metrics.horizontalAdvance(text[:middle]) > width:
                cut = middle - 1
            else:
                low = middle
        return text[:cut], text[cut:]

    NARROW = 112  # a wrapping tile under this width gives the name the room at its edges

    ROOMY = 150  # from this width a row shows its number on the left and a small picture (Version 1)
    NUMBER_W, PIC_W, PIC_H = 22, 30, 20

    def _roomy(self) -> bool:
        return self.width() >= self.ROOMY

    def _number_w(self) -> int:
        """The number's column: 22 px for 1-9, wider for a hotkey such as Ctrl+F1 (never more than 80)."""
        if not self.key:
            return 0
        if getattr(self, "_number_for", None) != self.key:
            self._number_for = self.key
            self._number_w_now = min(80, max(self.NUMBER_W, QFontMetrics(self._small_font()).horizontalAdvance(self.key) + 10))
        return self._number_w_now

    def _pic_left(self) -> float:
        return 12 + self._number_w()

    def _text_left(self) -> float:
        if self._roomy():
            return self._pic_left() + self.PIC_W + 10
        return 28 if self.wrap and self.width() < self.NARROW else 32

    def _text_width(self) -> float:
        """Room for the name. A narrow wrapping tile (two shapes side by side on a 1024 x 768 screen) keeps less
        air at its ends: "Gameplay" behind an emoji was cut to "Gamepl…" there (sim PC row 69, 2026-11-28)."""
        if self._roomy():
            return self.width() - self._text_left() - 14 - self._badge_width() - (16 if self.editing else 0)
        edges = 36 if self.wrap and self.width() < self.NARROW else 46
        return self.width() - edges - self._key_width()

    def _badge_width(self) -> int:
        if not (self.badge and self.isChecked() and self._roomy()) or self.editing:
            return 0
        if self._badge_small():
            return self.SMALL_BADGE + 8
        return self._full_badge_width()

    SMALL_BADGE = 30  # the tag as a little canvas shape, when its word would push the name onto two lines

    def _full_badge_width(self) -> int:
        heavy = QFont(self._small_font())
        heavy.setWeight(QFont.Weight.ExtraBold)  # measured as it is drawn: "Horizontal" was cut (Dew's V1 check)
        return QFontMetrics(heavy).horizontalAdvance(self.badge) + 16 + 8

    def _badge_small(self) -> bool:
        """On a small screen the tag shows the canvas's shape, not its word, so the name stays on one line
        (user 2026-12-04: "so it does not wrap, warp or clip"). The ring still marks it on air."""
        if not self.badge_kind:
            return False
        room = self.width() - self._text_left() - 14 - self._full_badge_width()
        return QFontMetrics(self.font()).horizontalAdvance(self.text()) > room

    def set_badge(self, badge: str, kind: str = "") -> None:
        if badge != self.badge or kind != self.badge_kind:
            self.badge, self.badge_kind = badge, kind
            self.update()

    def _tall_height(self, width: float) -> int:
        """A two-line tile's height: TALL, or more when the name's two lines need it. An emoji makes its line
        taller than letters do (Windows' emoji font), and "Soon" under "🟠 Starting" was cut off at the bottom of
        a tile sized for two lines of letters (sim PC row 69)."""
        from PySide6.QtGui import QFontMetricsF

        text = "\n".join(self._lines(width))
        need = QFontMetricsF(self._name_font(width)).boundingRect(
            QRectF(0, 0, max(1.0, width), 1000), Qt.AlignmentFlag.AlignLeft, text).height()
        return max(self.TALL, int(need + 0.999) + 16)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.wrap:
            width = self._text_width()
            height = self._tall_height(width) if len(self._lines(width)) > 1 else self.HEIGHT
            if height != self.height():
                self.setFixedHeight(height)

    def sizeHint(self) -> QSize:  # noqa: N802
        text = QFontMetrics(self.font()).horizontalAdvance(self.text())
        return QSize(min(240, text + 50 + self._key_width() + self.PIC_W), self.HEIGHT)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(60, self.HEIGHT)

    def set_thumb(self, image: QImage | None) -> None:
        self.thumb = image
        self._small_pic = None  # made again, once, at its next paint
        if self._roomy() and self.isVisible():
            self.update()

    def _pic(self, ratio: float) -> QImage | None:
        """The bloom's last picture at the row's little size, scaled once per new picture (not on every paint)."""
        if self.thumb is None or self.thumb.isNull():
            return None
        small = getattr(self, "_small_pic", None)
        if small is None or small.devicePixelRatio() != ratio:
            small = self.thumb.scaled(round(self.PIC_W * ratio), round(self.PIC_H * ratio),
                                      Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                      Qt.TransformationMode.SmoothTransformation)
            small.setDevicePixelRatio(ratio)
            self._small_pic = small
        return small

    def set_key(self, key: str) -> None:
        if sys.platform == "darwin" and key and not key.isdigit():  # a Mac shows its own key signs: ⌘⇧A, not Ctrl+Shift+A
            from PySide6.QtGui import QKeySequence

            key = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText) or key
        self.key = key
        self.updateGeometry()
        self.update()

    def comfortable_width(self) -> int:
        """How wide this tile wants to be: its whole name at full size and its hotkey chip beside it. Live keeps the
        Blooms card at least this wide, so names aren't squeezed behind their keys (user's MacBook, 2026-12-03)."""
        name = QFontMetrics(self.font()).horizontalAdvance(self.text())
        key = 0
        if self.key:
            small = QFont(self.font())
            small.setPixelSize(11)
            key = QFontMetrics(small).horizontalAdvance(self.key) + 14 + 6
        return 46 + name + key

    def _key_width(self) -> int:
        if not self.key or 0 < self.width() < 150 or self._roomy():  # (a roomy row shows it on the left)
            return 0  # a narrow tile gives its name the room: the key still works, and its tooltip says it
        if getattr(self, "_key_for", None) != self.key:  # measured once per key (it was on every paint)
            small = QFont(self.font())
            small.setPixelSize(11)
            self._key_for, self._key_w = self.key, QFontMetrics(small).horizontalAdvance(self.key) + 14 + 6
        return self._key_w

    def _small_font(self) -> QFont:
        small = getattr(self, "_small", None)
        if small is None:
            small = self._small = QFont(self.font())
            small.setPixelSize(11)
        return small

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == event.Type.FontChange:
            self._key_for = self._shown_for = self._small = self._look = self._font_for = None  # measured again
            self._number_for = None
        super().changeEvent(event)

    def _shown_text(self, width: float) -> str:
        """The name as drawn in `width`: on one or two lines, ending in "…" if it doesn't fit. Worked out once per
        name, width and key: every tile measured its text on every paint, and a pop-up opening over the window
        repaints them all (309 ms with the Settings gear while live on the PC, 2026-11-18)."""
        key = (self.text(), int(width), self.wrap)
        if getattr(self, "_shown_for", None) != key:
            lines = self._lines(width)
            if len(lines) == 1:
                lines = [QFontMetrics(self._name_font(width)).elidedText(lines[0], Qt.TextElideMode.ElideRight,
                                                                         int(width))]
            self._shown_for, self._shown = key, "\n".join(lines)
        return self._shown

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        if self.thumb is not None and not self.thumb.isNull():
            ThumbPop.show_for(self, self.thumb)
        if self.on_hover is not None:
            self.on_hover(True)

    def leaveEvent(self, event) -> None:  # noqa: N802
        ThumbPop.hide_now()
        if self.on_hover is not None:
            self.on_hover(False)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        ThumbPop.hide_now()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        """Drawn once into a picture per look (size, hover, on air, name, key, colour) and then only copied: a
        pop-up opening over the window, or the screen waking, repaints every tile (496 ms with the Settings gear
        during a monitor wake while live on the PC, 2026-11-18)."""
        ratio = self.devicePixelRatioF()
        enabled = self.isEnabled()
        hover = enabled and self.underMouse()
        pic = self.thumb.cacheKey() if self._roomy() and self.thumb is not None else 0
        look = (self.width(), self.height(), ratio, hover, self.isChecked(), BloomTile.streaming, enabled, self.text(), self.key, self.badge,
                self.colour, self.wrap, theme.looks_applied, pic, self.editing)
        if getattr(self, "_look", None) != look:
            picture = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
            picture.setDevicePixelRatio(ratio)
            picture.fill(Qt.GlobalColor.transparent)
            self._draw(picture, hover)
            self._look, self._picture = look, picture
        p = QPainter(self)
        p.drawPixmap(0, 0, self._picture)
        p.end()

    def _draw(self, device, hover: bool) -> None:
        p = QPainter(device)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        # A roomy row is a soft rounded box (the Version 1 list); a narrow tile keeps the pill's round ends.
        radius = 10 if self._roomy() else min(outer.height(), self.HEIGHT - 2) / 2
        if self._roomy():  # (V1 mockup: a list row is a soft raised strip with no edge; only the showing one is ringed)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.RAISED_HOVER if hover else theme.RAISED))
            p.drawRoundedRect(outer, radius, radius)
        else:
            theme.paint_button(p, outer, radius, hover)
        p.setPen(Qt.PenStyle.NoPen)
        on_air = self.isChecked()
        # Version 1: the showing bloom wears green; pink only while you are actually live (pink is for Live alone).
        ring = theme.LIVE if BloomTile.streaming else theme.SELECT_EDGE
        if on_air and not BloomTile.streaming:
            p.setBrush(QColor(theme.SELECT_BG))
            p.drawRoundedRect(outer.adjusted(1, 1, -1, -1), radius - 1, radius - 1)
        dot = QColor(ring if on_air else (self.colour or theme.LEAF_OFF))
        if not on_air and self.colour:
            dot = dot.lighter(260)  # folder colours arrive darkened for the old picture tiles
        p.setBrush(dot)
        if self._roomy():  # Version 1: its number, then a little picture of it (its folder colour until it has one)
            if self.key:
                p.save()
                light_pick = on_air and not BloomTile.streaming and theme.mode_in_use == "light"
                p.setPen(QColor(theme.SELECT_TEXT if light_pick else theme.MUTED))
                p.setFont(self._small_font())
                p.drawText(QRectF(10, 0, self._number_w(), self.height()), Qt.AlignmentFlag.AlignCenter,
                           QFontMetrics(self._small_font()).elidedText(self.key, Qt.TextElideMode.ElideRight, self._number_w()))
                p.restore()
            box = QRectF(self._pic_left(), outer.center().y() - self.PIC_H / 2, self.PIC_W, self.PIC_H)
            pic = self._pic(device.devicePixelRatio())
            clip = QPainterPath()
            clip.addRoundedRect(box, 4, 4)
            if pic is not None:
                p.save()
                p.setClipPath(clip)
                p.drawImage(box.topLeft() + QPointF((box.width() - pic.width() / pic.devicePixelRatio()) / 2,
                                                    (box.height() - pic.height() / pic.devicePixelRatio()) / 2), pic)
                p.restore()
            else:
                shade = QColor(self.colour).lighter(160) if self.colour else QColor(theme.STAGE_EMPTY)
                p.setBrush(shade)
                p.drawPath(clip)
            if on_air:
                p.setPen(QPen(QColor(ring), 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(clip)
                p.setPen(Qt.PenStyle.NoPen)
        else:
            p.drawEllipse(QRectF(16, outer.center().y() - 4, 8, 8))
        # On Light's deep green pick the words go white (user 2026-12-02: the pick matches Light's greens)
        picked_ink = on_air and not BloomTile.streaming and theme.mode_in_use == "light"
        p.setPen(QColor(theme.SELECT_TEXT if picked_ink else theme.TEXT_BRIGHT if self.isEnabled() else theme.MUTED))
        p.setFont(self.font())
        key_w = self._key_width()
        if key_w:
            small = self._small_font()
            chip = QRectF(outer.right() - 10 - (key_w - 6), outer.center().y() - 10, key_w - 6, 20)
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.CHROME))
            p.drawRoundedRect(chip, 10, 10)
            p.setPen(QColor(theme.MUTED))
            p.setFont(small)
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, self.key)
            p.restore()
        text_rect = QRectF(self._text_left(), 0, self._text_width(), self.height())
        p.setFont(self._name_font(text_rect.width()))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self._shown_text(text_rect.width()))
        badge_w = self._badge_width()
        if badge_w:  # (V1 mockup: a small tag in the ring's color saying which canvas it is showing on)
            tag = QRectF(outer.right() - 8 - (badge_w - 8), outer.center().y() - 10, badge_w - 8, 20)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ring))
            p.drawRoundedRect(tag, 6, 6)
            if BloomTile.streaming:
                ink = "#ffffff"
            else:  # (user 2026-12-03 gray picks) whichever ink reads best on the gray tag
                ink = max(("#ffffff", theme.ACCENT_TEXT, theme.TEXT_BRIGHT), key=lambda c: theme.contrast(c, ring))
            p.setPen(QColor(ink))
            if self._badge_small():  # the canvas's shape: wide, tall, or both side by side
                p.setPen(QPen(QColor(ink), 1.6))
                p.setBrush(Qt.BrushStyle.NoBrush)
                c = tag.center()
                shapes = {"horizontal": [(-7, -4.5, 14, 9)], "vertical": [(-4.5, -7, 9, 14)],
                          "both": [(-9, -3.5, 10, 7), (3, -5.5, 6, 11)]}.get(self.badge_kind, [])
                for x, y, w, h in shapes:
                    p.drawRoundedRect(QRectF(c.x() + x, c.y() + y, w, h), 2, 2)
            else:
                small = QFont(self._small_font())
                small.setWeight(QFont.Weight.ExtraBold)
                p.setFont(small)
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, self.badge)
        if on_air:
            p.setPen(QPen(QColor(ring), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(outer.adjusted(1, 1, -1, -1), radius - 1, radius - 1)
        if self.editing:  # (Dew's sweep 27: the pencil lit up and nothing else showed) a grip to drag it by
            if not on_air:
                p.setPen(QPen(QColor(theme.EDGE_STRONG), 1.2, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(outer.adjusted(1, 1, -1, -1), radius - 1, radius - 1)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.MUTED))
            gx, gy = outer.right() - 18, outer.center().y()
            for dx in (0, 6):
                for dy in (-6, 0, 6):
                    p.drawEllipse(QRectF(gx + dx - 1.6, gy + dy - 1.6, 3.2, 3.2))
        p.end()


class ThumbPop(QLabel):
    """The bloom's last on-air picture, floating just above its pill while you point at it."""

    _one: "ThumbPop | None" = None
    WIDTH = 200

    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    @classmethod
    def show_for(cls, tile: QWidget, image: QImage) -> None:
        if cls._one is None:
            cls._one = ThumbPop()
        pop = cls._one
        scaled = image.scaledToWidth(cls.WIDTH, Qt.TransformationMode.SmoothTransformation)
        if scaled.height() > 160:  # a vertical bloom: keep it about as tall as a horizontal one
            scaled = image.scaledToHeight(160, Qt.TransformationMode.SmoothTransformation)
        rounded = QPixmap(scaled.size())
        rounded.fill(Qt.GlobalColor.transparent)
        p = QPainter(rounded)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, scaled.width(), scaled.height()), 12, 12)
        p.setClipPath(path)
        p.drawImage(0, 0, scaled)
        p.end()
        pop.setPixmap(rounded)
        pop.resize(rounded.size())
        corner = tile.mapToGlobal(QPoint(0, 0))
        pop.move(corner.x(), corner.y() - rounded.height() - 8)
        pop.show()

    @classmethod
    def hide_now(cls) -> None:
        if cls._one is not None:
            cls._one.hide()


class LivePanel(QWidget):
    def __init__(self, on_scene: Callable[[str], None], on_state: Callable[[str, str | None], None] | None = None,
                 on_edit: Callable[[str], None] | None = None):
        super().__init__()
        self.on_scene = on_scene
        self.on_peek: Callable[[str | None], None] = lambda _scene_id: None  # a bloom pointed at (None: none)
        self.on_edit = on_edit  # open a scene in Build mode (right-click menu)
        self.on_project: Callable | None = None  # (menu, scene id): adds the Live options for a bloom
        self.on_state = on_state or (lambda part_id, name: None)
        self.buttons: dict[str, QPushButton] = {}
        self.state_buttons: dict[tuple[str, str | None], QPushButton] = {}  # (sprig id, state name or None)
        self.thumbs: dict[str, QImage] = {}  # scene id -> its last on-air picture, small
        self.number_order: list[str] = []  # the blooms that 1-9 switch to, in the order shown
        # Edit: drag blooms into a new order within their list. A click then switches nothing.
        self.editing = False
        self.on_reorder: Callable[[list[str]], None] | None = None  # a list's bloom ids in their new order
        self._groups: dict[QWidget, list[str]] = {}  # each list's box -> its bloom ids, in order
        self._drag: tuple[str, QPoint] | None = None  # (bloom id, where the press was)
        for n in range(1, 10):
            # Window shortcuts only (never global): a game's number keys are left alone. Typing in a
            # text box (chat) still types the number, and they do nothing while Live is hidden.
            shortcut = QShortcut(QKeySequence(str(n)), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(lambda n=n: self._number(n))
        self._signature: tuple = ()
        self.view = "both"  # which canvases Live's stage shows; the list follows it
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        # The on-air clock and REC line live in the window's header and Live's side column now;
        # these stay (hidden) so older callers and plugins can still set them.
        self.clock = QLabel(tr("Offline"))
        self.rec = QLabel("")
        self.clock.setVisible(False)
        self.rec.setVisible(False)
        top = QHBoxLayout()
        top.setContentsMargins(4, 0, 0, 0)
        title = QLabel(tr("Blooms"))
        font = title.font()
        font.setPixelSize(17)
        font.setWeight(font.Weight.ExtraBold)  # (V1 mockup: card titles 17 px, heavy, as Sound and Destinations)
        title.setFont(font)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")  # as bright as its neighbors' titles
        top.addWidget(title)
        top.addStretch(1)
        # How blooms change: a pill with the transition's name; the window fills its menu.
        self.transition_chip = QPushButton(tt("Fade"))
        self.transition_chip.setToolTip(tr("How blooms change on air"))
        self.transition_chip.setStyleSheet(theme.SMALL_PILL_STYLE + "QPushButton { color: transparent; }")
        # Its words and the mockup's drawn chevron sit inside it (the button's own text stays, unseen, for screen
        # readers and tests): a style-sheet button gave the chevron no room of its own.
        self.chip_words = QLabel()
        self.chip_words.setStyleSheet(f"color: {theme.TEXT}; background: transparent; font-weight: 700;")
        chevron = QLabel()
        chevron.setPixmap(icons.pixmap("chevron-down", theme.TEXT, 12))
        chevron.setStyleSheet("background: transparent;")
        inside = QHBoxLayout(self.transition_chip)
        inside.setContentsMargins(13, 0, 11, 0)
        inside.setSpacing(8)
        for part in (self.chip_words, chevron):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            inside.addWidget(part)
        self.transition_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        top.addWidget(self.transition_chip)
        self.edit_button = QPushButton(tt("Edit"))
        self.edit_button.setStyleSheet(theme.LINK_STYLE)
        self.edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_button.setToolTip(tr("Drag blooms to change their order"))
        theme.edit_icon(self.edit_button)  # (after its tooltip: Done swaps in while editing)
        self.edit_button.clicked.connect(lambda: self.set_editing(not self.editing))
        top.addWidget(self.edit_button)
        top.addSpacing(12)
        root.addLayout(top)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        root.addLayout(self.rows)
        root.addStretch(1)

    def set_view(self, view: str) -> None:
        """"both": a column per canvas; a canvas id: just that canvas's blooms."""
        self.view = view
        collection = getattr(self, "_collection", None)
        if collection is not None:
            self.show_scenes(collection)

    def set_editing(self, on: bool) -> None:
        """Edit: drag a bloom up or down its own list. Clicks switch nothing meanwhile, so what's on air stays."""
        self.editing = on
        self._drag = None
        theme.edit_icon(self.edit_button, on)
        ThumbPop.hide_now()
        for button in self.buttons.values():
            self._tile_look(button)

    def _tile_look(self, button: QPushButton) -> None:
        button.setCursor(Qt.CursorShape.OpenHandCursor if self.editing else Qt.CursorShape.PointingHandCursor)
        if isinstance(button, BloomTile) and button.editing != self.editing:
            button.editing = self.editing
            button.update()

    def _number(self, n: int) -> None:
        if 0 < n <= len(self.number_order) and self.isVisible():
            self.on_scene(self.number_order[n - 1])

    def drop_thumb(self, scene_id: str) -> None:
        """No picture for this bloom until it's seen again (it changed since)."""
        self.thumbs.pop(scene_id, None)
        tile = self.buttons.get(scene_id)
        if isinstance(tile, BloomTile):
            tile.set_thumb(None)

    def set_thumb(self, scene_id: str, image: QImage) -> None:
        self.thumbs[scene_id] = image
        tile = self.buttons.get(scene_id)
        if isinstance(tile, BloomTile):
            tile.set_thumb(image)

    def show_scenes(self, collection: SceneCollection) -> None:
        signature = (tuple((s.id, s.name, s.canvas, s.kind, s.folder, s.linked_to) for s in collection.scenes),
                     tuple((f.id, f.name, f.colour, f.live) for f in collection.folders),
                     tuple((p.id, p.name, tuple(s.name for s in p.states)) for p in collection.parts()),
                     tuple(c.id for c in collection.canvases if c.enabled), self.view,
                     tuple(sorted((collection.hotkeys or {}).items())))
        if signature != self._signature:
            if self.window().isVisible() and not self.isVisible():
                # Build mode, or another page: the tiles are made when the Live panel shows (a garden switch
                # in Build made them all at once and held the window 443 ms, PC 2026-11-27).
                self._waiting = collection
                return
            self._signature = signature
            self._rebuild(collection)
        self._waiting = None
        current = {p.id: p.state for p in collection.parts()}
        for (part_id, name), button in self.state_buttons.items():
            button.blockSignals(True)
            button.setChecked(current.get(part_id) == name)
            button.blockSignals(False)
        for canvas in collection.canvases:
            active = collection.active_scenes.get(canvas.id)
            for scene in collection.scenes_for(canvas.id):
                button = self.buttons.get(scene.id)
                if button is None:
                    continue  # not in a Live folder
                button.blockSignals(True)
                button.setChecked(scene.id == active)
                button.blockSignals(False)
                if isinstance(button, BloomTile):
                    twins = getattr(self, "_twins", {}).get(scene.id, ())
                    both = any(collection.active_scenes.get(t.canvas) == t.id for t in collection.scenes if t.id in twins)
                    button.set_badge(tr("Both") if both else tr(canvas.id.capitalize()),
                                     "both" if both else canvas.id)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        waiting = getattr(self, "_waiting", None)
        if waiting is not None:
            self.show_scenes(waiting)

    def _rebuild(self, collection: SceneCollection) -> None:
        self._collection = collection
        while self.rows.count():
            item = self.rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Into a hidden holder, never to no parent: a widget with no parent is a window of its own, and one
                # left over from a rebuild during Get started showed as a stray "Starting soon / Be right back"
                # window with a second dock icon until a restart (Ubuntu, Dew's V1 check row 15).
                widget.hide()
                widget.setParent(theme.spare_holder())  # off screen now
                widget.deleteLater()
        self.buttons = {}
        self.state_buttons = {}
        self.number_order = []
        self._groups = {}
        sections = []
        for canvas in collection.canvases:
            if not canvas.enabled or self.view not in ("both", canvas.id):
                continue  # switched off with Settings → Show canvases, or not shown on the stage
            # Every bloom in its canvas's list, linked ones too (⇄: clicking either switches both).
            groups = [(f, shows) for f, shows in collection.live_scenes(canvas.id) if shows]
            if groups:
                sections.append((canvas, groups))
        # Version 1 (cleared 2026-12-01): one list for both canvases. Each bloom has one row; a tag on the showing
        # row says where it shows (Horizontal, Vertical, or Both for a linked pair). A linked twin has no row of its
        # own here: it switches with its partner, as ever. With one canvas picked under the stage, that canvas's
        # blooms are listed, twins too.
        columns_box = QWidget()
        column = QVBoxLayout(columns_box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        one_list = len(sections) > 1
        self._twins = {}
        for canvas, groups in sections:
            for folder, group in groups:
                if one_list:
                    for scene in group:
                        if scene.linked_to:
                            self._twins.setdefault(scene.linked_to, []).append(scene.id)
                    listed = {s.id for _c, gs in sections for _f, g in gs for s in g}
                    group = [s for s in group if not (s.linked_to and s.linked_to in listed)]
                    if not group:
                        continue
                if folder is not None and len(groups) > 1:  # one Live folder needs no heading
                    heading = QLabel(tr("●  {name}", name=folder.name))
                    heading.setStyleSheet(f"color: {folder.colour}; font-weight: bold; margin: 4px 0 0 4px;")
                    column.addWidget(heading)
                self._add_list(column, group, folder.colour if folder is not None else None)
        column.addStretch(1)
        self.rows.addWidget(columns_box)
        self._add_state_rows(collection)
        QTimer.singleShot(0, self, self._card_follows)  # the Blooms card as wide as its names and keys

    def _card_follows(self) -> None:
        holder = self.parentWidget()
        while holder is not None and not hasattr(holder, "_set_least"):
            holder = holder.parentWidget()
        if holder is not None:
            holder._set_least()

    def _add_state_rows(self, collection: SceneCollection) -> None:
        """One row per sprig with Live states: a button per state, plus "As built"."""
        parts = [p for p in collection.parts() if p.states]
        if not parts:
            return
        title = QLabel(tr("{value}", value=cap(PARTS)))
        title.setStyleSheet(theme.MUTED_STYLE + "; margin-top: 6px;")
        self.rows.addWidget(title)
        for part in parts:
            row_box = QWidget()
            row = QHBoxLayout(row_box)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            mark = QLabel()
            mark.setPixmap(icons.pixmap("sprig", theme.ACCENT, 14))
            row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
            name = QLabel(part.name)
            name.setFixedWidth(110)
            row.addWidget(name, 0, Qt.AlignmentFlag.AlignTop)
            flow_box = QWidget()
            flow = FlowLayout(flow_box)
            for state in [None, *(s.name for s in part.states)]:
                button = QPushButton()
                button.setCheckable(True)
                button.setToolTip(tr("Switches with a quick fade, on every bloom that uses it"))
                _compact(button, "As built" if state is None else state)
                button.clicked.connect(lambda _=False, pid=part.id, st=state: self.on_state(pid, st))
                self.state_buttons[(part.id, state)] = button
                flow.addWidget(button)
            row.addWidget(flow_box, 1)
            self.rows.addWidget(row_box)

    def _add_list(self, column: QVBoxLayout, scenes, colour: str | None = None) -> None:
        """The blooms as a list, one full-width row each. The column's heading names the canvas, so a
        "(vertical)" on the end of a name and the ⇄ link mark are left off (the tooltip says it's linked)."""
        box = QWidget()  # one list: Edit drags a bloom within it
        box.setAcceptDrops(True)
        box.installEventFilter(self)
        rows = QVBoxLayout(box)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(6)
        line = QFrame(box)  # where a dragged bloom lands
        line.setObjectName("dropLine")
        line.setStyleSheet(f"background: {theme.ACCENT}; border-radius: 1px;")
        line.setFixedHeight(2)
        line.hide()
        for button in self._tiles(scenes, colour, plain=True):
            # Shrink with the card (the name ends in "…"; the whole name is in the tooltip).
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setMinimumWidth(90)
            button.wrap = True  # a narrow card shows a long name on two lines rather than "St…"
            rows.addWidget(button)
        self._groups[box] = [s.id for s in scenes]
        column.addWidget(box)


    def _tiles(self, scenes, colour: str | None = None, plain: bool = False) -> list:
        tiles = []
        tint = QColor(colour).darker(260).name() if colour else None
        for scene in scenes:
            if plain:
                name = scene.name
                for shape in ("vertical", "horizontal"):
                    if name.lower().endswith(f" ({shape})"):
                        name = name[: -len(shape) - 3].rstrip()
                button = BloomTile(name or scene.name, tint)
            else:
                button = BloomTile(scene.name + ("  ⇄" if scene.linked_to else ""), tint)
            if scene.linked_to:
                button.setToolTip(tr("{name}\nLinked: switches together with its partner on the other canvas", name=scene.name))
            else:
                partners = [s.name for s in self._collection.scenes if s.linked_to == scene.id]
                button.setToolTip(scene.name + (tr("\nAlso switches: {names}", names=", ".join(partners)) if partners else ""))
            button.set_thumb(self.thumbs.get(scene.id))
            from sprigcast.app.hotkeys import SCENE_PREFIX

            combo = (self._collection.hotkeys or {}).get(SCENE_PREFIX + scene.id, "")
            if len(self.number_order) < 9 and not scene.linked_to:  # a linked twin switches with its partner's key
                self.number_order.append(scene.id)
                combo = combo or str(len(self.number_order))
            # The row shows the name only (user 2026-12-04: "the shortcuts are not necessary there just the
            # name"): the key still works and is in the tooltip, but no number or hotkey chip is drawn.
            if combo:
                button.setToolTip(button.toolTip() + tr("\nKey: {combo}", combo=combo))
            button.clicked.connect(lambda _=False, sid=scene.id: self.on_scene(sid))
            button.on_hover = lambda on, sid=scene.id: self.on_peek(sid if on else None)
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda pos, sid=scene.id, b=button: self._run_menu(self.scene_menu(sid), b.mapToGlobal(pos)))
            button.setProperty("scene_id", scene.id)
            button.installEventFilter(self)  # Edit: a press and a pull drags it
            self._tile_look(button)
            self.buttons[scene.id] = button
            tiles.append(button)
        return tiles

    # Edit: dragging blooms into order ----------------------------------------------------------

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        kind = event.type()
        if watched in self._groups:
            return self._list_event(watched, event)
        scene_id = watched.property("scene_id") if isinstance(watched, QWidget) else None
        if not scene_id or not self.editing:
            return super().eventFilter(watched, event)
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._drag = (scene_id, event.position().toPoint())
            return True  # no click: Edit never switches a bloom
        if kind == QEvent.Type.MouseMove and self._drag and event.buttons() & Qt.MouseButton.LeftButton:
            if (event.position().toPoint() - self._drag[1]).manhattanLength() >= QApplication.startDragDistance():
                self._start_drag(watched, self._drag[0])
            return True
        if kind in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
            self._drag = None
            return True
        return super().eventFilter(watched, event)

    def _start_drag(self, tile: QWidget, scene_id: str) -> None:
        self._drag = None
        ThumbPop.hide_now()
        data = QMimeData()
        data.setData(BLOOM_MIME, scene_id.encode())
        drag = QDrag(tile)
        drag.setMimeData(data)
        drag.setPixmap(tile.grab())
        drag.setHotSpot(tile.mapFromGlobal(tile.cursor().pos()))
        drag.exec(Qt.DropAction.MoveAction)
        drag.deleteLater()

    def _list_event(self, box: QWidget, event) -> bool:
        kind = event.type()
        line = box.findChild(QFrame, "dropLine")
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            data = event.mimeData()
            dragged = bytes(data.data(BLOOM_MIME)).decode() if data.hasFormat(BLOOM_MIME) else ""
            if not self.editing or dragged not in self._groups[box]:
                event.ignore()  # only within its own list: another canvas or folder is Build's job
                if line is not None:
                    line.hide()
                return True
            index = self.drop_index(box, event.position().y())
            if kind == QEvent.Type.Drop:
                if line is not None:
                    line.hide()
                self.move_bloom(box, dragged, index)
            elif line is not None:
                self._show_drop(box, line, index)
            event.acceptProposedAction()
            return True
        if kind == QEvent.Type.DragLeave:
            if line is not None:
                line.hide()
            return True
        return False

    def _rows(self, box: QWidget) -> list[QWidget]:
        rows = box.layout()
        return [rows.itemAt(i).widget() for i in range(rows.count()) if rows.itemAt(i).widget() is not None]

    def drop_index(self, box: QWidget, y: float) -> int:
        """Where a bloom dropped at height y in this list goes: 0 is the top."""
        return sum(1 for tile in self._rows(box) if y > tile.geometry().center().y())

    def _show_drop(self, box: QWidget, line: QFrame, index: int) -> None:
        tiles = self._rows(box)
        if not tiles:
            return
        gap = box.layout().spacing() // 2 + 1
        y = tiles[index].geometry().top() - gap if index < len(tiles) else tiles[-1].geometry().bottom() + gap
        line.setGeometry(0, max(0, min(y, box.height() - 2)), box.width(), 2)
        line.show()
        line.raise_()

    def move_bloom(self, box: QWidget, scene_id: str, index: int) -> None:
        """Put a bloom at `index` in its list (counted before it's taken out) and hand on the new order."""
        order = list(self._groups.get(box, []))
        if scene_id not in order:
            return
        at = order.index(scene_id)
        order.pop(at)
        order.insert(index - 1 if index > at else index, scene_id)
        if order != self._groups[box] and self.on_reorder is not None:
            from PySide6.QtCore import QTimer

            # After the drop finishes: the new order rebuilds the lists, this one included.
            QTimer.singleShot(0, self, lambda: self.on_reorder(order) if self.on_reorder is not None else None)

    @staticmethod
    def _run_menu(menu: QMenu, where) -> None:
        menu.exec(where)
        menu.deleteLater()  # a new menu each right-click: kept, each one held a window handle for good

    def rename_tile(self, scene_id: str, text: str, done: Callable[[str], None]) -> bool:
        """(user 2026-12-03 "change all in place") a bloom tile's name turns into a text box on the tile itself.
        False when the tile isn't showing (the caller asks another way)."""
        from PySide6.QtCore import QRect

        from sprigcast.app.inline_rename import rename_in_place

        tile = self.buttons.get(scene_id)
        if tile is None or not tile.isVisible():
            return False
        left = max(0, int(tile._text_left()) - 9)
        rename_in_place(tile, QRect(0, 0, tile.width(), tile.height()), left, text, done, tr("Bloom name"))
        return True

    def scene_menu(self, scene_id: str) -> QMenu:
        """A bloom tile's right-click menu: things you do with a bloom while live (editing is in Build)."""
        menu = V1Menu("", self)
        menu.setToolTipsVisible(True)
        if self.on_project is not None:
            self.on_project(menu, scene_id)
        return menu

    def set_streaming(self, on: bool) -> None:
        """Live or not: the showing bloom's ring is pink only while live, green otherwise."""
        if BloomTile.streaming != on:
            BloomTile.streaming = on
            for button in self.buttons.values():
                button.update()

    def set_clock(self, text: str, live: bool) -> None:
        self.clock.setText(tr(text))
        self.clock.setStyleSheet(f"color: {theme.LIVE}" if live else "")

    def set_recording(self, text: str) -> None:
        self.rec.setText(tr(text))
